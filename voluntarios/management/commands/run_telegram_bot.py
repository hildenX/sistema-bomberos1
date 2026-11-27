"""
Bot de Telegram de Tesorería (long-polling, sin librerías externas de Telegram).

Etapa 1: vinculación de cuenta (/start -> usuario -> código -> teléfono verificado).
Etapa 2: registrar pagos (elige deuda real -> manda comprobante -> queda pendiente
         de revisión del tesorero, que recibe aviso en el portal y por Telegram).

Reglas de la etapa 2:
- Solo deja pagar deudas reales del sistema (no inventa montos).
- Comprobante OBLIGATORIO.
- Nunca aprueba: crea la solicitud 'pendiente'.

Correr como servicio:  python manage.py run_telegram_bot
Variables de entorno: TELEGRAM_BOT_TOKEN (obligatoria), GROQ_API_KEY (opcional, tono amigable).
"""
import threading
import time

import requests
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.utils import timezone
from decouple import config

from voluntarios.models import PortalVoluntarioProfile
from voluntarios.telegram_utils import normalizar_telefono, codigo_vigente
from voluntarios.telegram_pagos import (
    listar_deudas_para_bot, crear_solicitud_bot, crear_grupo_bot, tesoreros_con_telegram,
)

API = 'https://api.telegram.org/bot{token}/{metodo}'
FILE_API = 'https://api.telegram.org/file/bot{token}/{path}'
EXT_OK = ('.jpg', '.jpeg', '.png', '.pdf', '.webp')

# Estado de conversación en memoria: chat_id -> {'paso': ..., ...}
ESTADOS = {}


class Command(BaseCommand):
    help = 'Corre el bot de Telegram de Tesorería (long-polling).'

    def handle(self, *args, **options):
        self.token = config('TELEGRAM_BOT_TOKEN', default='')
        self.groq_key = config('GROQ_API_KEY', default='')
        if not self.token:
            self.stderr.write('Falta TELEGRAM_BOT_TOKEN en el .env')
            return
        self.stdout.write('Bot de Tesorería iniciado. Esperando mensajes...')

        offset = None
        while True:
            try:
                updates = self._get_updates(offset)
            except Exception as e:
                self.stderr.write(f'getUpdates error: {e}')
                time.sleep(3)
                continue
            for upd in updates:
                offset = upd['update_id'] + 1
                # Cada update en su propio hilo: una llamada lenta (IA) no bloquea a los demás.
                threading.Thread(target=self._procesar_seguro, args=(upd,), daemon=True).start()

    def _procesar_seguro(self, upd):
        close_old_connections()
        try:
            self._procesar(upd)
        except Exception as e:
            self.stderr.write(f'Error procesando update: {e}')

    # ---------- API de Telegram ----------
    def _get_updates(self, offset):
        r = requests.get(
            API.format(token=self.token, metodo='getUpdates'),
            params={'offset': offset, 'timeout': 30}, timeout=40,
        )
        return r.json().get('result', [])

    def _enviar(self, chat_id, texto, botones=None, pedir_contacto=False, quitar_teclado=False):
        data = {'chat_id': chat_id, 'text': texto, 'parse_mode': 'HTML'}
        if botones:
            data['reply_markup'] = {'inline_keyboard': botones}
        elif pedir_contacto:
            data['reply_markup'] = {
                'keyboard': [[{'text': '📱 Compartir mi número', 'request_contact': True}]],
                'resize_keyboard': True, 'one_time_keyboard': True,
            }
        elif quitar_teclado:
            data['reply_markup'] = {'remove_keyboard': True}
        r = requests.post(API.format(token=self.token, metodo='sendMessage'), json=data, timeout=20)
        if not r.ok or not r.json().get('ok'):
            self.stderr.write(f'sendMessage FALLÓ ({r.status_code}): {r.text[:300]}')

    def _answer_callback(self, callback_id):
        try:
            requests.post(API.format(token=self.token, metodo='answerCallbackQuery'),
                          json={'callback_query_id': callback_id}, timeout=10)
        except Exception:
            pass

    def _descargar_archivo(self, msg):
        """Devuelve (ContentFile, nombre) del comprobante, o (None, motivo)."""
        if 'document' in msg:
            doc = msg['document']
            file_id = doc['file_id']
            nombre = doc.get('file_name') or 'comprobante'
        elif 'photo' in msg:
            file_id = msg['photo'][-1]['file_id']  # la de mayor resolución
            nombre = 'comprobante.jpg'
        else:
            return None, 'sin archivo'

        r = requests.get(API.format(token=self.token, metodo='getFile'),
                         params={'file_id': file_id}, timeout=20).json()
        if not r.get('ok'):
            return None, 'no pude obtener el archivo'
        path = r['result']['file_path']
        ext = ('.' + path.rsplit('.', 1)[-1].lower()) if '.' in path else ''
        if ext not in EXT_OK:
            ext_nombre = ('.' + nombre.rsplit('.', 1)[-1].lower()) if '.' in nombre else ''
            ext = ext_nombre if ext_nombre in EXT_OK else ext
        contenido = requests.get(FILE_API.format(token=self.token, path=path), timeout=30).content
        if '.' not in nombre:
            nombre = nombre + (ext or '.jpg')
        return ContentFile(contenido, name=nombre), None

    # ---------- Enrutado ----------
    def _perfil_vinculado(self, chat_id):
        return (PortalVoluntarioProfile.objects
                .select_related('user', 'voluntario')
                .filter(telegram_chat_id=chat_id, activo=True).first())

    def _procesar(self, upd):
        if 'callback_query' in upd:
            return self._callback(upd['callback_query'])

        msg = upd.get('message')
        if not msg:
            return
        chat_id = msg['chat']['id']
        estado = ESTADOS.get(chat_id)

        if 'contact' in msg:
            return self._paso_telefono(chat_id, msg)

        # Comprobante (foto o documento)
        if 'photo' in msg or 'document' in msg:
            if estado and estado.get('paso') == 'comprobante':
                return self._recibir_comprobante(chat_id, msg, estado)
            if self._perfil_vinculado(chat_id):
                return self._enviar(chat_id, 'Para registrar un pago primero elige qué pagar con /pagar.')
            return self._enviar(chat_id, 'Escribe /start para vincular tu cuenta.')

        texto = (msg.get('text') or '').strip()
        if not texto:
            return
        low = texto.lower()

        if low.startswith('/start'):
            return self._inicio(chat_id)

        # Flujo de vinculación en curso
        if estado and estado.get('paso') in ('usuario', 'codigo', 'telefono'):
            if estado['paso'] == 'usuario':
                estado['usuario'] = texto
                estado['paso'] = 'codigo'
                return self._enviar(chat_id, 'Ahora mándame el <b>código de vinculación</b> que generaste en el portal.')
            if estado['paso'] == 'codigo':
                return self._paso_codigo(chat_id, estado, texto)
            if estado['paso'] == 'telefono':
                return self._enviar(
                    chat_id,
                    '⚠️ No escribas el número. Toca el botón <b>"📱 Compartir mi número"</b> de abajo. '
                    'Si no te aparece, escribe /start de nuevo.',
                    pedir_contacto=True,
                )

        # Usuario ya vinculado
        profile = self._perfil_vinculado(chat_id)
        if not profile:
            return self._enviar(chat_id, 'Escribe /start para vincular tu cuenta.')

        if low.startswith('/pagar') or low in ('pagar', 'pago', 'deudas', 'deuda'):
            return self._mostrar_deudas(chat_id, profile)

        return self._responder_amigable(chat_id, profile, texto)

    # ---------- Vinculación (etapa 1) ----------
    def _inicio(self, chat_id):
        ya = self._perfil_vinculado(chat_id)
        if ya:
            ESTADOS.pop(chat_id, None)
            return self._enviar(
                chat_id,
                f'Hola de nuevo, {ya.voluntario.nombre} 👋 Tu cuenta ya está vinculada.\n\n'
                'Escribe <b>/pagar</b> para registrar un pago, o cuéntame qué necesitas.',
                quitar_teclado=True,
            )
        ESTADOS[chat_id] = {'paso': 'usuario'}
        self._enviar(
            chat_id,
            '👋 ¡Bienvenido al bot de Tesorería de la Sexta!\n\n'
            'Para vincular tu cuenta, mándame tu <b>usuario</b> del portal.',
            quitar_teclado=True,
        )

    def _paso_codigo(self, chat_id, estado, codigo):
        profile = (PortalVoluntarioProfile.objects
                   .filter(user__username__iexact=estado['usuario'], activo=True)
                   .select_related('user', 'voluntario').first())
        if not profile or not codigo_vigente(profile, codigo):
            return self._enviar(
                chat_id,
                '❌ Usuario o código inválido/vencido. Genera uno nuevo en el portal y reintenta con /start.',
            )
        estado['profile_id'] = profile.id
        estado['paso'] = 'telefono'
        self._enviar(
            chat_id,
            '✅ ¡Código correcto! Último paso: toca <b>"📱 Compartir mi número"</b> para confirmar que eres tú.',
            pedir_contacto=True,
        )

    def _paso_telefono(self, chat_id, msg):
        estado = ESTADOS.get(chat_id)
        if not estado or estado.get('paso') != 'telefono':
            return self._enviar(chat_id, 'Escribe /start para empezar.')
        contacto = msg['contact']
        if contacto.get('user_id') != msg['from']['id']:
            return self._enviar(chat_id, '❌ Comparte <b>tu propio</b> número, no el de otro contacto.')
        profile = (PortalVoluntarioProfile.objects
                   .select_related('voluntario').filter(id=estado['profile_id']).first())
        if not profile:
            ESTADOS.pop(chat_id, None)
            return self._enviar(chat_id, 'Hubo un problema. Intenta de nuevo con /start.')

        if normalizar_telefono(contacto.get('phone_number')) != normalizar_telefono(profile.voluntario.telefono):
            tel_ok = bool(normalizar_telefono(profile.voluntario.telefono))
            msg_err = ('❌ Tu ficha no tiene un teléfono válido. Avísale al tesorero.' if not tel_ok
                       else '❌ El número de tu Telegram no coincide con el de tu ficha. Avísale al tesorero.')
            if not tel_ok:
                ESTADOS.pop(chat_id, None)
            return self._enviar(chat_id, msg_err, quitar_teclado=True)

        profile.telegram_chat_id = chat_id
        profile.telegram_codigo = None
        profile.telegram_codigo_expira = None
        profile.telegram_vinculado_at = timezone.now()
        profile.save(update_fields=['telegram_chat_id', 'telegram_codigo',
                                    'telegram_codigo_expira', 'telegram_vinculado_at', 'updated_at'])
        ESTADOS.pop(chat_id, None)
        self._enviar(
            chat_id,
            f'🎉 ¡Listo, {profile.voluntario.nombre}! Tu Telegram quedó vinculado.\n\n'
            'Escribe <b>/pagar</b> para registrar un pago cuando quieras.',
            quitar_teclado=True,
        )

    # ---------- Pagos (etapa 2) ----------
    def _teclado_deudas(self, deudas, sel):
        filas = [[{'text': f'{"☑️" if i in sel else "▫️"} {d["label"]}', 'callback_data': f'tog:{i}'}]
                 for i, d in enumerate(deudas)]
        filas.append([{'text': '💰 Pagar todo', 'callback_data': 'all'}])
        filas.append([{'text': '✅ Pagar seleccionados', 'callback_data': 'go'},
                      {'text': '✖️ Cancelar', 'callback_data': 'cancel'}])
        return filas

    def _edit_markup(self, chat_id, message_id, botones):
        try:
            requests.post(API.format(token=self.token, metodo='editMessageReplyMarkup'),
                          json={'chat_id': chat_id, 'message_id': message_id,
                                'reply_markup': {'inline_keyboard': botones}}, timeout=10)
        except Exception:
            pass

    def _mostrar_deudas(self, chat_id, profile):
        deudas = listar_deudas_para_bot(profile.voluntario)
        if not deudas:
            ESTADOS.pop(chat_id, None)
            return self._enviar(chat_id, '🎉 ¡Estás al día! No tienes deudas pendientes.')
        ESTADOS[chat_id] = {'paso': 'menu', 'deudas': deudas, 'sel': set()}
        self._enviar(
            chat_id,
            '💸 Marca lo que quieres pagar (puedes elegir varias) y toca '
            '<b>Pagar seleccionados</b>, o usa <b>Pagar todo</b>:',
            botones=self._teclado_deudas(deudas, set()),
        )

    def _callback(self, cq):
        self._answer_callback(cq.get('id'))
        data = cq.get('data') or ''
        chat_id = cq['message']['chat']['id']
        message_id = cq['message']['message_id']
        estado = ESTADOS.get(chat_id)
        if estado and estado.get('paso') == 'comprobante':
            return self._enviar(chat_id, '📎 Ya elegiste. Mándame la foto o PDF del comprobante para terminar.')
        deudas = estado.get('deudas') if estado else None
        if not deudas or estado.get('paso') != 'menu':
            return self._enviar(chat_id, 'Esa opción ya no está disponible. Escribe /pagar de nuevo.')

        if data == 'cancel':
            ESTADOS.pop(chat_id, None)
            return self._enviar(chat_id, 'Listo, cancelado. Escribe /pagar cuando quieras.')

        if data.startswith('tog:'):
            try:
                i = int(data.split(':', 1)[1])
                if 0 <= i < len(deudas):
                    estado['sel'].discard(i) if i in estado['sel'] else estado['sel'].add(i)
            except ValueError:
                pass
            return self._edit_markup(chat_id, message_id, self._teclado_deudas(deudas, estado['sel']))

        if data == 'all':
            seleccion = list(deudas)
        elif data == 'go':
            if not estado['sel']:
                return self._enviar(chat_id, 'Primero marca al menos una deuda ✍️')
            seleccion = [deudas[i] for i in sorted(estado['sel'])]
        else:
            return

        self._edit_markup(chat_id, message_id, [])  # quita los botones viejos del menú
        ESTADOS[chat_id] = {'paso': 'comprobante', 'seleccion': seleccion}
        total = sum(d['item_data']['monto'] for d in seleccion)
        detalle = '\n'.join(f'• {d["label"]}' for d in seleccion)
        self._enviar(
            chat_id,
            f'Vas a pagar:\n{detalle}\n\n<b>Total: {self._pesos(total)}</b>\n\n'
            '📎 Ahora mándame la <b>foto o PDF del comprobante</b>.',
        )

    def _recibir_comprobante(self, chat_id, msg, estado):
        profile = self._perfil_vinculado(chat_id)
        if not profile:
            ESTADOS.pop(chat_id, None)
            return self._enviar(chat_id, 'Escribe /start para vincular tu cuenta.')
        archivo, motivo = self._descargar_archivo(msg)
        if not archivo:
            return self._enviar(chat_id, f'No pude leer el comprobante ({motivo}). Reintenta.')
        seleccion = estado.get('seleccion') or []
        try:
            if len(seleccion) == 1:
                obj = crear_solicitud_bot(profile, seleccion[0], archivo)
                nombre, monto = obj.nombre_pago, obj.monto_solicitado
            else:
                grupo = crear_grupo_bot(profile, seleccion, archivo)
                nombre, monto = f'{len(seleccion)} conceptos juntos', grupo.monto_total
        except ValueError as e:
            return self._enviar(chat_id, f'❌ {e}')
        ESTADOS.pop(chat_id, None)
        self._enviar(
            chat_id,
            f'✅ ¡Recibido! Tu pago de <b>{nombre}</b> ({self._pesos(monto)}) '
            'quedó <b>pendiente de revisión</b> del tesorero. Te avisamos cuando lo aprueben.',
            quitar_teclado=True,
        )
        self._notificar_tesoreros(profile.voluntario, nombre, monto)

    def _notificar_tesoreros(self, voluntario, nombre, monto):
        texto = (
            '🔔 <b>Nuevo pago por revisar</b>\n'
            f'Voluntario: {voluntario.nombre_completo()}\n'
            f'Concepto: {nombre}\n'
            f'Monto: {self._pesos(monto)}\n'
            'Revísalo y apruébalo en el portal de Tesorería.'
        )
        for chat in tesoreros_con_telegram():
            self._enviar(chat, texto)

    # ---------- Tono amigable (Groq, opcional) ----------
    def _responder_amigable(self, chat_id, profile, texto):
        deudas = listar_deudas_para_bot(profile.voluntario)
        resumen = '; '.join(d['label'] for d in deudas) if deudas else 'sin deudas pendientes'
        if not self.groq_key:
            return self._enviar(
                chat_id,
                f'Tus deudas: {resumen}.\n\nEscribe <b>/pagar</b> para registrar un pago.' if deudas
                else '🎉 Estás al día. Escribe /pagar cuando tengas algo que pagar.',
            )
        system = (
            'Eres el asistente de Tesorería de la Sexta Compañía de Bomberos, en Chile. '
            'Hablas cercano y breve, en español chileno. REGLAS ESTRICTAS: '
            'NUNCA inventes montos, fechas ni deudas; usa SOLO los datos que te doy. '
            'Para registrar un pago, indícale que escriba /pagar (tú no registras ni apruebas nada). '
            'Las aprobaciones las hace el tesorero. Si no sabes algo, dilo y sugiere hablar con el tesorero.'
        )
        contexto = f"Datos del voluntario {profile.voluntario.nombre}: deudas actuales = {resumen}."
        try:
            r = requests.post(
                'https://api.groq.com/openai/v1/chat/completions',
                headers={'Authorization': f'Bearer {self.groq_key}'},
                json={
                    'model': 'openai/gpt-oss-20b',
                    'reasoning_effort': 'low',  # el modelo "razona"; sin esto gasta los tokens pensando
                    'messages': [
                        {'role': 'system', 'content': system + ' ' + contexto},
                        {'role': 'user', 'content': texto},
                    ],
                    'temperature': 0.4, 'max_tokens': 400,
                },
                timeout=15,
            )
            contenido = (r.json()['choices'][0]['message'].get('content') or '').strip()
            if not contenido:
                raise ValueError('respuesta vacía')
        except Exception as e:
            self.stderr.write(f'Groq error: {e}')
            contenido = (f'Tus deudas: {resumen}. Escribe /pagar para registrar un pago.'
                         if deudas else 'Estás al día 🎉. Escribe /pagar cuando necesites.')
        self._enviar(chat_id, contenido)

    @staticmethod
    def _pesos(valor):
        return f"${int(valor):,}".replace(',', '.')
