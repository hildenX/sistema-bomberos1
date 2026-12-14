import json
import base64
import mimetypes
from datetime import date

from django.contrib.auth import authenticate, login, logout
from django.core.paginator import EmptyPage, Paginator
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .models import (
    AsignacionBeneficio,
    AsignacionRifa,
    CuentaBancaria,
    GrupoSolicitudPago,
    PortalVoluntarioProfile,
    SolicitudPagoPortal,
)
from .permissions import RolBomberos, obtener_rol_usuario
from .portal_utils import (
    PORTAL_PASSWORD_INICIAL,
    crear_feedback_observacion,
    crear_grupo_solicitud,
    deudas_beneficios_portal,
    deudas_cuotas_portal,
    deudas_aniversario_portal,
    deudas_rifas_portal,
    expirar_solicitudes_observadas,
    listar_solicitudes_usuario,
    registrar_pago_rifa,
    serializar_credencial_portal,
    serializar_grupo_solicitud,
    serializar_solicitud,
    validar_archivo_comprobante,
    validar_item_pago,
)
from .utils_email import enviar_comprobante_grupo, enviar_notificacion_rechazo
from .utils_tesoreria import registrar_pago_aniversario, registrar_pago_beneficio, registrar_pago_cuota


ROLES_TESORERIA_PORTAL = [RolBomberos.TESORERO, RolBomberos.DIRECTOR, RolBomberos.SUPER_ADMIN]


def _json_error(message, status=400):
    return JsonResponse({'success': False, 'error': message}, status=status)


def _parse_request_data(request):
    if request.content_type and 'multipart/form-data' in request.content_type:
        return request.POST
    if not request.body:
        return {}
    return json.loads(request.body)


def _require_portal_user(request):
    if not request.user.is_authenticated:
        return None, _json_error('No autenticado', 401)
    profile = getattr(request.user, 'portal_profile', None)
    if not profile or not profile.activo:
        return None, _json_error('Acceso de portal no disponible', 403)
    expirar_solicitudes_observadas()
    return profile, None


def _require_tesoreria(request):
    if not request.user.is_authenticated:
        return None, _json_error('No autenticado', 401)
    rol = obtener_rol_usuario(request.user)
    if rol not in ROLES_TESORERIA_PORTAL:
        return None, _json_error('No autorizado', 403)
    expirar_solicitudes_observadas()
    return rol, None


def _cargos_vigentes(voluntario):
    hoy = timezone.localdate()
    cargos = voluntario.cargos.filter(
        Q(fecha_fin__gte=hoy) | Q(fecha_fin__isnull=True, anio=hoy.year)
    ).exclude(fecha_inicio__gt=hoy)
    return list(dict.fromkeys(c.nombre_cargo for c in cargos))


def _portal_user_payload(profile):
    return {
        'username': profile.user.username,
        'role': 'Voluntario',
        'must_change_password': profile.debe_cambiar_clave,
        'voluntario': {
            'id': profile.voluntario_id,
            'nombre': profile.voluntario.nombre_completo(),
            'rut': profile.voluntario.rut,
            'clave': profile.voluntario.clave_bombero,
            'compania': profile.voluntario.compania,
            'email': profile.voluntario.email,
            'telefono': profile.voluntario.telefono,
            'foto': profile.voluntario.foto.url if profile.voluntario.foto else None,
            'tipo': profile.voluntario.get_tipo_voluntario_display(),
            'cargos': _cargos_vigentes(profile.voluntario),
            'fecha_ingreso': profile.voluntario.fecha_ingreso.isoformat() if profile.voluntario.fecha_ingreso else None,
            'anios_servicio': profile.voluntario.antiguedad_detallada()['años'] if profile.voluntario.fecha_base_antiguedad else None,
        }
    }


def _obtener_cuenta_destino(cuenta_id):
    if not cuenta_id:
        raise ValueError('Debes seleccionar una cuenta bancaria destino')
    try:
        return CuentaBancaria.objects.get(id=cuenta_id, activa=True)
    except CuentaBancaria.DoesNotExist as exc:
        raise ValueError('Cuenta bancaria destino no encontrada') from exc


def _parsear_fecha_pago(fecha_raw):
    fecha_raw = fecha_raw or timezone.localdate().isoformat()
    try:
        return date.fromisoformat(str(fecha_raw))
    except ValueError as exc:
        raise ValueError('Fecha de pago invalida') from exc


def _archivo_a_data_url(file_field):
    if not file_field:
        return None
    try:
        file_field.open('rb')
        contenido = file_field.read()
    finally:
        try:
            file_field.close()
        except Exception:
            pass
    if not contenido:
        return None
    mime_type = mimetypes.guess_type(file_field.name)[0] or 'application/octet-stream'
    encoded = base64.b64encode(contenido).decode('ascii')
    return f'data:{mime_type};base64,{encoded}'


@csrf_exempt
@require_http_methods(["POST"])
def portal_login_view(request):
    try:
        data = _parse_request_data(request)
        username = str(data.get('username', '')).strip().lower()
        password = str(data.get('password', ''))
        user = authenticate(request, username=username, password=password)
        if not user:
            return _json_error('Usuario o contrasena incorrectos', 401)

        profile = getattr(user, 'portal_profile', None)
        if not profile or not profile.activo:
            return _json_error('Este acceso no pertenece al portal de voluntarios', 403)

        login(request, user)
        profile.ultimo_acceso = timezone.now()
        profile.save(update_fields=['ultimo_acceso'])

        return JsonResponse({'success': True, 'user': _portal_user_payload(profile)})
    except json.JSONDecodeError:
        return _json_error('JSON invalido')


@csrf_exempt
@require_http_methods(["GET"])
def portal_check_auth_view(request):
    profile, error = _require_portal_user(request)
    if error:
        return JsonResponse({'authenticated': False, 'user': None}, status=error.status_code)
    return JsonResponse({'authenticated': True, 'user': _portal_user_payload(profile)})


@csrf_exempt
@require_http_methods(["POST", "GET"])
def portal_logout_view(request):
    logout(request)
    return JsonResponse({'success': True})


@csrf_exempt
@require_http_methods(["POST"])
def portal_change_password_view(request):
    profile, error = _require_portal_user(request)
    if error:
        return error

    try:
        data = _parse_request_data(request)
        current_password = str(data.get('current_password', ''))
        new_password = str(data.get('new_password', ''))
        if not profile.user.check_password(current_password):
            return _json_error('La contrasena actual no es correcta', 400)
        if len(new_password) < 6:
            return _json_error('La nueva contrasena debe tener al menos 6 caracteres', 400)

        profile.user.set_password(new_password)
        profile.user.save()
        profile.debe_cambiar_clave = False
        profile.save(update_fields=['debe_cambiar_clave'])
        login(request, profile.user)
        return JsonResponse({'success': True, 'message': 'Contrasena actualizada'})
    except json.JSONDecodeError:
        return _json_error('JSON invalido')


@require_http_methods(["GET"])
def portal_dashboard_view(request):
    profile, error = _require_portal_user(request)
    if error:
        return error

    cuotas = deudas_cuotas_portal(profile.voluntario)
    beneficios = deudas_beneficios_portal(profile.voluntario)
    rifas = deudas_rifas_portal(profile.voluntario)
    aniversario = deudas_aniversario_portal(profile.voluntario)
    solicitudes = [serializar_solicitud(s) for s in listar_solicitudes_usuario(profile.user)]
    cuentas = list(CuentaBancaria.objects.filter(activa=True).values('id', 'nombre', 'banco', 'numero_cuenta'))

    grupos = GrupoSolicitudPago.objects.filter(portal_user=profile.user).prefetch_related('items').order_by('-created_at')
    grupos_serializados = [serializar_grupo_solicitud(g) for g in grupos]

    return JsonResponse({
        'success': True,
        'dashboard': {
            'usuario': _portal_user_payload(profile),
            'cuotas': {
                'ciclo': cuotas['ciclo'].anio if cuotas['ciclo'] else None,
                'mensaje': cuotas['mensaje'],
                'pendientes': cuotas['items'],
            },
            'beneficios': beneficios,
            'rifas': rifas,
            'aniversario': aniversario,
            'solicitudes': solicitudes,
            'grupos_solicitud': grupos_serializados,
            'cuentas_bancarias': cuentas,
        }
    })


def _crear_o_actualizar_solicitud(request, profile, solicitud=None):
    data = _parse_request_data(request)
    tipo_pago = str(data.get('tipo_pago', '')).strip().lower()
    if tipo_pago not in ['cuota', 'beneficio', 'rifa', 'aniversario']:
        raise ValueError('Tipo de pago invalido')

    nombre_pago = str(data.get('nombre_pago', '')).strip()
    if not nombre_pago:
        raise ValueError('El nombre del pago es obligatorio')

    fecha_pago = _parsear_fecha_pago(data.get('fecha_pago'))

    descripcion = str(data.get('descripcion', '')).strip()
    numero_comprobante = str(data.get('numero_comprobante', '')).strip()
    cuenta_destino = _obtener_cuenta_destino(data.get('cuenta_bancaria_destino_id'))
    archivo = request.FILES.get('comprobante')
    if archivo:
        validar_archivo_comprobante(archivo)

    # Toda la validacion de integridad del dinero vive en validar_item_pago,
    # compartida con el flujo de grupo (crear_grupo_solicitud).
    validado = validar_item_pago(
        profile.voluntario,
        tipo_pago,
        {
            'monto': data.get('monto_solicitado'),
            'cuota_mes': data.get('cuota_mes'),
            'cuota_anio': data.get('cuota_anio'),
            'asignacion_beneficio_id': data.get('asignacion_beneficio_id'),
            'tipo_pago_beneficio': data.get('tipo_pago_beneficio'),
            'cantidad': data.get('cantidad'),
            'asignacion_rifa_id': data.get('asignacion_rifa_id'),
            'cuota_aniversario_id': data.get('cuota_aniversario_id'),
        },
        exclude_solicitud_id=solicitud.id if solicitud else None,
    )

    common = {
        'voluntario': profile.voluntario,
        'portal_user': profile.user,
        'tipo_pago': tipo_pago,
        'nombre_pago': nombre_pago,
        'monto_solicitado': validado['monto'],
        'fecha_pago': fecha_pago,
        'descripcion': descripcion,
        'numero_comprobante': numero_comprobante,
        'cuenta_bancaria_destino': cuenta_destino,
        'estado': 'pendiente',
        'feedback_tesorero': '',
        'observada_hasta': None,
        'revisada_por': None,
        'revisada_at': None,
        'aprobada_at': None,
        'cuota_mes': validado['cuota_mes'],
        'cuota_anio': validado['cuota_anio'],
        'asignacion_beneficio': validado['asignacion_beneficio'],
        'tipo_pago_beneficio': validado['tipo_pago_beneficio'],
        'asignacion_rifa': validado['asignacion_rifa'],
        'cuota_aniversario': validado['cuota_aniversario'],
        'cantidad': validado['cantidad'],
    }

    if not archivo and not (solicitud and solicitud.comprobante):
        raise ValueError('Debes adjuntar un comprobante')

    if solicitud is None:
        solicitud = SolicitudPagoPortal(**common)
    else:
        for key, value in common.items():
            setattr(solicitud, key, value)

    if archivo:
        solicitud.comprobante = archivo

    solicitud.full_clean()
    solicitud.save()
    return solicitud


@csrf_exempt
@require_http_methods(["GET", "POST"])
def portal_solicitudes_view(request):
    profile, error = _require_portal_user(request)
    if error:
        return error

    if request.method == 'GET':
        solicitudes = [serializar_solicitud(s) for s in listar_solicitudes_usuario(profile.user)]
        return JsonResponse({'success': True, 'solicitudes': solicitudes})

    try:
        solicitud = _crear_o_actualizar_solicitud(request, profile)
        return JsonResponse({'success': True, 'solicitud': serializar_solicitud(solicitud)}, status=201)
    except (ValueError, AsignacionBeneficio.DoesNotExist, AsignacionRifa.DoesNotExist) as exc:
        return _json_error(str(exc))
    except json.JSONDecodeError:
        return _json_error('JSON invalido')


@csrf_exempt
@require_http_methods(["POST"])
def portal_solicitudes_grupo_view(request):
    profile, error = _require_portal_user(request)
    if error:
        return error

    try:
        data = _parse_request_data(request)
        items_raw = data.get('items')
        items = json.loads(items_raw) if isinstance(items_raw, str) else (items_raw or [])
        if not items:
            raise ValueError('Debes seleccionar al menos un item para pagar')

        fecha_pago = _parsear_fecha_pago(data.get('fecha_pago'))
        cuenta_destino = _obtener_cuenta_destino(data.get('cuenta_bancaria_destino_id'))
        archivo = request.FILES.get('comprobante')

        grupo = crear_grupo_solicitud(
            profile,
            items,
            {
                'fecha_pago': fecha_pago,
                'cuenta_bancaria_destino': cuenta_destino,
                'numero_comprobante': str(data.get('numero_comprobante', '')).strip(),
                'descripcion': str(data.get('descripcion', '')).strip(),
            },
            archivo,
        )
        return JsonResponse({'success': True, 'grupo': serializar_grupo_solicitud(grupo)}, status=201)
    except (ValueError, AsignacionBeneficio.DoesNotExist, AsignacionRifa.DoesNotExist) as exc:
        return _json_error(str(exc))
    except (json.JSONDecodeError, TypeError):
        return _json_error('JSON invalido')


@csrf_exempt
@require_http_methods(["GET", "POST"])
def portal_solicitud_detalle_view(request, solicitud_id):
    profile, error = _require_portal_user(request)
    if error:
        return error

    try:
        solicitud = SolicitudPagoPortal.objects.get(id=solicitud_id, portal_user=profile.user)
    except SolicitudPagoPortal.DoesNotExist:
        return _json_error('Solicitud no encontrada', 404)

    if request.method == 'GET':
        return JsonResponse({'success': True, 'solicitud': serializar_solicitud(solicitud)})

    if not solicitud.puede_ser_corregida:
        return _json_error('Solo se pueden corregir solicitudes observadas o expiradas', 400)

    try:
        solicitud = _crear_o_actualizar_solicitud(request, profile, solicitud=solicitud)
        return JsonResponse({'success': True, 'solicitud': serializar_solicitud(solicitud)})
    except (ValueError, AsignacionBeneficio.DoesNotExist, AsignacionRifa.DoesNotExist) as exc:
        return _json_error(str(exc))
    except json.JSONDecodeError:
        return _json_error('JSON invalido')


@require_http_methods(["GET"])
def tesoreria_solicitudes_portal_view(request):
    _, error = _require_tesoreria(request)
    if error:
        return error

    estado = str(request.GET.get('estado', '')).strip().lower()
    busqueda = str(request.GET.get('q', '')).strip()
    try:
        page = max(int(request.GET.get('page', 1)), 1)
    except ValueError:
        page = 1

    page_size = 10
    qs = SolicitudPagoPortal.objects.select_related(
        'voluntario', 'revisada_por', 'asignacion_beneficio__beneficio', 'asignacion_rifa__rifa'
    ).filter(grupo__isnull=True).order_by('-created_at')

    if estado and estado not in ['todos', 'all']:
        estado_real = 'aprobada' if estado == 'pagado' else estado
        qs = qs.filter(estado=estado_real)

    if busqueda:
        qs = qs.filter(
            Q(nombre_pago__icontains=busqueda)
            | Q(voluntario__nombre__icontains=busqueda)
            | Q(voluntario__apellido_paterno__icontains=busqueda)
            | Q(voluntario__apellido_materno__icontains=busqueda)
            | Q(voluntario__rut__icontains=busqueda)
        )

    paginator = Paginator(qs, page_size)
    try:
        page_obj = paginator.page(page)
    except EmptyPage:
        page_obj = paginator.page(paginator.num_pages or 1)

    solicitudes = [serializar_solicitud(s) for s in page_obj.object_list]
    solicitudes_simples = SolicitudPagoPortal.objects.filter(grupo__isnull=True)
    grupos_qs = GrupoSolicitudPago.objects.all()
    pendientes = solicitudes_simples.filter(estado='pendiente').count() + grupos_qs.filter(estado='pendiente').count()
    resumen = {
        'total': solicitudes_simples.count() + grupos_qs.count(),
        'pendientes': pendientes,
        'pagados': solicitudes_simples.filter(estado='aprobada').count() + grupos_qs.filter(estado='aprobada').count(),
        'observadas': solicitudes_simples.filter(estado='observada').count() + grupos_qs.filter(estado='observada').count(),
        'rechazadas': solicitudes_simples.filter(estado='rechazada').count() + grupos_qs.filter(estado='rechazada').count(),
        'expiradas': solicitudes_simples.filter(estado='expirada').count() + grupos_qs.filter(estado='expirada').count(),
    }
    return JsonResponse({
        'success': True,
        'solicitudes': solicitudes,
        'pendientes': pendientes,
        'summary': resumen,
        'filters': {
            'estado': estado or 'todos',
            'q': busqueda,
        },
        'pagination': {
            'page': page_obj.number,
            'page_size': page_size,
            'total_pages': paginator.num_pages,
            'total_items': paginator.count,
            'has_previous': page_obj.has_previous(),
            'has_next': page_obj.has_next(),
            'start_index': page_obj.start_index() if paginator.count else 0,
            'end_index': page_obj.end_index() if paginator.count else 0,
        }
    })


@require_http_methods(["GET"])
def tesoreria_grupos_portal_view(request):
    _, error = _require_tesoreria(request)
    if error:
        return error

    estado = str(request.GET.get('estado', '')).strip().lower()
    qs = GrupoSolicitudPago.objects.select_related('voluntario', 'revisada_por').prefetch_related('items').order_by('-created_at')

    if estado and estado not in ['todos', 'all']:
        estado_real = 'aprobada' if estado == 'pagado' else estado
        qs = qs.filter(estado=estado_real)

    grupos = [serializar_grupo_solicitud(g) for g in qs[:100]]
    return JsonResponse({'success': True, 'grupos': grupos})


def _aprobar_solicitud(solicitud, reviewer):
    comprobante_base64 = _archivo_a_data_url(solicitud.comprobante)
    datos_pago = {
        'fecha_pago': solicitud.fecha_pago,
        'metodo_pago': 'transferencia',
        'numero_comprobante': solicitud.numero_comprobante,
        'observaciones': solicitud.descripcion,
        'cuenta_bancaria': solicitud.cuenta_bancaria_destino,
        'comprobante_base64': comprobante_base64,
    }

    if solicitud.tipo_pago == 'cuota':
        pago = registrar_pago_cuota(
            solicitud.voluntario_id,
            solicitud.cuota_mes,
            solicitud.cuota_anio,
            solicitud.monto_solicitado,
            datos_pago,
            reviewer,
        )
        solicitud.pago_cuota = pago
    elif solicitud.tipo_pago == 'beneficio':
        pago = registrar_pago_beneficio(
            solicitud.asignacion_beneficio_id,
            solicitud.tipo_pago_beneficio,
            solicitud.cantidad,
            solicitud.monto_solicitado,
            datos_pago,
            reviewer,
        )
        solicitud.pago_beneficio = pago
    elif solicitud.tipo_pago == 'aniversario':
        pago = registrar_pago_aniversario(solicitud.cuota_aniversario_id, solicitud.voluntario_id,
                                          datos_pago, reviewer)
        solicitud.pago_cuota_aniversario = pago
    else:
        pago = registrar_pago_rifa(
            solicitud.asignacion_rifa_id,
            solicitud.monto_solicitado,
            {**datos_pago, 'es_extra': solicitud.asignacion_rifa.pagos.exists()},
            reviewer,
        )
        solicitud.pago_rifa = pago

    solicitud.estado = 'aprobada'
    solicitud.feedback_tesorero = ''
    solicitud.observada_hasta = None
    solicitud.revisada_por = reviewer
    solicitud.revisada_at = timezone.now()
    solicitud.aprobada_at = timezone.now()

    if solicitud.tipo_pago == 'cuota':
        from .utils_email import enviar_comprobante_cuota
        enviar_comprobante_cuota(pago, solicitud.voluntario)
    elif solicitud.tipo_pago == 'beneficio':
        from .utils_email import enviar_comprobante_beneficio
        enviar_comprobante_beneficio(pago, solicitud.voluntario, solicitud.asignacion_beneficio.beneficio)
    elif solicitud.tipo_pago == 'aniversario':
        from .utils_email import enviar_comprobante_aniversario
        enviar_comprobante_aniversario(pago, solicitud.voluntario)
    else:
        from .utils_email import enviar_comprobante_rifa
        enviar_comprobante_rifa(pago, solicitud.voluntario, solicitud.asignacion_rifa.rifa)

    solicitud.save()


def _aprobar_grupo(grupo, reviewer):
    """
    Registra los pagos de todos los items del grupo de forma atomica: si
    cualquiera falla (cuota duplicada, tarjetas insuficientes, rifa cerrada),
    se revierte el grupo completo y queda 'pendiente' para reintentar sin
    riesgo de cobrar dos veces los items que si habian pasado.
    """
    comprobante_base64 = _archivo_a_data_url(grupo.comprobante)

    with transaction.atomic():
        primer_item = True
        # order_by('id') fija el orden en que el voluntario armo el carrito
        # (el ordering por defecto del modelo es '-created_at').
        for item in grupo.items.order_by('id'):
            # Idempotencia: si un intento anterior (previo a esta correccion)
            # alcanzo a registrar el pago de este item, no se vuelve a cobrar.
            if item.estado == 'aprobada':
                continue

            datos_pago = {
                'fecha_pago': grupo.fecha_pago,
                'metodo_pago': 'transferencia',
                'numero_comprobante': grupo.numero_comprobante,
                'observaciones': grupo.descripcion,
                'cuenta_bancaria': grupo.cuenta_bancaria_destino,
                # El voucher es uno solo para todo el grupo: se guarda su
                # base64 solo en el primer pago para no escribir N copias del
                # archivo en la base. El resto lo resuelve por el FileField
                # compartido de cada SolicitudPagoPortal del grupo.
                'comprobante_base64': comprobante_base64 if primer_item else None,
            }

            if item.tipo_pago == 'cuota':
                pago = registrar_pago_cuota(
                    item.voluntario_id, item.cuota_mes, item.cuota_anio,
                    item.monto_solicitado, datos_pago, reviewer,
                )
                item.pago_cuota = pago
            elif item.tipo_pago == 'beneficio':
                pago = registrar_pago_beneficio(
                    item.asignacion_beneficio_id, item.tipo_pago_beneficio,
                    item.cantidad, item.monto_solicitado, datos_pago, reviewer,
                )
                item.pago_beneficio = pago
            elif item.tipo_pago == 'aniversario':
                pago = registrar_pago_aniversario(item.cuota_aniversario_id, item.voluntario_id,
                                                  datos_pago, reviewer)
                item.pago_cuota_aniversario = pago
            else:
                pago = registrar_pago_rifa(
                    item.asignacion_rifa_id, item.monto_solicitado,
                    {**datos_pago, 'es_extra': item.asignacion_rifa.pagos.exists()},
                    reviewer,
                )
                item.pago_rifa = pago

            item.estado = 'aprobada'
            item.feedback_tesorero = ''
            item.revisada_por = reviewer
            item.revisada_at = timezone.now()
            item.aprobada_at = timezone.now()
            item.save()
            primer_item = False

        grupo.estado = 'aprobada'
        grupo.feedback_tesorero = ''
        grupo.observada_hasta = None
        grupo.revisada_por = reviewer
        grupo.revisada_at = timezone.now()
        grupo.aprobada_at = timezone.now()
        grupo.save()

    # El comprobante se envia recien cuando el grupo quedo efectivamente
    # guardado como aprobado.
    enviar_comprobante_grupo(grupo, grupo.voluntario)


@csrf_exempt
@require_http_methods(["POST"])
def tesoreria_grupo_accion_view(request, grupo_id):
    _, error = _require_tesoreria(request)
    if error:
        return error

    try:
        grupo = GrupoSolicitudPago.objects.prefetch_related('items').get(id=grupo_id)
    except GrupoSolicitudPago.DoesNotExist:
        return _json_error('Grupo no encontrado', 404)

    if grupo.estado not in ['pendiente', 'observada']:
        return _json_error('El grupo ya fue cerrado', 400)

    try:
        data = _parse_request_data(request)
        accion = str(data.get('accion', '')).strip().lower()
        feedback = str(data.get('feedback', '')).strip()

        if accion == 'aprobar':
            _aprobar_grupo(grupo, request.user)
            return JsonResponse({'success': True, 'grupo': serializar_grupo_solicitud(grupo)})

        if accion == 'observar':
            # Un grupo observado quedaria congelado: el voluntario no tiene un
            # flujo de correccion por grupo. Se rechaza con motivo y el
            # voluntario reenvia un carrito nuevo.
            return _json_error(
                'La accion Observar no esta disponible para solicitudes combinadas. '
                'Rechaza el grupo indicando el motivo para que el voluntario lo reenvie corregido.'
            )

        if accion == 'rechazar':
            if not feedback:
                return _json_error('Debes indicar el motivo del rechazo')
            grupo.estado = 'rechazada'
            grupo.feedback_tesorero = feedback
            grupo.observada_hasta = None
            grupo.revisada_por = request.user
            grupo.revisada_at = timezone.now()
            grupo.save()
            grupo.items.update(estado='rechazada', feedback_tesorero=feedback)
            enviar_notificacion_rechazo(grupo.voluntario, feedback, f'Grupo #{grupo.id}')
            return JsonResponse({'success': True, 'grupo': serializar_grupo_solicitud(grupo)})

        return _json_error('Accion invalida')
    except ValueError as exc:
        return _json_error(str(exc))
    except json.JSONDecodeError:
        return _json_error('JSON invalido')


@csrf_exempt
@require_http_methods(["POST"])
def tesoreria_solicitud_accion_view(request, solicitud_id):
    _, error = _require_tesoreria(request)
    if error:
        return error

    try:
        solicitud = SolicitudPagoPortal.objects.select_related(
            'asignacion_beneficio', 'asignacion_rifa'
        ).get(id=solicitud_id)
    except SolicitudPagoPortal.DoesNotExist:
        return _json_error('Solicitud no encontrada', 404)

    if solicitud.estado not in ['pendiente', 'observada']:
        return _json_error('La solicitud ya fue cerrada', 400)

    try:
        data = _parse_request_data(request)
        accion = str(data.get('accion', '')).strip().lower()
        feedback = str(data.get('feedback', '')).strip()

        if accion == 'aprobar':
            _aprobar_solicitud(solicitud, request.user)
            return JsonResponse({'success': True, 'solicitud': serializar_solicitud(solicitud)})

        if accion == 'observar':
            if not feedback:
                return _json_error('Debes indicar retroalimentacion para observar la solicitud')
            solicitud.estado = 'observada'
            solicitud.feedback_tesorero = feedback
            solicitud.observada_hasta = crear_feedback_observacion()
            solicitud.revisada_por = request.user
            solicitud.revisada_at = timezone.now()
            solicitud.save()
            return JsonResponse({'success': True, 'solicitud': serializar_solicitud(solicitud)})

        if accion == 'rechazar':
            if not feedback:
                return _json_error('Debes indicar el motivo del rechazo')
            solicitud.estado = 'rechazada'
            solicitud.feedback_tesorero = feedback
            solicitud.observada_hasta = None
            solicitud.revisada_por = request.user
            solicitud.revisada_at = timezone.now()
            solicitud.save()
            enviar_notificacion_rechazo(solicitud.voluntario, feedback, solicitud.nombre_pago)
            return JsonResponse({'success': True, 'solicitud': serializar_solicitud(solicitud)})

        return _json_error('Accion invalida')
    except ValueError as exc:
        return _json_error(str(exc))
    except json.JSONDecodeError:
        return _json_error('JSON invalido')


@require_http_methods(["GET"])
def tesoreria_credenciales_portal_view(request):
    _, error = _require_tesoreria(request)
    if error:
        return error

    perfiles = PortalVoluntarioProfile.objects.select_related('user', 'voluntario').order_by(
        'voluntario__apellido_paterno', 'voluntario__nombre'
    )
    data = [serializar_credencial_portal(profile) for profile in perfiles]
    return JsonResponse({
        'success': True,
        'credenciales': data,
        'password_generica': PORTAL_PASSWORD_INICIAL,
    })


@csrf_exempt
@require_http_methods(["GET", "POST"])
def portal_telegram_generar_codigo_view(request):
    """
    Devuelve un código de un solo uso para vincular el Telegram del voluntario.
    GET: estado de vinculación. POST: genera (o regenera) el código.
    """
    from .telegram_utils import asignar_codigo_vinculacion, CODIGO_VALIDEZ_MIN

    profile, error = _require_portal_user(request)
    if error:
        return error

    if request.method == 'GET':
        return JsonResponse({
            'success': True,
            'vinculado': bool(profile.telegram_chat_id),
        })

    codigo = asignar_codigo_vinculacion(profile)
    return JsonResponse({
        'success': True,
        'codigo': codigo,
        'usuario': profile.user.username,
        'validez_min': CODIGO_VALIDEZ_MIN,
        'bot': 'Tesoreria_Sexta_bot',
    })


@require_http_methods(["GET"])
def portal_asistencias_view(request):
    """
    Asistencias del voluntario logueado, por año calendario (ene-dic).
    Porcentaje = eventos asistidos / eventos que cuentan para el ranking
    (desde su fecha de ingreso si entró ese año).
    """
    from .models import DetalleAsistencia, EventoAsistencia

    profile, error = _require_portal_user(request)
    if error:
        return error

    voluntario = profile.voluntario
    hoy = timezone.localdate()
    try:
        anio = int(request.GET.get('anio') or hoy.year)
    except ValueError:
        return _json_error('Año inválido')

    desde = date(anio, 1, 1)
    if voluntario.fecha_ingreso and voluntario.fecha_ingreso > desde:
        desde = voluntario.fecha_ingreso
    hasta = min(date(anio, 12, 31), hoy)

    eventos = EventoAsistencia.objects.filter(suma_ranking=True, fecha__gte=desde, fecha__lte=hasta)
    asistidos_ids = set(DetalleAsistencia.objects
                        .filter(voluntario=voluntario, evento__in=eventos)
                        .values_list('evento_id', flat=True))

    nombres = dict(EventoAsistencia.TIPO_CHOICES)
    por_tipo = {}
    for ev_id, tipo in eventos.values_list('id', 'tipo'):
        t = por_tipo.setdefault(tipo, {'tipo': nombres.get(tipo, tipo), 'total': 0, 'asistidas': 0})
        t['total'] += 1
        if ev_id in asistidos_ids:
            t['asistidas'] += 1
    for t in por_tipo.values():
        t['porcentaje'] = round(t['asistidas'] * 100 / t['total'], 1) if t['total'] else 0

    total = sum(t['total'] for t in por_tipo.values())
    asistidas = len(asistidos_ids)
    ultimas = [
        {'fecha': e.fecha.isoformat(), 'tipo': e.get_tipo_display(), 'descripcion': e.descripcion}
        for e in eventos.filter(id__in=asistidos_ids).order_by('-fecha')[:10]
    ]
    anios = sorted({f.year for f in EventoAsistencia.objects.dates('fecha', 'year')} | {hoy.year}, reverse=True)

    return JsonResponse({
        'success': True,
        'anio': anio,
        'anios': anios,
        'total_eventos': total,
        'asistidas': asistidas,
        'porcentaje': round(asistidas * 100 / total, 1) if total else 0,
        'por_tipo': sorted(por_tipo.values(), key=lambda t: -t['total']),
        'ultimas': ultimas,
    })
