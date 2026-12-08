"""
Hoja "Datos de Llamados" del Cuerpo de Bomberos de Puerto Montt.

La hoja se define UNA sola vez (PAGINAS) y de ahí salen tanto el formulario en
pantalla (templates/portal_voluntario/hoja-datos.html) como el PDF, para que
siempre tengan los mismos campos en el mismo orden.
"""
import io
from datetime import datetime

from django.contrib.staticfiles import finders
from reportlab.lib.colors import HexColor, black
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

MAX_LARGO = 300


# ---------- Definición de la hoja (anchos en px, como en pantalla; None = ocupa lo que quede) ----------

def _campo(name, label='', w=None, tipo='text', **extra):
    return {'clase': 'campo', 'name': name, 'label': label, 'w': w, 'tipo': tipo, **extra}


def _check(name, label, grupo=''):
    return {'clase': 'check', 'name': name, 'label': label, 'grupo': grupo}


def _texto(label, nota=False):
    return {'clase': 'texto', 'label': label, 'nota': nota}


def _fila(*celdas, gap=0):
    return {'clase': 'fila', 'gap': gap, 'celdas': list(celdas)}


def _varias_lineas(name, label, lineas, gap=2):
    """Un campo que sigue en más renglones: name, name_2, name_3..."""
    return [_fila(_campo(name, label), gap=gap)] + [_fila(_campo(f'{name}_{i}')) for i in range(2, lineas + 1)]


def _persona(name, label, gap=0):
    return _fila(_campo(name, label), _campo(f'{name}_run', 'RUN:', 150, 'rut'),
                 _campo(f'{name}_fono', 'FONO:', 150, 'tel'), gap=gap)


PAGINAS = [
    [
        {'clase': 'cabecera', 'celdas': [_campo('datos_n', 'DATOS Nº:', tipo='tel'), _campo('folio_n', 'FOLIO Nº:', tipo='tel')]},
        _fila(_campo('codigo', 'CODIGO EMERGENCIA:', 340), _campo('hora', 'HR:', 180, 'time', actual=True)),
        _fila(_campo('fecha', 'FECHA:', 300, 'date', actual=True)),
        _fila(_campo('al_mando', 'AL MANDO DEL CUERPO:'), _campo('al_mando_cia', 'CIA:', 150)),
        _fila(_campo('direccion', 'DIRECCION:'), _campo('direccion_n', 'Nº:', 80)),
        _fila(_campo('poblacion', 'POBLACION:'), _campo('comuna', 'COMUNA:')),
        _persona('propietario', 'PROPIETARIO:', gap=2),
        _persona('arrendatario', 'ARRENDATARIO:'),
        _persona('encargado', 'ENCARGADO:'),
        _fila(_campo('representante_legal', 'REPRESENTANTE LEGAL:'), gap=2),
        _fila(_campo('grupo_familiar', 'GRUPO FAMILIAR:'), gap=2),
        _fila(_campo('adultos', 'ADULTOS', 150, 'tel'), _campo('menores', 'MENORES', 150, 'tel'),
              _campo('trabajadores', 'TOTAL DE TRABAJADORES:', tipo='tel')),
        _fila(_texto('TIPO CONSTRUCCION:'), gap=2),
        _fila(_check('uso_casa', 'CASA HABITACION'), _check('uso_local', 'LOCAL COMERCIAL'), _check('uso_industria', 'INDUSTRIA'),
              _check('uso_otro', 'OTRO'), _campo('uso_otro_texto')),
        _fila(_check('mat_hormigon', 'HORMIGON ARMADO'), _check('mat_ladrillo', 'LADRILLO'), _check('mat_madera', 'MADERA'),
              _check('mat_metal', 'ESTRUCT. MET.'), _check('mat_otro', 'OTRO'), _campo('mat_otro_texto')),
        _fila(_campo('pisos', 'PISOS:', tipo='tel'), _campo('techo', 'TECHO:'), gap=2),
        *_varias_lineas('inicio_fuego', 'LUGAR DE INICIO DEL FUEGO:', 2),
        *_varias_lineas('origen', 'ORIGEN:', 2),
        *_varias_lineas('causa', 'CAUSA:', 2),
        _fila(_campo('dano', 'DAÑO DEL INMUEBLE:', 250, 'tel', sufijo='%'), gap=3),
        _fila(_texto('SEGUROS'), _check('seguros_si', 'SI', 'seguros'), _check('seguros_no', 'NO', 'seguros'),
              _campo('seguros_compania', 'COMPAÑIA:'), gap=1),
        *_varias_lineas('maquinas', 'MAQUINAS QUE CONCURREN AL LUGAR:', 2),
        _fila(_texto('TIPO DE VEHICULO SINIESTRADO - ACCIDENTADO'), gap=2),
        _fila(_check('veh_automovil', 'AUTOMOVIL'), _check('veh_bus', 'BUS'), _check('veh_camion', 'CAMION'),
              _check('veh_camioneta', 'CAMIONETA'), _check('veh_otro', 'OTRO'), _campo('veh_otro_texto')),
        _fila(_campo('veh1_marca', 'MARCA:'), _campo('veh1_patente', 'PATENTE:'), gap=2),
        _fila(_campo('veh2_marca', 'MARCA:'), _campo('veh2_patente', 'PATENTE:')),
        {
            'clase': 'tabla',
            'columnas': [('NOMBRE COMPLETO LESIONADO', 45), ('EDAD', 15), ('SEXO', 15), ('LESIONES', 25)],
            'filas': [{'n': i, 'celdas': [_campo(f'lesionado{i}_{c}') for c in ('nombre', 'edad', 'sexo', 'lesiones')]}
                      for i in range(1, 6)],
        },
    ],
    [
        {'clase': 'titulo', 'label': 'EMERGENCIA MAT-PEL'},
        _fila(_campo('matpel_producto', 'NOMBRE PRODUCTO INVOLUCRADO:'), gap=2),
        _fila(_campo('matpel_cantidad', 'CANTIDAD:', 300)),
        _fila(_campo('matpel_contaminados', 'NUMERO PERSONAS CONTAMINADAS:', 400)),
        *_varias_lineas('matpel_obs', 'OBSERVACIONES GENERALES:', 4),
        _fila(_campo('oficial_seguridad', 'OFICIAL DE SEGURIDAD:'), gap=3),
        _fila(_campo('denunciante', 'DENUNCIANTE Y Nº TELÉFONO:'), gap=2),
        *_varias_lineas('primera_maquina', 'PRIMERA MAQUINA HORA Y A CARGO:', 2),
        _fila(_campo('retiro_ultima', 'HORA RETIRO ULTIMA MAQUINA:'), gap=2),
        _fila(_campo('total_asistencia', 'TOTAL ASISTENCIA:'), gap=2),
        {'clase': 'titulo', 'label': 'VOLUNTARIOS LESIONADOS'},
        _fila(_campo('vl_nombre', 'NOMBRE COMPLETO VOLUNTARIO:'), _campo('vl_cia', 'CIA:', 150)),
        _fila(_campo('vl_rut', 'RUT:', 400, 'rut'), gap=1),
        _fila(_campo('vl_lugar', 'LUGAR DEL ACCIDENTE:'), _texto('(incendio, ejercicio, cia, etc)', nota=True), gap=1),
        _fila(_campo('vl_tipo', 'TIPO DEL ACCIDENTE:'), gap=1),
        _fila(_texto('DENUNCIA A CARABINEROS'), _check('carabineros_si', 'SI', 'carabineros'),
              _check('carabineros_no', 'NO', 'carabineros'), _campo('carabineros_responsable', 'RESPONSABLE:'), gap=1),
        _fila(_campo('vl_traslado', 'LUGAR DE TRASLADO:'), gap=1),
        _fila(_campo('vl_parrafo', 'Nº PARRAFO Y Nº FOLIO:'), _campo('vl_carabinero', 'NOMBRE CARABINERO:'), gap=1),
        *_varias_lineas('vl_obs', 'OBSERVACIONES GENERALES:', 4),
        {'clase': 'firmas', 'celdas': [
            _campo('firma_peritaje', lineas=['FIRMA Y CLAVE', 'ENCARGADO PERITAJE']),
            _campo('firma_cargo', lineas=['FIRMA DEL OFICIAL O', 'VOLUNTARIO A CARGO']),
        ]},
    ],
]


def _celdas():
    for pagina in PAGINAS:
        for bloque in pagina:
            yield from bloque.get('celdas', [])
            if bloque['clase'] == 'tabla':
                for fila in bloque['filas']:
                    yield from fila['celdas']


CAMPOS = {c['name']: c for c in _celdas() if 'name' in c}


def limpiar_datos(datos):
    """Deja solo campos de la hoja, con el tipo correcto. Levanta ValueError si no es válido."""
    if not isinstance(datos, dict):
        raise ValueError('Datos inválidos')
    limpios = {}
    for name, celda in CAMPOS.items():
        valor = datos.get(name)
        if celda['clase'] == 'check':
            if valor is True:
                limpios[name] = True
            continue
        valor = str(valor or '').strip()
        if len(valor) > MAX_LARGO:
            raise ValueError(f'Hay un campo con más de {MAX_LARGO} caracteres')
        if not valor:
            continue
        if celda['tipo'] == 'date':
            datetime.strptime(valor, '%Y-%m-%d')
        elif celda['tipo'] in ('text', 'rut'):
            valor = valor.upper()
        limpios[name] = valor
    return limpios


# ---------- PDF ----------

AZUL = HexColor('#000080')
PX = 0.75  # px de pantalla a puntos
FUENTE = 'Helvetica-Bold'
T_LABEL, T_VALOR = 8.25, 9.75
ALTO_FILA = 18
GAPS = {0: 0, 1: 2, 2: 4, 3: 6}


class _Hoja:
    def __init__(self, datos):
        self.datos = datos
        self.buffer = io.BytesIO()
        self.c = canvas.Canvas(self.buffer, pagesize=A4)
        self.c.setTitle('Datos de Llamados')
        self.x0 = 10 * mm
        self.ancho = A4[0] - 20 * mm

    def texto(self, x, y, txt, tam=T_LABEL, color=AZUL, fuente=FUENTE):
        self.c.setFillColor(color)
        self.c.setFont(fuente, tam)
        self.c.drawString(x, y, txt)

    def valor(self, celda, x, y, ancho, centrado=False):
        """Línea azul con el valor encima; si no cabe se achica para no perder texto."""
        self.c.setStrokeColor(AZUL)
        self.c.setLineWidth(0.75)
        self.c.line(x, y - 2.5, x + ancho, y - 2.5)
        txt = self.datos.get(celda['name'], '')
        if not txt:
            return
        if celda['tipo'] == 'date':
            txt = datetime.strptime(txt, '%Y-%m-%d').strftime('%d-%m-%Y')
        natural = stringWidth(txt, FUENTE, T_VALOR)
        util = ancho - 4
        tam = max(6, min(T_VALOR, T_VALOR * util / natural))
        largo = stringWidth(txt, FUENTE, tam)
        escala = min(1, util / largo)
        t = self.c.beginText(x + 2 + ((util - largo * escala) / 2 if centrado else 0), y)
        t.setFont(FUENTE, tam)
        t.setFillColor(black)
        t.setHorizScale(escala * 100)
        t.textOut(txt)
        t.setHorizScale(100)
        self.c.drawText(t)

    def campo(self, celda, x, y, ancho):
        if celda['label']:
            self.texto(x, y, celda['label'])
            corrido = stringWidth(celda['label'], FUENTE, T_LABEL) + 4
            x, ancho = x + corrido, ancho - corrido
        if celda.get('sufijo'):
            ancho -= 12
            self.texto(x + ancho + 3, y, celda['sufijo'])
        self.valor(celda, x, y, ancho)

    def check(self, celda, x, y):
        self.c.setStrokeColor(AZUL)
        self.c.setLineWidth(0.75)
        self.c.roundRect(x, y - 2, 10, 10, 1.5)
        if self.datos.get(celda['name']):
            self.c.setStrokeColor(black)
            self.c.setLineWidth(1.4)
            self.c.line(x + 2.2, y + 0.2, x + 7.8, y + 5.8)
            self.c.line(x + 2.2, y + 5.8, x + 7.8, y + 0.2)
        self.texto(x + 14, y, celda['label'])

    def ancho_fijo(self, celda):
        if celda['clase'] == 'check':
            return 14 + stringWidth(celda['label'], FUENTE, T_LABEL)
        if celda['clase'] == 'texto':
            return stringWidth(celda['label'], FUENTE, T_LABEL)
        return celda['w'] * PX if celda['w'] else None

    def fila(self, celdas, y):
        sep = 10 if any(c['clase'] == 'check' for c in celdas) else 7.5
        anchos = [self.ancho_fijo(c) for c in celdas]
        flexibles = anchos.count(None)
        if flexibles:
            resto = self.ancho - sep * (len(celdas) - 1) - sum(a for a in anchos if a)
            anchos = [resto / flexibles if a is None else a for a in anchos]
        x = self.x0
        for celda, ancho in zip(celdas, anchos):
            if celda['clase'] == 'check':
                self.check(celda, x, y)
            elif celda['clase'] == 'texto':
                self.texto(x, y, celda['label'], fuente='Helvetica' if celda['nota'] else FUENTE)
            else:
                self.campo(celda, x, y, ancho)
            x += ancho + sep

    def cabecera(self, bloque, y):
        logo = finders.find('img/logo_cbpm.png')
        if logo:
            self.c.drawImage(logo, self.x0 + 30, y - 58, width=90, height=63, preserveAspectRatio=True)
        self.c.setFillColor(AZUL)
        self.c.setFont(FUENTE, 9)
        self.c.drawCentredString(self.x0 + 75, y - 68, 'CUERPO DE BOMBEROS')
        self.c.drawCentredString(self.x0 + 75, y - 79, 'PUERTO MONTT')
        self.c.setFont(FUENTE, 15)
        self.c.drawCentredString(A4[0] / 2, y - 28, 'DATOS DE LLAMADOS')
        for i, celda in enumerate(bloque['celdas']):
            self.campo(celda, self.x0 + self.ancho - 135, y - 12 - i * 22, 135)
        return y - 104

    def tabla(self, bloque, y):
        y -= 8
        x, xs = self.x0, []
        for titulo, pct in bloque['columnas']:
            self.texto(x, y, titulo)
            xs.append((x, self.ancho * pct / 100))
            x += self.ancho * pct / 100
        y -= ALTO_FILA
        for fila in bloque['filas']:
            for i, (celda, (x, ancho)) in enumerate(zip(fila['celdas'], xs)):
                corrido = 0
                if i == 0:
                    self.texto(x, y, f"{fila['n']}.-")
                    corrido = 15
                self.valor(celda, x + corrido, y, ancho - corrido - 10)
            y -= ALTO_FILA
        return y

    def firmas(self, bloque):
        y, ancho = 62, 225
        for celda, x in zip(bloque['celdas'], (self.x0, self.x0 + self.ancho - ancho)):
            # La firma a mano va sobre la línea; nombre y clave, debajo
            self.c.setStrokeColor(AZUL)
            self.c.setLineWidth(0.75)
            self.c.line(x, y + 12, x + ancho, y + 12)
            txt = self.datos.get(celda['name'], '')
            tam = 10
            while txt and tam > 4 and stringWidth(txt, 'Courier-Bold', tam) > ancho:
                tam -= 0.5
            self.c.setFillColor(black)
            self.c.setFont('Courier-Bold', tam)
            self.c.drawCentredString(x + ancho / 2, y, txt)
            self.c.setFillColor(AZUL)
            self.c.setFont(FUENTE, T_LABEL)
            for i, linea in enumerate(celda['lineas']):
                self.c.drawCentredString(x + ancho / 2, y - 15 - i * 11, linea)

    def generar(self):
        for pagina in PAGINAS:
            y = A4[1] - 8 * mm
            for i, bloque in enumerate(pagina):
                if bloque['clase'] == 'cabecera':
                    y = self.cabecera(bloque, y)
                elif bloque['clase'] == 'titulo':
                    y -= 14 if i == 0 else 22
                    self.c.setFillColor(AZUL)
                    self.c.setFont(FUENTE, 14 if i == 0 else 12)
                    self.c.drawCentredString(A4[0] / 2, y, bloque['label'])
                    y -= 28
                elif bloque['clase'] == 'tabla':
                    y = self.tabla(bloque, y)
                elif bloque['clase'] == 'firmas':
                    self.firmas(bloque)
                else:
                    y -= GAPS[bloque['gap']]
                    self.fila(bloque['celdas'], y)
                    y -= ALTO_FILA
            self.c.showPage()
        self.c.save()
        return self.buffer.getvalue()


def generar_pdf_hoja_datos(datos):
    return _Hoja(datos).generar()
