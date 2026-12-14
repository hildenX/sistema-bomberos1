"""Hoja de Datos en el portal: página, guardado, historial y PDF. Cada quien ve solo las suyas."""
import re

from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .hoja_datos import MAX_LARGO, PAGINAS, generar_pdf_hoja_datos, limpiar_datos
from .models import HojaDatos
from .portal_views import _json_error, _parse_request_data, _require_portal_user


def hoja_datos_page(request):
    _, error = _require_portal_user(request)
    if error:
        return redirect('/portal/')
    return render(request, 'portal_voluntario/hoja-datos.html', {'paginas': PAGINAS, 'max_largo': MAX_LARGO})


def _resumen(hoja):
    return {
        'id': hoja.id,
        'codigo': hoja.datos.get('codigo', ''),
        'fecha': hoja.datos.get('fecha', ''),
        'direccion': hoja.datos.get('direccion', ''),
        'actualizada': hoja.updated_at.isoformat(),
    }


def _leer_datos(request):
    data = _parse_request_data(request)
    datos = limpiar_datos(data.get('datos') if isinstance(data, dict) else None)
    if not datos:
        raise ValueError('La hoja está vacía')
    return datos


@csrf_exempt
@require_http_methods(["GET", "POST"])
def portal_hojas_view(request):
    profile, error = _require_portal_user(request)
    if error:
        return error
    if request.method == 'GET':
        hojas = HojaDatos.objects.filter(registrado_por=profile.user)[:50]
        return JsonResponse({'success': True, 'hojas': [_resumen(h) for h in hojas]})
    try:
        datos = _leer_datos(request)
    except ValueError as exc:
        return _json_error(str(exc))
    hoja = HojaDatos.objects.create(datos=datos, registrado_por=profile.user)
    return JsonResponse({'success': True, 'hoja': _resumen(hoja)}, status=201)


@csrf_exempt
@require_http_methods(["GET", "PUT", "DELETE"])
def portal_hoja_detalle_view(request, hoja_id):
    profile, error = _require_portal_user(request)
    if error:
        return error
    hoja = HojaDatos.objects.filter(id=hoja_id, registrado_por=profile.user).first()
    if not hoja:
        return _json_error('Hoja no encontrada', 404)
    if request.method == 'DELETE':
        hoja.delete()
        return JsonResponse({'success': True})
    if request.method == 'PUT':
        try:
            hoja.datos = _leer_datos(request)
        except ValueError as exc:
            return _json_error(str(exc))
        hoja.save()
    return JsonResponse({'success': True, 'hoja': _resumen(hoja), 'datos': hoja.datos})


@require_http_methods(["GET"])
def portal_hoja_pdf_view(request, hoja_id):
    profile, error = _require_portal_user(request)
    if error:
        return error
    hoja = HojaDatos.objects.filter(id=hoja_id, registrado_por=profile.user).first()
    if not hoja:
        return _json_error('Hoja no encontrada', 404)
    codigo = re.sub(r'[^A-Za-z0-9-]+', '_', hoja.datos.get('codigo', '')).strip('_') or 'sin_clave'
    fecha = hoja.datos.get('fecha') or hoja.created_at.date().isoformat()
    respuesta = HttpResponse(generar_pdf_hoja_datos(hoja.datos), content_type='application/pdf')
    respuesta['Content-Disposition'] = f'attachment; filename="Hoja_de_datos_{codigo}_{fecha}.pdf"'
    return respuesta
