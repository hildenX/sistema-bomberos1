"""
Rol de guardias: calendario mensual que se llena casilla por casilla, con la
misma forma de la planilla Excel de la compañía (que también se puede importar).
"""
import json
import re
import unicodedata
import zipfile
from datetime import date, datetime

from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from .models import CasillaRolGuardia, CuotaGuardia, Voluntario
from .permissions import autorizar_request, tiene_permiso

VOLUNTARIOS_POR_TURNO = 5
POSICIONES = {'a_cargo': 1, 'conductor': 1, 'voluntario': VOLUNTARIOS_POR_TURNO}
# Claves que pertenecen al cargo y no a una persona
CLAVES_CARGO = {'601': 'Teniente Primero', '602': 'Teniente Segundo', '603': 'Teniente Tercero', '604': 'Teniente Cuarto'}
MAX_EXCEL = 5 * 1024 * 1024
MAX_CUOTA = 31
MAX_TEXTO = CasillaRolGuardia._meta.get_field('texto').max_length
RE_CASILLA = re.compile(r'\s*(A\s+CARGO|CONDUCTOR|VOLUNTARIO)\b\s*[:;]?\s*(.*)', re.IGNORECASE | re.DOTALL)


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
        buscado = re.sub(r'^vh\.? ', '', _normalizar(texto))  # VH = voluntario honorario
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
    return JsonResponse({
        'success': True,
        'puede_editar': tiene_permiso(request.user, 'guardias', 'edit'),
        'solo_guardias': not tiene_permiso(request.user, 'voluntarios', 'view'),
        'casillas': [_serializar(c) for c in casillas],
        'cuotas': {str(c.voluntario_id): c.cantidad for c in CuotaGuardia.objects.filter(voluntario__estado_bombero='activo')},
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
    casilla, _ = CasillaRolGuardia.objects.update_or_create(**lugar, defaults=_datos_casilla(Directorio(), texto))
    return JsonResponse({'success': True, 'casilla': _serializar(casilla)})


def _anios_servicio(voluntario):
    if not voluntario.fecha_base_antiguedad:
        return None
    return voluntario.antiguedad_detallada()['años']


@require_http_methods(["GET", "PUT"])
def rol_guardias_cuotas_view(request):
    """GET: la cuota mensual de cada voluntario activo. PUT {voluntario_id, cantidad}: la ajusta (null la quita)."""
    autorizado, respuesta = autorizar_request(request, 'guardias', 'view' if request.method == 'GET' else 'edit')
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
