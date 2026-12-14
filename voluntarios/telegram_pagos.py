"""
Lógica de pagos del bot de Telegram (etapa 2).

Reglas:
- Solo deja registrar lo que el voluntario debe de verdad (deudas reales del sistema).
- El comprobante (boucher) es OBLIGATORIO.
- Nunca aprueba: crea la SolicitudPagoPortal en estado 'pendiente', igual que el portal web.
- Reusa validar_item_pago (única fuente de la validación del dinero), sin duplicar.
"""
from decimal import Decimal

from django.utils import timezone

from .models import PortalVoluntarioProfile, SolicitudPagoPortal
from .portal_utils import (
    crear_grupo_solicitud,
    deudas_aniversario_portal,
    deudas_beneficios_portal,
    deudas_cuotas_portal,
    deudas_rifas_portal,
    validar_archivo_comprobante,
    validar_item_pago,
)
from .permissions import RolBomberos, obtener_rol_usuario

ROLES_TESORERIA = [RolBomberos.TESORERO, RolBomberos.DIRECTOR, RolBomberos.SUPER_ADMIN]


def _pesos(valor):
    return f"${int(valor):,}".replace(',', '.')


def listar_deudas_para_bot(voluntario):
    """
    Devuelve la lista de ítems pagables, cada uno con la etiqueta para el botón
    y el item_data listo para validar_item_pago.
    """
    deudas = []

    for c in deudas_aniversario_portal(voluntario):
        deudas.append({
            'tipo_pago': 'aniversario',
            'label': f"{c['nombre']} · {_pesos(c['monto'])}",
            'item_data': {'monto': c['monto'], 'cuota_aniversario_id': c['cuota_aniversario_id']},
        })

    for b in deudas_beneficios_portal(voluntario):
        # Pago del total pendiente normal (tarjetas disponibles)
        cantidad = b['tarjetas_disponibles']
        if cantidad <= 0:
            continue
        monto = float(Decimal(str(cantidad)) * Decimal(str(b['precio_por_tarjeta'])))
        deudas.append({
            'tipo_pago': 'beneficio',
            'label': f"{b['nombre']} · {cantidad} tarjetas · {_pesos(monto)}",
            'item_data': {
                'monto': monto,
                'asignacion_beneficio_id': b['asignacion_id'],
                'tipo_pago_beneficio': 'normal',
                'cantidad': cantidad,
            },
        })

    cuotas = deudas_cuotas_portal(voluntario)
    for item in cuotas['items']:
        deudas.append({
            'tipo_pago': 'cuota',
            'label': f"{item['nombre']} · {_pesos(item['monto'])}",
            'item_data': {'monto': item['monto'], 'cuota_mes': item['mes'], 'cuota_anio': item['anio']},
        })

    for r in deudas_rifas_portal(voluntario):
        if not r['puede_pagar'] or r['monto_pendiente'] <= 0:
            continue
        deudas.append({
            'tipo_pago': 'rifa',
            'label': f"{r['nombre']} · {_pesos(r['monto_pendiente'])}",
            'item_data': {'monto': r['monto_pendiente'], 'asignacion_rifa_id': r['asignacion_id']},
        })

    return deudas


def crear_solicitud_bot(profile, deuda, archivo_django):
    """
    Valida el ítem y el comprobante, y crea la SolicitudPagoPortal pendiente.
    Devuelve la solicitud creada. Levanta ValueError con mensaje para el usuario.
    """
    validar_archivo_comprobante(archivo_django)
    validado = validar_item_pago(profile.voluntario, deuda['tipo_pago'], deuda['item_data'])

    solicitud = SolicitudPagoPortal(
        voluntario=profile.voluntario,
        portal_user=profile.user,
        tipo_pago=validado['tipo_pago'],
        nombre_pago=validado['nombre_pago'],
        monto_solicitado=validado['monto'],
        fecha_pago=timezone.localdate(),
        descripcion='Registrado por el bot de Telegram',
        numero_comprobante='',
        cuenta_bancaria_destino=None,
        estado='pendiente',
        cuota_mes=validado['cuota_mes'],
        cuota_anio=validado['cuota_anio'],
        asignacion_beneficio=validado['asignacion_beneficio'],
        tipo_pago_beneficio=validado['tipo_pago_beneficio'],
        asignacion_rifa=validado['asignacion_rifa'],
        cuota_aniversario=validado['cuota_aniversario'],
        cantidad=validado['cantidad'],
    )
    solicitud.comprobante = archivo_django
    solicitud.full_clean()
    solicitud.save()
    return solicitud


def crear_grupo_bot(profile, deudas, archivo_django):
    """
    Crea un pago AGRUPADO (varias deudas con un solo comprobante) reusando
    crear_grupo_solicitud. Devuelve el grupo. Levanta ValueError con mensaje.
    """
    items = [{'tipo_pago': d['tipo_pago'], **d['item_data']} for d in deudas]
    datos_comunes = {
        'fecha_pago': timezone.localdate(),
        'cuenta_bancaria_destino': None,
        'numero_comprobante': '',
        'descripcion': 'Registrado por el bot de Telegram',
    }
    return crear_grupo_solicitud(profile, items, datos_comunes, archivo_django)


def tesoreros_con_telegram():
    """chat_ids de Telegram de quienes pueden revisar pagos (tesorero/director/admin)."""
    chats = []
    perfiles = (PortalVoluntarioProfile.objects
                .select_related('user')
                .filter(activo=True, telegram_chat_id__isnull=False))
    for p in perfiles:
        if obtener_rol_usuario(p.user) in ROLES_TESORERIA:
            chats.append(p.telegram_chat_id)
    return chats
