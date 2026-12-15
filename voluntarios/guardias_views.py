"""
Guardias en el portal del voluntario: el voluntario de guardia registra el
reporte y les aparece a todos los que participaron.
"""
from datetime import datetime, timedelta

from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .models import CasillaRolGuardia, ReporteGuardia, Voluntario
from .portal_views import _json_error, _parse_request_data, _require_portal_user

# Plazo para que quien registró una guardia la pueda borrar si se equivocó
HORAS_PARA_BORRAR = 24


def _persona(voluntario):
    return {
        'id': voluntario.id,
        'nombre': voluntario.nombre_completo(),
        'clave': voluntario.clave_bombero or '',
    }


def _puede_borrar(guardia, user):
    return (guardia.registrado_por_id == user.id
            and timezone.now() - guardia.created_at < timedelta(hours=HORAS_PARA_BORRAR))


def _serializar(guardia, profile):
    conductores = list(guardia.conductores.all())
    voluntarios = list(guardia.voluntarios.all())
    yo = profile.voluntario_id
    if guardia.a_cargo_id == yo:
        mi_rol = 'A cargo'
    elif any(v.id == yo for v in conductores):
        mi_rol = 'Conductor'
    elif any(v.id == yo for v in voluntarios):
        mi_rol = 'Voluntario'
    else:
        mi_rol = None  # solo la registró

    registro = getattr(guardia.registrado_por, 'portal_profile', None) if guardia.registrado_por else None
    local = timezone.localtime(guardia.fecha_hora)
    return {
        'id': guardia.id,
        'tipo': guardia.get_tipo_display(),
        'fecha': local.date().isoformat(),
        'hora': local.strftime('%H:%M'),
        'a_cargo': _persona(guardia.a_cargo),
        'conductores': [_persona(v) for v in conductores],
        'voluntarios': [_persona(v) for v in voluntarios],
        'observaciones': guardia.observaciones,
        'mi_rol': mi_rol,
        'registrada_por': registro.voluntario.nombre_completo() if registro else '',
        'puede_borrar': _puede_borrar(guardia, profile.user),
    }


def _ids(valor):
    if not isinstance(valor, list):
        raise ValueError('Lista de voluntarios inválida')
    return {int(v) for v in valor}


def _crear_guardia(request, profile):
    try:
        data = _parse_request_data(request)
        tipo = data.get('tipo')
        if tipo not in dict(ReporteGuardia.TIPO_CHOICES):
            return _json_error('Selecciona el tipo de guardia')
        if not data.get('a_cargo'):
            return _json_error('Selecciona quién está a cargo')
        a_cargo = int(data['a_cargo'])
        conductores = _ids(data.get('conductores') or [])
        # Cada persona va una sola vez: el cargo y la conducción mandan sobre "voluntario"
        voluntarios = _ids(data.get('voluntarios') or []) - conductores - {a_cargo}
        fecha_hora = timezone.make_aware(datetime.strptime(f"{data.get('fecha')} {data.get('hora')}", '%Y-%m-%d %H:%M'))
        observaciones = str(data.get('observaciones') or '').strip()
    except (ValueError, TypeError, AttributeError):
        return _json_error('Revisa los datos: hay un campo inválido')

    if fecha_hora > timezone.now() + timedelta(minutes=10):
        return _json_error('La fecha de la guardia no puede ser futura')

    todos = {a_cargo} | conductores | voluntarios
    if Voluntario.objects.filter(id__in=todos, estado_bombero='activo').count() != len(todos):
        return _json_error('Hay un voluntario que no existe o no está activo')

    if ReporteGuardia.objects.filter(tipo=tipo, fecha_hora=fecha_hora).exists():
        return _json_error('Esa guardia ya está registrada', 409)

    with transaction.atomic():
        guardia = ReporteGuardia.objects.create(
            tipo=tipo, fecha_hora=fecha_hora, a_cargo_id=a_cargo,
            observaciones=observaciones, registrado_por=profile.user,
        )
        guardia.conductores.set(conductores)
        guardia.voluntarios.set(voluntarios)
    return JsonResponse({'success': True, 'guardia': _serializar(guardia, profile)}, status=201)


@csrf_exempt
@require_http_methods(["GET", "POST"])
def portal_guardias_view(request):
    """GET: guardias en que participó o que registró el voluntario. POST: registrar una."""
    profile, error = _require_portal_user(request)
    if error:
        return error
    if request.method == 'POST':
        return _crear_guardia(request, profile)

    yo = profile.voluntario
    mias = Q(a_cargo=yo) | Q(conductores=yo) | Q(voluntarios=yo)
    guardias = (ReporteGuardia.objects
                .filter(mias | Q(registrado_por=profile.user)).distinct()
                .select_related('a_cargo', 'registrado_por__portal_profile__voluntario')
                .prefetch_related('conductores', 'voluntarios')[:30])
    anio = timezone.localdate().year
    reportes = ReporteGuardia.objects.filter(mias, fecha_hora__year=anio).distinct()
    rol = _guardias_rol_cumplidas(yo, anio)
    # Una guardia del rol que además se registró con el formulario cuenta una vez
    repetidas = {_turno_del_reporte(r) for r in reportes} & rol
    return JsonResponse({
        'success': True,
        'anio': anio,
        'total_anio': reportes.count() + len(rol - repetidas),
        'del_rol': len(rol),
        'guardias': [_serializar(g, profile) for g in guardias],
    })


def _guardias_rol_cumplidas(voluntario, anio):
    """{(fecha, turno)} del rol de guardias que el Teniente Cuarto marcó como cumplidas por el voluntario."""
    del_anio = CasillaRolGuardia.objects.filter(fecha__year=anio)
    propias = del_anio.filter(voluntario=voluntario, asistencia='asistio').values_list('fecha', 'turno')
    reemplazos = del_anio.filter(reemplazo=voluntario, asistencia='reemplazo').values_list('fecha', 'turno')
    return set(propias) | set(reemplazos)


def _turno_del_reporte(reporte):
    """(fecha, turno) del rol al que corresponde una guardia registrada (la nocturna se registra a veces de madrugada)."""
    momento = timezone.localtime(reporte.fecha_hora)
    fecha = momento.date()
    if reporte.tipo == 'nocturna' and momento.hour < 14:
        fecha -= timedelta(days=1)
    return (fecha, reporte.tipo)


@csrf_exempt
@require_http_methods(["DELETE"])
def portal_guardia_detalle_view(request, guardia_id):
    profile, error = _require_portal_user(request)
    if error:
        return error
    guardia = ReporteGuardia.objects.filter(id=guardia_id, registrado_por=profile.user).first()
    if not guardia:
        return _json_error('Guardia no encontrada', 404)
    if not _puede_borrar(guardia, profile.user):
        return _json_error(f'Solo se puede borrar dentro de las primeras {HORAS_PARA_BORRAR} horas', 403)
    guardia.delete()
    return JsonResponse({'success': True})


@require_http_methods(["GET"])
def portal_guardias_voluntarios_view(request):
    """Voluntarios activos para armar la guardia (solo nombre y clave)."""
    profile, error = _require_portal_user(request)
    if error:
        return error
    activos = Voluntario.objects.filter(estado_bombero='activo').order_by('apellido_paterno', 'nombre')
    return JsonResponse({'success': True, 'voluntarios': [_persona(v) for v in activos]})
