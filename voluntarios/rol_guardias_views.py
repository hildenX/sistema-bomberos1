"""
Rol de guardias: calendario mensual que se llena casilla por casilla, con la
misma forma de la planilla Excel de la compañía (que también se puede importar).
"""
import json
import math
import re
import unicodedata
import zipfile
from datetime import date, datetime, time, timedelta

from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from .models import CasillaRolGuardia, CuotaGuardia, UbicacionCuartel, Voluntario
from .permissions import autorizar_request, tiene_permiso

VOLUNTARIOS_POR_TURNO = 5
POSICIONES = {'a_cargo': 1, 'conductor': 1, 'voluntario': VOLUNTARIOS_POR_TURNO}
# Claves que pertenecen al cargo y no a una persona
CLAVES_CARGO = {'601': 'Teniente Primero', '602': 'Teniente Segundo', '603': 'Teniente Tercero', '604': 'Teniente Cuarto'}
MAX_EXCEL = 5 * 1024 * 1024
MAX_CUOTA = 31
MAX_TEXTO = CasillaRolGuardia._meta.get_field('texto').max_length
# Lo que va antes del nombre en la planilla: "VH" (voluntario honorario) o el cargo ("Tte 4", "Capitán")
RE_PREFIJO = re.compile(
    r'^(?:vh\.?|tte\.?\s*\d+|teniente(?:\s*\d+|\s+(?:primero|segundo|tercero|cuarto))?'
    r'|capitan|director|secretari[oa]|tesorer[oa]|ayudante)\s+'
)
RE_CASILLA = re.compile(r'\s*(A\s+CARGO|CONDUCTOR|VOLUNTARIO)\b\s*[:;]?\s*(.*)', re.IGNORECASE | re.DOTALL)


ASISTENCIA_VACIA = {'asistencia': '', 'reemplazo_texto': '', 'reemplazo': None, 'recupera_fecha': None}
PERSONA_VACIA = {**ASISTENCIA_VACIA, 'autoregistro_en': None, 'autoregistro_distancia': None}
# Para marcar desde el celular
MARGEN_ANTES = timedelta(minutes=30)
PRECISION_MAXIMA = 150  # metros; con más error la ubicación no sirve para comprobar nada
RADIO_MINIMO, RADIO_MAXIMO = 30, 2000


def _ahora():
    return timezone.now()


def ventana_turno(fecha, turno):
    """Desde y hasta cuándo dura un turno, en hora de Chile."""
    if turno == 'diurna':
        inicio, horas = time(14), 7  # 14:00 a 21:00
    elif cuenta_para_cuota(fecha, turno):
        inicio, horas = time(21), 17  # nocturna de fin de semana: 21:00 a 14:00
    else:
        inicio, horas = time(22), 10  # semanal: 22:00 a 08:00
    comienzo = timezone.make_aware(datetime.combine(fecha, inicio))
    return comienzo, comienzo + timedelta(hours=horas)


def distancia_metros(lat1, lng1, lat2, lng2):
    r = 6371000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2)
    return round(2 * r * math.asin(math.sqrt(a)))


def _coordenadas(data):
    """(lat, lng, precisión) válidos o ValueError."""
    lat, lng, precision = (float(data[k]) for k in ('latitud', 'longitud', 'precision'))
    if not all(map(math.isfinite, (lat, lng, precision))) or not (-90 <= lat <= 90 and -180 <= lng <= 180) or precision < 0:
        raise ValueError
    return lat, lng, precision


def cuenta_para_cuota(fecha, turno):
    """Fin de semana: viernes noche, sábado día y noche, domingo día. El resto es turno semanal."""
    dia = fecha.weekday()
    return (dia == 4 and turno == 'nocturna') or dia == 5 or (dia == 6 and turno == 'diurna')


def _error(mensaje, status=400):
    return JsonResponse({'success': False, 'error': mensaje}, status=status)


def _normalizar(texto):
    sin_tildes = unicodedata.normalize('NFD', str(texto or '')).encode('ascii', 'ignore').decode()
    return ' '.join(sin_tildes.lower().split())


class Directorio:
    """Reconoce a los voluntarios activos por su clave o por su nombre corto."""

    def __init__(self):
        self.personas = []
        for v in Voluntario.objects.filter(estado_bombero='activo').order_by('apellido_paterno', 'nombre'):
            self.personas.append({
                'id': v.id,
                'clave': (v.clave_bombero or '').strip(),
                'nombres': _normalizar(v.nombre).split(),
                'paterno': _normalizar(v.apellido_paterno),
                'materno': _normalizar(v.apellido_materno),
                'corto': f"{(v.nombre or '').split(' ')[0]} {v.apellido_paterno or ''}".strip(),
                'completo': v.nombre_completo(),
            })
        cortos = [_normalizar(p['corto']) for p in self.personas]
        for p in self.personas:
            # Si dos personas comparten el nombre corto, se usa el completo para distinguirlas
            p['etiqueta'] = p['corto'] if cortos.count(_normalizar(p['corto'])) == 1 else p['completo']

    def buscar(self, texto):
        """Retorna la persona, o None si no existe o si calza con más de una."""
        buscado = RE_PREFIJO.sub('', _normalizar(texto))
        if not buscado:
            return None
        for criterio in (lambda p: _normalizar(p['clave']), lambda p: _normalizar(p['etiqueta']),
                         lambda p: _normalizar(p['completo'])):
            exactas = [p for p in self.personas if criterio(p) == buscado]
            if exactas:
                return exactas[0] if len(exactas) == 1 else None

        candidatas = [p for p in self.personas if self._calza(p, buscado)]
        if len(candidatas) > 1:
            # "Bruno Ejemplo" es Bruno Iván antes que Oscar Bruno
            primero = buscado.split()[0]
            candidatas = [p for p in candidatas if p['nombres'][0] == primero]
        return candidatas[0] if len(candidatas) == 1 else None

    @staticmethod
    def _calza(persona, buscado):
        """Nombres (o iniciales) + apellido paterno y, si viene, el materno."""
        paterno = persona['paterno']
        if not paterno or not persona['nombres']:
            return False
        for apellidos in (f"{paterno} {persona['materno']}".strip(), paterno):
            if buscado.endswith(f' {apellidos}'):
                pedidos = buscado[:-len(apellidos)].split()
                return (any(len(n) > 1 for n in pedidos)
                        and all(any(real == n or (len(n) == 1 and real.startswith(n)) for real in persona['nombres'])
                                for n in pedidos))
        return False


def _serializar(casilla):
    return {
        'fecha': casilla.fecha.isoformat(),
        'turno': casilla.turno,
        'rol': casilla.rol,
        'posicion': casilla.posicion,
        'texto': casilla.texto,
        'voluntario_id': casilla.voluntario_id,
        'cargo': CLAVES_CARGO.get(casilla.texto, ''),
        'asistencia': casilla.asistencia,
        'reemplazo_texto': casilla.reemplazo_texto,
        'reemplazo_id': casilla.reemplazo_id,
        'recupera_fecha': casilla.recupera_fecha.isoformat() if casilla.recupera_fecha else None,
        'autoregistro_en': timezone.localtime(casilla.autoregistro_en).isoformat() if casilla.autoregistro_en else None,
        'autoregistro_distancia': casilla.autoregistro_distancia,
    }


def _datos_casilla(directorio, texto):
    persona = directorio.buscar(texto)
    # Se respeta lo escrito ("604", "VH Nombre Apellido"); solo se corrige la escritura del nombre simple
    if persona and _normalizar(texto) == _normalizar(persona['etiqueta']):
        texto = persona['etiqueta']
    return {'texto': texto, 'voluntario_id': persona['id'] if persona else None}


@require_http_methods(["GET"])
def rol_guardias_view(request):
    """GET /api/rol-guardias/?anio=2027&mes=1"""
    autorizado, respuesta = autorizar_request(request, 'guardias', 'view')
    if not autorizado:
        return respuesta
    try:
        inicio = date(int(request.GET.get('anio', '')), int(request.GET.get('mes', '')), 1)
    except (ValueError, OverflowError):
        return _error('Mes inválido')
    casillas = CasillaRolGuardia.objects.filter(fecha__year=inicio.year, fecha__month=inicio.month)
    puede_editar = tiene_permiso(request.user, 'guardias', 'edit')
    return JsonResponse({
        'success': True,
        'puede_editar': puede_editar,
        'solo_guardias': not tiene_permiso(request.user, 'voluntarios', 'view'),
        'casillas': [_serializar(c) for c in casillas],
        # Las cuotas solo las ve quien edita el rol; el resto ve solo el calendario
        'cuotas': {str(c.voluntario_id): c.cantidad for c in CuotaGuardia.objects.filter(voluntario__estado_bombero='activo')} if puede_editar else {},
        'voluntarios': [{'id': p['id'], 'etiqueta': p['etiqueta'], 'clave': p['clave']} for p in Directorio().personas],
    })


@require_http_methods(["PUT"])
def rol_guardias_casilla_view(request):
    """Guarda una casilla. Con el texto vacío, la borra."""
    autorizado, respuesta = autorizar_request(request, 'guardias', 'edit')
    if not autorizado:
        return respuesta
    try:
        data = json.loads(request.body)
        fecha = date.fromisoformat(data['fecha'])
        turno, rol, posicion = data['turno'], data['rol'], data['posicion']
        texto = ' '.join(str(data.get('texto') or '').split())
        valida = (turno in dict(CasillaRolGuardia.TURNO_CHOICES) and rol in POSICIONES
                  and type(posicion) is int and 0 <= posicion < POSICIONES[rol])
    except (ValueError, TypeError, KeyError, AttributeError):
        return _error('Datos inválidos')
    if not valida:
        return _error('Casilla inválida')
    if turno == 'diurna' and fecha.weekday() < 5:
        return _error('La guardia diurna es solo sábado y domingo')
    if len(texto) > MAX_TEXTO:
        return _error(f'El nombre no puede pasar de {MAX_TEXTO} caracteres')

    lugar = {'fecha': fecha, 'turno': turno, 'rol': rol, 'posicion': posicion}
    if not texto:
        CasillaRolGuardia.objects.filter(**lugar).delete()
        return JsonResponse({'success': True, 'casilla': None})
    datos = _datos_casilla(Directorio(), texto)
    anterior = CasillaRolGuardia.objects.filter(**lugar).first()
    if anterior and (anterior.voluntario_id != datos['voluntario_id'] or _normalizar(anterior.texto) != _normalizar(datos['texto'])):
        datos.update(PERSONA_VACIA)  # lo marcado era de otra persona
    casilla, _ = CasillaRolGuardia.objects.update_or_create(**lugar, defaults=datos)
    return JsonResponse({'success': True, 'casilla': _serializar(casilla)})


@require_http_methods(["PUT"])
def rol_guardias_asistencia_view(request):
    """Marca qué pasó en una guardia: asistió, dejó reemplazo (a quién), recuperará otro día o no asistió."""
    autorizado, respuesta = autorizar_request(request, 'guardias', 'edit')
    if not autorizado:
        return respuesta
    try:
        data = json.loads(request.body)
        lugar = {'fecha': date.fromisoformat(data['fecha']), 'turno': data['turno'], 'rol': data['rol'],
                 'posicion': data['posicion']}
        asistencia = data.get('asistencia') or ''
        reemplazo = ' '.join(str(data.get('reemplazo') or '').split())
        recupera = date.fromisoformat(data['recupera_fecha']) if data.get('recupera_fecha') else None
    except (ValueError, TypeError, KeyError, AttributeError):
        return _error('Datos inválidos')
    if asistencia not in dict(CasillaRolGuardia.ASISTENCIA_CHOICES):
        return _error('Marca inválida')
    casilla = CasillaRolGuardia.objects.filter(**lugar).first() if type(lugar['posicion']) is int else None
    if not casilla:
        return _error('Esa casilla está vacía', 404)

    cambios = dict(ASISTENCIA_VACIA, asistencia=asistencia)
    if asistencia in ('asistio', 'falto') and casilla.fecha > timezone.localdate():
        return _error('Esa guardia todavía no ocurre')
    if asistencia == 'reemplazo':
        if not reemplazo:
            return _error('Escribe quién lo reemplazó')
        if len(reemplazo) > MAX_TEXTO:
            return _error(f'El nombre no puede pasar de {MAX_TEXTO} caracteres')
        datos = _datos_casilla(Directorio(), reemplazo)
        if casilla.voluntario_id and datos['voluntario_id'] == casilla.voluntario_id:
            return _error('El reemplazo tiene que ser otra persona')
        cambios.update(reemplazo_texto=datos['texto'], reemplazo_id=datos['voluntario_id'])
        del cambios['reemplazo']
    if asistencia == 'recupera':
        if not recupera:
            return _error('Indica qué día recuperará')
        if recupera <= casilla.fecha:
            return _error('El día que recupera tiene que ser después de la guardia')
        cambios['recupera_fecha'] = recupera
    for campo, valor in cambios.items():
        setattr(casilla, campo, valor)
    casilla.save()
    return JsonResponse({'success': True, 'casilla': _serializar(casilla)})


@require_http_methods(["GET"])
def portal_rol_guardias_view(request):
    """GET /api/portal/rol-guardias/?anio=&mes=: las guardias del rol del voluntario del portal."""
    from .portal_views import _require_portal_user

    profile, error = _require_portal_user(request)
    if error:
        return error
    hoy = timezone.localdate()
    try:
        inicio = date(int(request.GET.get('anio') or hoy.year), int(request.GET.get('mes') or hoy.month), 1)
    except (ValueError, OverflowError):
        return _error('Mes inválido')
    voluntario = profile.voluntario
    del_mes = CasillaRolGuardia.objects.filter(fecha__year=inicio.year, fecha__month=inicio.month)

    ahora = _ahora()

    def detalle(c):
        inicio, fin = ventana_turno(c.fecha, c.turno)
        return {
            **_serializar(c),
            'fin_de_semana': cuenta_para_cuota(c.fecha, c.turno),
            'puede_marcar': (c.voluntario_id == voluntario.id and not c.asistencia and not c.autoregistro_en
                             and inicio - MARGEN_ANTES <= ahora <= fin),
            'horario': f"{timezone.localtime(inicio):%H:%M} a {timezone.localtime(fin):%H:%M}",
            'marcar_desde': timezone.localtime(inicio - MARGEN_ANTES).isoformat() if ahora < inicio - MARGEN_ANTES else None,
        }

    mias = [detalle(c) for c in del_mes.filter(voluntario=voluntario)]
    reemplazos = [{**detalle(c), 'titular': c.texto} for c in del_mes.filter(reemplazo=voluntario)]
    cuota = CuotaGuardia.objects.filter(voluntario=voluntario).values_list('cantidad', flat=True).first()
    # Un mismo turno cuenta una vez aunque esté anotado dos veces
    fin_de_semana = {(g['fecha'], g['turno']) for g in mias if g['fin_de_semana']}
    cumplidas = {(g['fecha'], g['turno']) for g in mias if g['fin_de_semana'] and g['asistencia'] in ('asistio', 'reemplazo')}
    return JsonResponse({
        'success': True,
        'anio': inicio.year,
        'mes': inicio.month,
        'cuota': cuota,
        'fin_de_semana': len(fin_de_semana),
        'cumplidas': len(cumplidas),
        'guardias': mias,
        'reemplazos': reemplazos,
    })


@require_http_methods(["GET"])
def portal_calendario_guardias_view(request):
    """GET /api/portal/rol-guardias/calendario/?anio=&mes=: el rol completo del mes, solo para mirar.
    Lleva los nombres anotados, no lo que pasó en la guardia de cada uno."""
    from .portal_views import _require_portal_user

    profile, error = _require_portal_user(request)
    if error:
        return error
    try:
        inicio = date(int(request.GET.get('anio', '')), int(request.GET.get('mes', '')), 1)
    except (ValueError, OverflowError):
        return _error('Mes inválido')
    casillas = CasillaRolGuardia.objects.filter(fecha__year=inicio.year, fecha__month=inicio.month)
    campos = ('fecha', 'turno', 'rol', 'posicion', 'texto', 'voluntario_id', 'cargo')
    return JsonResponse({
        'success': True,
        'puede_editar': False,
        'yo': profile.voluntario_id,
        'casillas': [{k: v for k, v in _serializar(c).items() if k in campos} for c in casillas],
        'voluntarios': [],
        'cuotas': {},
    })


@require_http_methods(["POST"])
def portal_marcar_guardia_view(request):
    """El voluntario marca desde su celular que está en el cuartel; queda por confirmar."""
    from .portal_views import _require_portal_user

    profile, error = _require_portal_user(request)
    if error:
        return error
    try:
        data = json.loads(request.body)
        lugar = {'fecha': date.fromisoformat(data['fecha']), 'turno': data['turno'], 'rol': data['rol'],
                 'posicion': data['posicion']}
        lat, lng, precision = _coordenadas(data)
    except (ValueError, TypeError, KeyError, AttributeError):
        return _error('Datos inválidos')
    casilla = CasillaRolGuardia.objects.filter(**lugar, voluntario=profile.voluntario).first() if type(lugar['posicion']) is int else None
    if not casilla:
        return _error('No tienes esa guardia en el rol', 404)
    if casilla.asistencia or casilla.autoregistro_en:
        return _error('Esa guardia ya está marcada')
    inicio, fin = ventana_turno(casilla.fecha, casilla.turno)
    ahora = _ahora()
    if ahora < inicio - MARGEN_ANTES:
        return _error(f"Tu guardia todavía no empieza. Puedes marcar desde las {timezone.localtime(inicio - MARGEN_ANTES):%H:%M}")
    if ahora > fin:
        return _error('Tu guardia ya terminó. Pídele al Teniente Cuarto que la marque')
    cuartel = UbicacionCuartel.objects.first()
    if not cuartel:
        return _error('Todavía no está fijada la ubicación del cuartel. Avísale al Teniente Cuarto')
    if precision > PRECISION_MAXIMA:
        return _error(f'Tu ubicación es poco precisa (±{round(precision)} m). Activa el GPS o espera unos segundos y vuelve a intentar')
    distancia = distancia_metros(lat, lng, cuartel.latitud, cuartel.longitud)
    if distancia > cuartel.radio_metros:
        return _error(f'Estás a {distancia} m del cuartel. Tienes que estar en el cuartel para marcar')
    casilla.autoregistro_en = ahora
    casilla.autoregistro_distancia = distancia
    casilla.save(update_fields=['autoregistro_en', 'autoregistro_distancia'])
    return JsonResponse({'success': True, 'casilla': _serializar(casilla)})


@require_http_methods(["GET", "PUT"])
def rol_guardias_cuartel_view(request):
    """GET: si está fijada la ubicación del cuartel. PUT {latitud, longitud, precision, radio_metros?}: la fija."""
    autorizado, respuesta = autorizar_request(request, 'guardias', 'view' if request.method == 'GET' else 'edit')
    if not autorizado:
        return respuesta
    cuartel = UbicacionCuartel.objects.first()
    if request.method == 'PUT':
        try:
            data = json.loads(request.body)
            lat, lng, precision = _coordenadas(data)
            radio = data.get('radio_metros', cuartel.radio_metros if cuartel else 150)
            if type(radio) is not int or not RADIO_MINIMO <= radio <= RADIO_MAXIMO:
                return _error(f'El radio debe ser entre {RADIO_MINIMO} y {RADIO_MAXIMO} metros')
        except (ValueError, TypeError, KeyError, AttributeError):
            return _error('Datos inválidos')
        if precision > PRECISION_MAXIMA:
            return _error(f'La ubicación es poco precisa (±{round(precision)} m). Activa el GPS o espera unos segundos y vuelve a intentar')
        cuartel = cuartel or UbicacionCuartel()
        cuartel.latitud, cuartel.longitud, cuartel.radio_metros, cuartel.actualizado_por = lat, lng, radio, request.user
        cuartel.save()
    return JsonResponse({
        'success': True,
        'configurado': bool(cuartel),
        'radio_metros': cuartel.radio_metros if cuartel else None,
        'actualizado_en': timezone.localtime(cuartel.actualizado_en).isoformat() if cuartel else None,
    })


def _anios_servicio(voluntario):
    if not voluntario.fecha_base_antiguedad:
        return None
    return voluntario.antiguedad_detallada()['años']


@require_http_methods(["GET", "PUT"])
def rol_guardias_cuotas_view(request):
    """GET: la cuota mensual de cada voluntario activo. PUT {voluntario_id, cantidad}: la ajusta (null la quita)."""
    autorizado, respuesta = autorizar_request(request, 'guardias', 'edit')
    if not autorizado:
        return respuesta
    if request.method == 'GET':
        cuotas = dict(CuotaGuardia.objects.values_list('voluntario_id', 'cantidad'))
        etiquetas = {p['id']: p['etiqueta'] for p in Directorio().personas}
        activos = Voluntario.objects.filter(estado_bombero='activo').order_by('apellido_paterno', 'nombre')
        return JsonResponse({
            'success': True,
            'puede_editar': tiene_permiso(request.user, 'guardias', 'edit'),
            'solo_guardias': not tiene_permiso(request.user, 'voluntarios', 'view'),
            'voluntarios': [{
                'id': v.id,
                'etiqueta': etiquetas.get(v.id, v.nombre_completo()),
                'clave': (v.clave_bombero or '').strip(),
                'anios': _anios_servicio(v),
                'cuota': cuotas.get(v.id),
            } for v in activos],
        })

    try:
        data = json.loads(request.body)
        voluntario_id, cantidad = data['voluntario_id'], data.get('cantidad')
        valida = type(voluntario_id) is int and (cantidad is None or (type(cantidad) is int and 0 <= cantidad <= MAX_CUOTA))
    except (ValueError, TypeError, KeyError, AttributeError):
        return _error('Datos inválidos')
    if not valida:
        return _error(f'La cuota debe ser un número entre 0 y {MAX_CUOTA}')
    voluntario = Voluntario.objects.filter(id=voluntario_id, estado_bombero='activo').first()
    if not voluntario:
        return _error('El voluntario no existe o no está activo', 404)
    if cantidad is None:
        CuotaGuardia.objects.filter(voluntario=voluntario).delete()
    else:
        CuotaGuardia.objects.update_or_create(voluntario=voluntario, defaults={'cantidad': cantidad})
    return JsonResponse({'success': True, 'voluntario_id': voluntario.id, 'cantidad': cantidad})


def _leer_planilla(archivo):
    """Retorna [(fecha, turno, rol, posicion, texto)] desde la planilla de la compañía."""
    libro = load_workbook(archivo, data_only=True)
    hoja = libro['GUARDIAS'] if 'GUARDIAS' in libro.sheetnames else libro.worksheets[0]
    celdas = {(c.row, c.column): c.value for fila in hoja.iter_rows(max_row=200, max_col=60) for c in fila
              if c.value is not None}
    encontradas = []
    for (fila, columna), valor in sorted(celdas.items()):
        if not isinstance(valor, datetime):
            continue
        fecha = valor.date()
        # El encabezado DIURNA / NOCTURNA va justo sobre la fecha; entre semana no lleva
        turno = 'diurna' if _normalizar(celdas.get((fila - 1, columna))).startswith('diurna') else 'nocturna'
        usadas = dict.fromkeys(POSICIONES, 0)
        for abajo in range(fila + 1, fila + 1 + sum(POSICIONES.values())):
            partes = RE_CASILLA.fullmatch(str(celdas.get((abajo, columna), '')))
            if not partes:
                continue
            rol = _normalizar(partes[1]).replace(' ', '_')
            texto = ' '.join(partes[2].split())[:MAX_TEXTO]
            if texto and usadas[rol] < POSICIONES[rol]:
                encontradas.append((fecha, turno, rol, usadas[rol], texto))
                usadas[rol] += 1
    return encontradas


@require_http_methods(["POST"])
def rol_guardias_importar_view(request):
    """Reemplaza el mes completo con el de la planilla subida."""
    autorizado, respuesta = autorizar_request(request, 'guardias', 'edit')
    if not autorizado:
        return respuesta
    archivo = request.FILES.get('archivo')
    if not archivo:
        return _error('Selecciona el archivo Excel')
    if archivo.size > MAX_EXCEL:
        return _error('El archivo es muy grande (máximo 5 MB)')
    try:
        filas = _leer_planilla(archivo)
    except (InvalidFileException, zipfile.BadZipFile, KeyError, ValueError, OSError):
        return _error('No se pudo leer el archivo. Debe ser un Excel .xlsx')
    if not filas:
        return _error('No se encontraron guardias en el archivo')
    meses = {(f[0].year, f[0].month) for f in filas}
    if len(meses) > 1:
        return _error('El archivo tiene fechas de más de un mes. Revisa las fechas')
    if len({f[:4] for f in filas}) != len(filas):
        return _error('El archivo tiene un mismo turno repetido. Revisa las fechas')
    if any(turno == 'diurna' and fecha.weekday() < 5 for fecha, turno, *_ in filas):
        return _error('El archivo tiene una guardia diurna entre lunes y viernes. Revisa las fechas')

    anio, mes = meses.pop()
    directorio = Directorio()
    with transaction.atomic():
        CasillaRolGuardia.objects.filter(fecha__year=anio, fecha__month=mes).delete()
        CasillaRolGuardia.objects.bulk_create([
            CasillaRolGuardia(fecha=fecha, turno=turno, rol=rol, posicion=posicion, **_datos_casilla(directorio, texto))
            for fecha, turno, rol, posicion, texto in filas
        ])
    return JsonResponse({'success': True, 'anio': anio, 'mes': mes, 'total': len(filas)})
