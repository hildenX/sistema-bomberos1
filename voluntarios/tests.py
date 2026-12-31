import json
from django.test import TestCase, Client
from .models import Voluntario, Cargo, Sancion, ItemInventario
from datetime import date, timedelta
from django.utils import timezone
from decimal import Decimal

class VoluntarioModelTest(TestCase):
    
    def setUp(self):
        """Crear voluntario de prueba"""
        self.voluntario = Voluntario.objects.create(
            nombre='Juan',
            apellido_paterno='Pérez',
            apellido_materno='González',
            rut='12345678-9',
            clave_bombero='001',
            fecha_nacimiento=date(1990, 1, 1),
            fecha_ingreso=date(2015, 1, 1),
            estado_bombero='activo'
        )
    
    def test_nombre_completo(self):
        """Test método nombre_completo"""
        self.assertEqual(
            self.voluntario.nombre_completo(),
            'Juan Pérez González'
        )
    
    def test_edad(self):
        """Test cálculo de edad"""
        edad = self.voluntario.edad()
        self.assertIsInstance(edad, int)
        self.assertGreater(edad, 0)
    
    def test_antiguedad(self):
        """Test cálculo de antigüedad"""
        antiguedad = self.voluntario.antiguedad_detallada()
        self.assertIn('años', antiguedad)
        self.assertIn('meses', antiguedad)
        self.assertIn('dias', antiguedad)
    
    def test_puede_reintegrarse_activo(self):
        """Voluntario activo no puede reintegrarse"""
        puede, mensaje = self.voluntario.puede_reintegrarse()
        self.assertFalse(puede)
    
    def test_puede_reintegrarse_renunciado(self):
        """Voluntario renunciado puede reintegrarse"""
        self.voluntario.estado_bombero = 'renunciado'
        self.voluntario.fecha_renuncia = date.today() - timedelta(days=30)
        self.voluntario.save()
        
        puede, mensaje = self.voluntario.puede_reintegrarse()
        self.assertTrue(puede)
    
    def test_str_method(self):
        """Test método __str__"""
        self.assertEqual(
            str(self.voluntario),
            '001 - Juan Pérez'
        )


class CargoModelTest(TestCase):
    
    def setUp(self):
        self.voluntario = Voluntario.objects.create(
            nombre='Test',
            apellido_paterno='Cargo',
            rut='11111111-1',
            clave_bombero='002',
            fecha_nacimiento=date(1990, 1, 1),
            fecha_ingreso=date(2015, 1, 1)
        )
        
        self.cargo = Cargo.objects.create(
            voluntario=self.voluntario,
            tipo_cargo='compania',
            nombre_cargo='Capitán',
            anio=2024
        )
    
    def test_cargo_creation(self):
        """Test creación de cargo"""
        self.assertEqual(self.cargo.nombre_cargo, 'Capitán')
        self.assertEqual(self.cargo.tipo_cargo, 'compania')
    
    def test_cargo_str(self):
        """Test método __str__"""
        self.assertIn('002', str(self.cargo))
        self.assertIn('Capitán', str(self.cargo))


class SancionModelTest(TestCase):
    
    def setUp(self):
        self.voluntario = Voluntario.objects.create(
            nombre='Test',
            apellido_paterno='Sancion',
            rut='22222222-2',
            clave_bombero='003',
            fecha_nacimiento=date(1990, 1, 1),
            fecha_ingreso=date(2015, 1, 1)
        )
        
        self.sancion = Sancion.objects.create(
            voluntario=self.voluntario,
            tipo_sancion='suspension',
            fecha_desde=date.today(),
            dias_sancion=15,
            oficio_numero='OF-123',
            fecha_oficio=date.today(),
            motivo='Prueba'
        )
    
    def test_sancion_creation(self):
        """Test creación de sanción"""
        self.assertEqual(self.sancion.tipo_sancion, 'suspension')
        self.assertEqual(self.sancion.dias_sancion, 15)


class ItemInventarioModelTest(TestCase):

    def setUp(self):
        self.item = ItemInventario.objects.create(
            nombre='Pitón 52mm',
            categoria='Mangueras/Pitones',
            cantidad=Decimal('8'),
            unidad='unidades',
            tamano='52mm',
            responsable='Miguel Vásquez',
            ubicacion='Pañol',
            registrado_por='testuser'
        )

    def test_creation_defaults(self):
        """Un item recién creado tiene fecha_registro y fecha_actualizacion automáticas"""
        self.assertIsNotNone(self.item.fecha_registro)
        self.assertIsNotNone(self.item.fecha_actualizacion)

    def test_optional_fields_can_be_blank(self):
        """marca, estado, numero_serie, observaciones son opcionales"""
        item = ItemInventario.objects.create(
            nombre='Extintor',
            cantidad=Decimal('3'),
            responsable='Miguel Vásquez',
            ubicacion='Pañol',
            registrado_por='testuser'
        )
        self.assertEqual(item.marca, '')
        self.assertIsNone(item.estado or None)

    def test_cantidad_admite_decimales(self):
        """cantidad admite decimales (ej: litros a granel)"""
        item = ItemInventario.objects.create(
            nombre='Concentrado de espuma AFFF/AR',
            cantidad=Decimal('18.5'),
            unidad='litros',
            responsable='Miguel Vásquez',
            ubicacion='Pañol',
            registrado_por='testuser'
        )
        self.assertEqual(item.cantidad, Decimal('18.5'))

    def test_str_method(self):
        self.assertIn('Pitón 52mm', str(self.item))
        self.assertIn('8', str(self.item))


from django.contrib.auth.models import Group, User
from rest_framework.test import APIClient
from rest_framework import status


class ItemInventarioAPITest(TestCase):

    def setUp(self):
        self.client = APIClient()

        director_group, _ = Group.objects.get_or_create(name='Director')
        self.director = User.objects.create_user(username='director1', password='pass12345')
        self.director.groups.add(director_group)

        ayudante_group, _ = Group.objects.get_or_create(name='Ayudante')
        self.ayudante = User.objects.create_user(username='ayudante1', password='pass12345')
        self.ayudante.groups.add(ayudante_group)

        self.item = ItemInventario.objects.create(
            nombre='Extintor',
            cantidad=Decimal('3'),
            responsable='Miguel Vásquez',
            ubicacion='Pañol',
            registrado_por='seed'
        )

    def test_ayudante_puede_ver_lista(self):
        self.client.force_authenticate(user=self.ayudante)
        response = self.client.get('/api/inventario/')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_ayudante_no_puede_crear(self):
        self.client.force_authenticate(user=self.ayudante)
        response = self.client.post('/api/inventario/', {
            'nombre': 'Casco', 'cantidad': '1'
        })
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_director_puede_crear(self):
        self.client.force_authenticate(user=self.director)
        response = self.client.post('/api/inventario/', {
            'nombre': 'Casco estructural', 'cantidad': '6'
        })
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_director_puede_editar_y_borrar(self):
        self.client.force_authenticate(user=self.director)
        response = self.client.patch(f'/api/inventario/{self.item.id}/', {'cantidad': '5'})
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        response = self.client.delete(f'/api/inventario/{self.item.id}/')
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

    def test_anonimo_no_puede_ver(self):
        response = self.client.get('/api/inventario/')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


from voluntarios.models import GrupoSolicitudPago, CuentaBancaria, SolicitudPagoPortal


class GrupoSolicitudPagoModelTest(TestCase):

    def setUp(self):
        self.voluntario = Voluntario.objects.create(
            nombre='Ana', apellido_paterno='Soto', apellido_materno='Diaz',
            rut='11222333-4', clave_bombero='099',
            fecha_nacimiento=date(1992, 5, 5),
            fecha_ingreso=date(2018, 1, 1),
            estado_bombero='activo'
        )
        self.portal_user = User.objects.create_user(username='asoto.01', password='pass12345')
        self.cuenta = CuentaBancaria.objects.create(
            nombre='Cuenta Principal', banco='BancoEstado',
            tipo_cuenta='corriente', numero_cuenta='1234567', rut_titular='76.123.456-7',
            activa=True
        )

    def test_creacion_grupo(self):
        grupo = GrupoSolicitudPago.objects.create(
            voluntario=self.voluntario,
            portal_user=self.portal_user,
            fecha_pago=date.today(),
            cuenta_bancaria_destino=self.cuenta,
            monto_total=Decimal('21000'),
        )
        self.assertEqual(grupo.estado, 'pendiente')
        self.assertIsNotNone(grupo.created_at)

    def test_items_relacionados(self):
        grupo = GrupoSolicitudPago.objects.create(
            voluntario=self.voluntario,
            portal_user=self.portal_user,
            fecha_pago=date.today(),
            cuenta_bancaria_destino=self.cuenta,
            monto_total=Decimal('14000'),
        )
        SolicitudPagoPortal.objects.create(
            voluntario=self.voluntario,
            portal_user=self.portal_user,
            tipo_pago='cuota',
            nombre_pago='Cuota 01/2026',
            monto_solicitado=Decimal('7000'),
            cuota_mes=1,
            cuota_anio=2026,
            grupo=grupo,
        )
        SolicitudPagoPortal.objects.create(
            voluntario=self.voluntario,
            portal_user=self.portal_user,
            tipo_pago='cuota',
            nombre_pago='Cuota 02/2026',
            monto_solicitado=Decimal('7000'),
            cuota_mes=2,
            cuota_anio=2026,
            grupo=grupo,
        )
        self.assertEqual(grupo.items.count(), 2)

    def test_solicitud_sin_grupo_sigue_funcionando(self):
        solicitud = SolicitudPagoPortal.objects.create(
            voluntario=self.voluntario,
            portal_user=self.portal_user,
            tipo_pago='cuota',
            nombre_pago='Cuota 03/2026',
            monto_solicitado=Decimal('7000'),
            cuota_mes=3,
            cuota_anio=2026,
        )
        self.assertIsNone(solicitud.grupo)


class PortalGrupoSolicitudAPITest(TestCase):

    def setUp(self):
        from voluntarios.models import CicloCuotas
        self.client = Client()
        # Se crea el usuario 'cvera.26' antes que el Voluntario para que la
        # señal post_save (voluntarios/signals.py) que autogenera un
        # PortalVoluntarioProfile no pueda elegir por azar este mismo
        # username para su propio usuario autogenerado.
        self.portal_user = User.objects.create_user(username='cvera.26', password='Bomberos123!')
        self.voluntario = Voluntario.objects.create(
            nombre='Cristian', apellido_paterno='Vera', apellido_materno='Arriagada',
            rut='19621524-7', clave_bombero='077',
            fecha_nacimiento=date(1995, 3, 3),
            fecha_ingreso=date(2019, 1, 1),
            estado_bombero='activo'
        )
        # La señal post_save de Voluntario ya crea un PortalVoluntarioProfile
        # automáticamente; como el campo es OneToOne, actualizamos ese
        # perfil en vez de crear uno nuevo.
        profile = self.voluntario.portal_profile
        profile.user = self.portal_user
        profile.activo = True
        profile.debe_cambiar_clave = False
        profile.save()
        self.cuenta = CuentaBancaria.objects.create(
            nombre='Cuenta Principal', banco='BancoEstado',
            tipo_cuenta='corriente', numero_cuenta='1234567', rut_titular='76.123.456-7',
            activa=True
        )
        CicloCuotas.objects.create(
            anio=2026, fecha_inicio=date(2026, 1, 1), fecha_fin=date(2026, 12, 31),
            activo=True, cerrado=False
        )
        self.client.force_login(self.portal_user)

    def test_crear_grupo_con_dos_cuotas(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        archivo = SimpleUploadedFile('voucher.png', b'contenido-fake', content_type='image/png')
        response = self.client.post('/api/portal/solicitudes/grupo/', {
            'items': json.dumps([
                {'tipo_pago': 'cuota', 'cuota_mes': 1, 'cuota_anio': 2026, 'monto': '5000'},
                {'tipo_pago': 'cuota', 'cuota_mes': 2, 'cuota_anio': 2026, 'monto': '5000'},
            ]),
            'fecha_pago': '2026-07-27',
            'cuenta_bancaria_destino_id': str(self.cuenta.id),
            'numero_comprobante': 'ABC123',
            'descripcion': 'Transferencia unica',
            'comprobante': archivo,
        })
        self.assertEqual(response.status_code, 201, response.content)
        data = response.json()
        self.assertEqual(data['grupo']['monto_total'], 10000.0)
        self.assertEqual(len(data['grupo']['items']), 2)

    def test_crear_grupo_sin_items_falla(self):
        response = self.client.post('/api/portal/solicitudes/grupo/', {
            'items': json.dumps([]),
            'fecha_pago': '2026-07-27',
            'cuenta_bancaria_destino_id': str(self.cuenta.id),
        })
        self.assertEqual(response.status_code, 400)

    def test_crear_grupo_con_monto_invalido_falla_con_400(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        casos = [
            ('abc', 'monto no numerico'),
            ('0', 'monto cero'),
            ('-5', 'monto negativo'),
        ]
        for monto_invalido, descripcion_caso in casos:
            with self.subTest(caso=descripcion_caso):
                archivo = SimpleUploadedFile('voucher.png', b'contenido-fake', content_type='image/png')
                response = self.client.post('/api/portal/solicitudes/grupo/', {
                    'items': json.dumps([
                        {'tipo_pago': 'cuota', 'cuota_mes': 1, 'cuota_anio': 2026, 'monto': monto_invalido},
                    ]),
                    'fecha_pago': '2026-07-27',
                    'cuenta_bancaria_destino_id': str(self.cuenta.id),
                    'comprobante': archivo,
                })
                self.assertEqual(response.status_code, 400, response.content)
                data = response.json()
                self.assertFalse(data['success'])
                self.assertIn('monto', data['error'].lower())

    def test_crear_grupo_con_monto_ausente_falla_con_400(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        archivo = SimpleUploadedFile('voucher.png', b'contenido-fake', content_type='image/png')
        response = self.client.post('/api/portal/solicitudes/grupo/', {
            'items': json.dumps([
                {'tipo_pago': 'cuota', 'cuota_mes': 1, 'cuota_anio': 2026},
            ]),
            'fecha_pago': '2026-07-27',
            'cuenta_bancaria_destino_id': str(self.cuenta.id),
            'comprobante': archivo,
        })
        self.assertEqual(response.status_code, 400, response.content)
        data = response.json()
        self.assertFalse(data['success'])


class TesoreriaGrupoAccionAPITest(TestCase):

    def setUp(self):
        from voluntarios.models import CicloCuotas
        self.client = Client()
        # Se crea el usuario 'cvera.27' antes que el Voluntario para que la
        # señal post_save (voluntarios/signals.py) que autogenera un
        # PortalVoluntarioProfile no pueda elegir por azar este mismo
        # username para su propio usuario autogenerado.
        self.portal_user = User.objects.create_user(username='cvera.27', password='Bomberos123!')
        self.voluntario = Voluntario.objects.create(
            nombre='Cristian', apellido_paterno='Vera', apellido_materno='Arriagada',
            rut='19621524-8', clave_bombero='078',
            fecha_nacimiento=date(1995, 3, 3),
            fecha_ingreso=date(2019, 1, 1),
            estado_bombero='activo'
        )
        # La señal post_save de Voluntario ya crea un PortalVoluntarioProfile
        # automáticamente; como el campo es OneToOne, actualizamos ese
        # perfil en vez de crear uno nuevo.
        profile = self.voluntario.portal_profile
        profile.user = self.portal_user
        profile.activo = True
        profile.debe_cambiar_clave = False
        profile.save()
        self.cuenta = CuentaBancaria.objects.create(
            nombre='Cuenta Principal', banco='BancoEstado',
            tipo_cuenta='corriente', numero_cuenta='7654321', rut_titular='76.123.456-7',
            activa=True
        )
        CicloCuotas.objects.create(
            anio=2026, fecha_inicio=date(2026, 1, 1), fecha_fin=date(2026, 12, 31),
            activo=True, cerrado=False
        )
        self.grupo = GrupoSolicitudPago.objects.create(
            voluntario=self.voluntario, portal_user=self.portal_user,
            fecha_pago=date(2026, 7, 27), cuenta_bancaria_destino=self.cuenta,
            monto_total=Decimal('14000'),
        )
        SolicitudPagoPortal.objects.create(
            voluntario=self.voluntario, portal_user=self.portal_user,
            tipo_pago='cuota', nombre_pago='Cuota 01/2026',
            monto_solicitado=Decimal('7000'), cuota_mes=1, cuota_anio=2026,
            fecha_pago=date(2026, 7, 27), grupo=self.grupo,
        )
        SolicitudPagoPortal.objects.create(
            voluntario=self.voluntario, portal_user=self.portal_user,
            tipo_pago='cuota', nombre_pago='Cuota 02/2026',
            monto_solicitado=Decimal('7000'), cuota_mes=2, cuota_anio=2026,
            fecha_pago=date(2026, 7, 27), grupo=self.grupo,
        )

        director_group, _ = Group.objects.get_or_create(name='Director')
        self.tesorero = User.objects.create_user(username='director_test', password='pass12345')
        self.tesorero.groups.add(director_group)
        self.client.force_login(self.tesorero)

    def test_aprobar_grupo_registra_cada_cuota(self):
        response = self.client.post(
            f'/api/portal/tesoreria/solicitudes/grupo/{self.grupo.id}/accion/',
            data=json.dumps({'accion': 'aprobar'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.grupo.refresh_from_db()
        self.assertEqual(self.grupo.estado, 'aprobada')
        from voluntarios.models import PagoCuota
        self.assertEqual(PagoCuota.objects.filter(voluntario=self.voluntario).count(), 2)
        for item in self.grupo.items.all():
            self.assertEqual(item.estado, 'aprobada')
            self.assertIsNotNone(item.pago_cuota_id)

    def test_rechazar_grupo_exige_motivo(self):
        response = self.client.post(
            f'/api/portal/tesoreria/solicitudes/grupo/{self.grupo.id}/accion/',
            data=json.dumps({'accion': 'rechazar'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400)

    def test_rechazar_grupo_con_motivo(self):
        response = self.client.post(
            f'/api/portal/tesoreria/solicitudes/grupo/{self.grupo.id}/accion/',
            data=json.dumps({'accion': 'rechazar', 'feedback': 'Voucher ilegible'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.grupo.refresh_from_db()
        self.assertEqual(self.grupo.estado, 'rechazada')
        self.assertEqual(self.grupo.feedback_tesorero, 'Voucher ilegible')
        for item in self.grupo.items.all():
            self.assertEqual(item.estado, 'rechazada')


from django.core import mail


class NotificacionesPortalEmailTest(TestCase):

    def setUp(self):
        from voluntarios.models import CicloCuotas, PortalVoluntarioProfile, GrupoSolicitudPago
        # Se crea el usuario 'cvera.28' antes que el Voluntario para que la
        # señal post_save (voluntarios/signals.py) que autogenera un
        # PortalVoluntarioProfile no pueda elegir por azar este mismo
        # username para su propio usuario autogenerado.
        self.portal_user = User.objects.create_user(username='cvera.28', password='Bomberos123!')
        self.voluntario = Voluntario.objects.create(
            nombre='Cristian', apellido_paterno='Vera', apellido_materno='Arriagada',
            rut='19621524-9', clave_bombero='079', email='cvera@example.com',
            fecha_nacimiento=date(1995, 3, 3),
            fecha_ingreso=date(2019, 1, 1),
            estado_bombero='activo'
        )
        # La señal post_save de Voluntario ya crea un PortalVoluntarioProfile
        # automáticamente; como el campo es OneToOne, actualizamos ese
        # perfil en vez de crear uno nuevo.
        profile = self.voluntario.portal_profile
        profile.user = self.portal_user
        profile.activo = True
        profile.debe_cambiar_clave = False
        profile.save()
        self.cuenta = CuentaBancaria.objects.create(
            nombre='Cuenta Principal', banco='BancoEstado',
            tipo_cuenta='corriente', numero_cuenta='9998887', rut_titular='76.123.456-7',
            activa=True
        )
        CicloCuotas.objects.create(
            anio=2026, fecha_inicio=date(2026, 1, 1), fecha_fin=date(2026, 12, 31),
            activo=True, cerrado=False
        )
        self.grupo = GrupoSolicitudPago.objects.create(
            voluntario=self.voluntario, portal_user=self.portal_user,
            fecha_pago=date(2026, 7, 27), cuenta_bancaria_destino=self.cuenta,
            monto_total=Decimal('7000'),
        )
        SolicitudPagoPortal.objects.create(
            voluntario=self.voluntario, portal_user=self.portal_user,
            tipo_pago='cuota', nombre_pago='Cuota 01/2026',
            monto_solicitado=Decimal('7000'), cuota_mes=1, cuota_anio=2026,
            fecha_pago=date(2026, 7, 27), grupo=self.grupo,
        )

        director_group, _ = Group.objects.get_or_create(name='Director')
        self.tesorero = User.objects.create_user(username='director_test2', password='pass12345')
        self.tesorero.groups.add(director_group)
        self.client = Client()
        self.client.force_login(self.tesorero)

    def test_aprobar_grupo_envia_email(self):
        mail.outbox = []
        response = self.client.post(
            f'/api/portal/tesoreria/solicitudes/grupo/{self.grupo.id}/accion/',
            data=json.dumps({'accion': 'aprobar'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('cvera@example.com', mail.outbox[0].to)

    def test_rechazar_grupo_envia_email_con_motivo(self):
        mail.outbox = []
        response = self.client.post(
            f'/api/portal/tesoreria/solicitudes/grupo/{self.grupo.id}/accion/',
            data=json.dumps({'accion': 'rechazar', 'feedback': 'Voucher ilegible'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('cvera@example.com', mail.outbox[0].to)
        self.assertIn('Voucher ilegible', mail.outbox[0].body)


class PortalDashboardGruposYTesoreriaListadoTest(TestCase):

    def setUp(self):
        from voluntarios.models import CicloCuotas
        self.client = Client()
        # Se crea el usuario 'cvera.29' antes que el Voluntario para que la
        # señal post_save (voluntarios/signals.py) que autogenera un
        # PortalVoluntarioProfile no pueda elegir por azar este mismo
        # username para su propio usuario autogenerado.
        self.portal_user = User.objects.create_user(username='cvera.29', password='Bomberos123!')
        self.voluntario = Voluntario.objects.create(
            nombre='Cristian', apellido_paterno='Vera', apellido_materno='Arriagada',
            rut='19621524-9', clave_bombero='079',
            fecha_nacimiento=date(1995, 3, 3),
            fecha_ingreso=date(2019, 1, 1),
            estado_bombero='activo'
        )
        # La señal post_save de Voluntario ya crea un PortalVoluntarioProfile
        # automáticamente; como el campo es OneToOne, actualizamos ese
        # perfil en vez de crear uno nuevo.
        profile = self.voluntario.portal_profile
        profile.user = self.portal_user
        profile.activo = True
        profile.debe_cambiar_clave = False
        profile.save()
        self.cuenta = CuentaBancaria.objects.create(
            nombre='Cuenta Principal', banco='BancoEstado',
            tipo_cuenta='corriente', numero_cuenta='1112223', rut_titular='76.123.456-7',
            activa=True
        )
        CicloCuotas.objects.create(
            anio=2026, fecha_inicio=date(2026, 1, 1), fecha_fin=date(2026, 12, 31),
            activo=True, cerrado=False
        )
        self.grupo = GrupoSolicitudPago.objects.create(
            voluntario=self.voluntario, portal_user=self.portal_user,
            fecha_pago=date(2026, 7, 27), cuenta_bancaria_destino=self.cuenta,
            monto_total=Decimal('7000'),
        )
        SolicitudPagoPortal.objects.create(
            voluntario=self.voluntario, portal_user=self.portal_user,
            tipo_pago='cuota', nombre_pago='Cuota 01/2026',
            monto_solicitado=Decimal('7000'), cuota_mes=1, cuota_anio=2026,
            fecha_pago=date(2026, 7, 27), grupo=self.grupo,
        )

    def test_dashboard_incluye_grupos_solicitud(self):
        self.client.force_login(self.portal_user)
        response = self.client.get('/api/portal/dashboard/')
        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()
        self.assertIn('grupos_solicitud', data['dashboard'])
        self.assertEqual(len(data['dashboard']['grupos_solicitud']), 1)
        self.assertEqual(data['dashboard']['grupos_solicitud'][0]['id'], self.grupo.id)

    def test_tesoreria_listado_grupos_devuelve_grupos(self):
        director_group, _ = Group.objects.get_or_create(name='Director')
        tesorero = User.objects.create_user(username='director_test3', password='pass12345')
        tesorero.groups.add(director_group)
        self.client.force_login(tesorero)
        response = self.client.get('/api/portal/tesoreria/solicitudes/grupo/')
        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()
        self.assertIn('grupos', data)
        self.assertEqual(len(data['grupos']), 1)
        self.assertEqual(data['grupos'][0]['id'], self.grupo.id)

    def test_tesoreria_listado_grupos_requiere_tesoreria(self):
        self.client.force_login(self.portal_user)
        response = self.client.get('/api/portal/tesoreria/solicitudes/grupo/')
        self.assertNotEqual(response.status_code, 200)



# ---------------------------------------------------------------------------
# Correcciones de la revision final de la rama portal-pagos-combinados
# (C1 cantidad de tarjetas, C2 atomicidad, C3 validaciones compartidas,
#  I3 grupo de tipo mixto, I4 validacion del comprobante, I5 mensajes).
# ---------------------------------------------------------------------------

def _archivo_comprobante(nombre='voucher.png', contenido=b'contenido-fake', content_type='image/png'):
    from django.core.files.uploadedfile import SimpleUploadedFile
    return SimpleUploadedFile(nombre, contenido, content_type=content_type)


class PortalGrupoBaseTest(TestCase):
    """setUp comun: voluntario con acceso al portal, cuenta, ciclo, beneficio y rifa."""

    rut = '18111222-3'
    clave_bombero = '181'
    username = 'cvera.40'

    def setUp(self):
        from voluntarios.models import (
            AsignacionBeneficio, AsignacionRifa, Beneficio, CicloCuotas, Rifa,
        )
        self.client = Client()
        # El usuario se crea antes que el Voluntario para que la senal
        # post_save que autogenera el perfil del portal no elija este username.
        self.portal_user = User.objects.create_user(username=self.username, password='Bomberos123!')
        self.voluntario = Voluntario.objects.create(
            nombre='Cristian', apellido_paterno='Vera', apellido_materno='Arriagada',
            rut=self.rut, clave_bombero=self.clave_bombero,
            fecha_nacimiento=date(1995, 3, 3),
            fecha_ingreso=date(2019, 1, 1),
            estado_bombero='activo'
        )
        profile = self.voluntario.portal_profile
        profile.user = self.portal_user
        profile.activo = True
        profile.debe_cambiar_clave = False
        profile.save()

        self.cuenta = CuentaBancaria.objects.create(
            nombre='Cuenta Principal', banco='BancoEstado',
            tipo_cuenta='corriente', numero_cuenta='5556667', rut_titular='76.123.456-7',
            activa=True
        )
        CicloCuotas.objects.create(
            anio=2026, fecha_inicio=date(2026, 1, 1), fecha_fin=date(2026, 12, 31),
            activo=True, cerrado=False
        )
        # Precio de cuota por defecto del sistema: $5000 (ConfiguracionCuotas).
        self.precio_cuota = Decimal('5000')

        self.beneficio = Beneficio.objects.create(
            nombre='Curanto 2026', fecha_evento=date(2026, 9, 1),
            precio_por_tarjeta=Decimal('2000'), precio_tarjeta_extra=Decimal('2500'),
            estado='activo'
        )
        self.asignacion_beneficio = AsignacionBeneficio.objects.create(
            beneficio=self.beneficio, voluntario=self.voluntario,
            tarjetas_asignadas=5,
            monto_total=Decimal('10000'), monto_pendiente=Decimal('10000'),
        )

        self.rifa = Rifa.objects.create(
            ciclo='2026', nombre='Rifa 2026',
            fecha_inicio=date(2026, 1, 1), fecha_cierre=date(2026, 12, 1),
            precio_numero=Decimal('1000'), numeros_por_talonario=20,
            estado='activa'
        )
        self.asignacion_rifa = AsignacionRifa.objects.create(
            rifa=self.rifa, voluntario=self.voluntario,
            talonarios_asignados=1, estado='retirada',
            monto_total=Decimal('20000'), monto_pagado=Decimal('0'),
        )

        self.client.force_login(self.portal_user)

    def _login_tesorero(self, username='director_fix'):
        director_group, _ = Group.objects.get_or_create(name='Director')
        tesorero = User.objects.create_user(username=username, password='pass12345')
        tesorero.groups.add(director_group)
        self.client.force_login(tesorero)
        return tesorero

    def _post_grupo(self, items, **extra):
        payload = {
            'items': json.dumps(items),
            'fecha_pago': '2026-07-27',
            'cuenta_bancaria_destino_id': str(self.cuenta.id),
            'numero_comprobante': 'ABC123',
            'comprobante': extra.pop('comprobante', _archivo_comprobante()),
        }
        payload.update(extra)
        return self.client.post('/api/portal/solicitudes/grupo/', payload)


class PortalGrupoValidacionesTest(PortalGrupoBaseTest):
    """C3 / I4 / I5: el endpoint de grupo aplica las mismas validaciones de dinero."""

    rut = '18111222-3'
    clave_bombero = '181'
    username = 'cvera.40'

    def test_cuota_con_monto_menor_al_real_es_rechazada(self):
        response = self._post_grupo([
            {'tipo_pago': 'cuota', 'cuota_mes': 1, 'cuota_anio': 2026, 'monto': '1'},
        ])
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn('monto exacto', response.json()['error'])
        self.assertEqual(GrupoSolicitudPago.objects.count(), 0)

    def test_solicitud_duplicada_abierta_es_rechazada(self):
        SolicitudPagoPortal.objects.create(
            voluntario=self.voluntario, portal_user=self.portal_user,
            tipo_pago='cuota', nombre_pago='Cuota 01/2026',
            monto_solicitado=self.precio_cuota, cuota_mes=1, cuota_anio=2026,
            estado='pendiente',
        )
        response = self._post_grupo([
            {'tipo_pago': 'cuota', 'cuota_mes': 1, 'cuota_anio': 2026, 'monto': str(self.precio_cuota)},
        ])
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn('Ya existe una solicitud abierta', response.json()['error'])

    def test_beneficio_con_monto_que_no_calza_con_la_cantidad_es_rechazado(self):
        response = self._post_grupo([
            {
                'tipo_pago': 'beneficio',
                'asignacion_beneficio_id': self.asignacion_beneficio.id,
                'tipo_pago_beneficio': 'normal',
                'cantidad': 1,
                'monto': '10000',
            },
        ])
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn('monto debe ser exacto', response.json()['error'])
        self.assertEqual(GrupoSolicitudPago.objects.count(), 0)

    def test_beneficio_con_cantidad_mayor_a_las_disponibles_es_rechazado(self):
        response = self._post_grupo([
            {
                'tipo_pago': 'beneficio',
                'asignacion_beneficio_id': self.asignacion_beneficio.id,
                'tipo_pago_beneficio': 'normal',
                'cantidad': 9,
                'monto': '18000',
            },
        ])
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn('mas tarjetas de las disponibles', response.json()['error'])

    def test_beneficio_con_tipo_de_pago_invalido_es_rechazado(self):
        response = self._post_grupo([
            {
                'tipo_pago': 'beneficio',
                'asignacion_beneficio_id': self.asignacion_beneficio.id,
                'tipo_pago_beneficio': 'gratis',
                'cantidad': 1,
                'monto': '2000',
            },
        ])
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn('Tipo de pago de beneficio invalido', response.json()['error'])

    def test_rifa_con_monto_parcial_es_rechazada(self):
        response = self._post_grupo([
            {'tipo_pago': 'rifa', 'asignacion_rifa_id': self.asignacion_rifa.id, 'monto': '5000'},
        ])
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn('monto pendiente exacto', response.json()['error'])

    def test_rifa_no_retirada_es_rechazada(self):
        self.asignacion_rifa.estado = 'no_retirada'
        self.asignacion_rifa.save()
        response = self._post_grupo([
            {'tipo_pago': 'rifa', 'asignacion_rifa_id': self.asignacion_rifa.id, 'monto': '20000'},
        ])
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn('retirar los talonarios', response.json()['error'])

    def test_items_repetidos_en_el_mismo_carrito_son_rechazados(self):
        response = self._post_grupo([
            {'tipo_pago': 'cuota', 'cuota_mes': 1, 'cuota_anio': 2026, 'monto': str(self.precio_cuota)},
            {'tipo_pago': 'cuota', 'cuota_mes': 1, 'cuota_anio': 2026, 'monto': str(self.precio_cuota)},
        ])
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn('repetido', response.json()['error'])
        self.assertEqual(GrupoSolicitudPago.objects.count(), 0)

    def test_comprobante_con_extension_no_permitida_es_rechazado(self):
        response = self._post_grupo(
            [{'tipo_pago': 'cuota', 'cuota_mes': 1, 'cuota_anio': 2026, 'monto': str(self.precio_cuota)}],
            comprobante=_archivo_comprobante('voucher.html', b'contenido-fake', 'text/html'),
        )
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn('comprobante debe ser un archivo', response.json()['error'])
        self.assertEqual(GrupoSolicitudPago.objects.count(), 0)

    def test_comprobante_demasiado_grande_es_rechazado(self):
        grande = b'x' * (10 * 1024 * 1024 + 1)
        response = self._post_grupo(
            [{'tipo_pago': 'cuota', 'cuota_mes': 1, 'cuota_anio': 2026, 'monto': str(self.precio_cuota)}],
            comprobante=_archivo_comprobante('voucher.png', grande),
        )
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn('no puede superar', response.json()['error'])
        self.assertEqual(GrupoSolicitudPago.objects.count(), 0)

    def test_fecha_de_pago_malformada_devuelve_mensaje_amigable(self):
        response = self._post_grupo(
            [{'tipo_pago': 'cuota', 'cuota_mes': 1, 'cuota_anio': 2026, 'monto': str(self.precio_cuota)}],
            fecha_pago='27-07-2026',
        )
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(response.json()['error'], 'Fecha de pago invalida')


class TesoreriaGrupoMixtoTest(PortalGrupoBaseTest):
    """I3 / C1: un grupo con cuota + beneficio + rifa reparte el dinero correctamente."""

    rut = '18111222-4'
    clave_bombero = '182'
    username = 'cvera.41'

    def test_aprobar_grupo_mixto_registra_un_pago_de_cada_tipo(self):
        from voluntarios.models import PagoBeneficio, PagoCuota, PagoRifa

        response = self._post_grupo([
            {'tipo_pago': 'cuota', 'cuota_mes': 1, 'cuota_anio': 2026, 'monto': str(self.precio_cuota)},
            {
                'tipo_pago': 'beneficio',
                'asignacion_beneficio_id': self.asignacion_beneficio.id,
                'tipo_pago_beneficio': 'normal',
                'cantidad': 3,
                'monto': '6000',
            },
            {'tipo_pago': 'rifa', 'asignacion_rifa_id': self.asignacion_rifa.id, 'monto': '20000'},
        ])
        self.assertEqual(response.status_code, 201, response.content)
        grupo_id = response.json()['grupo']['id']
        self.assertEqual(response.json()['grupo']['monto_total'], 31000.0)

        self._login_tesorero('director_mixto')
        accion = self.client.post(
            '/api/portal/tesoreria/solicitudes/grupo/%s/accion/' % grupo_id,
            data=json.dumps({'accion': 'aprobar'}),
            content_type='application/json',
        )
        self.assertEqual(accion.status_code, 200, accion.content)

        grupo = GrupoSolicitudPago.objects.get(id=grupo_id)
        self.assertEqual(grupo.estado, 'aprobada')

        pagos_cuota = PagoCuota.objects.filter(voluntario=self.voluntario)
        self.assertEqual(pagos_cuota.count(), 1)
        self.assertEqual(pagos_cuota.first().monto_pagado, self.precio_cuota)

        pagos_beneficio = PagoBeneficio.objects.filter(asignacion=self.asignacion_beneficio)
        self.assertEqual(pagos_beneficio.count(), 1)
        self.assertEqual(pagos_beneficio.first().cantidad_tarjetas, 3)
        self.assertEqual(pagos_beneficio.first().monto, Decimal('6000'))

        pagos_rifa = PagoRifa.objects.filter(asignacion=self.asignacion_rifa)
        self.assertEqual(pagos_rifa.count(), 1)
        self.assertEqual(pagos_rifa.first().monto, Decimal('20000'))

        # C1: las tarjetas vendidas suben segun la cantidad real, no siempre 1.
        self.asignacion_beneficio.refresh_from_db()
        self.assertEqual(self.asignacion_beneficio.tarjetas_vendidas, 3)
        self.assertEqual(self.asignacion_beneficio.tarjetas_disponibles, 2)
        self.assertEqual(self.asignacion_beneficio.monto_pagado, Decimal('6000'))
        self.assertEqual(self.asignacion_beneficio.monto_pendiente, Decimal('4000'))

        self.asignacion_rifa.refresh_from_db()
        self.assertEqual(self.asignacion_rifa.estado, 'pagada')
        self.assertEqual(self.asignacion_rifa.monto_pagado, Decimal('20000'))

        # I2: el voucher se guarda en base64 una sola vez para todo el grupo.
        con_base64 = [
            bool(pagos_cuota.first().comprobante_base64),
            bool(pagos_beneficio.first().comprobante_base64),
            bool(pagos_rifa.first().comprobante_base64),
        ]
        self.assertEqual(sum(1 for tiene in con_base64 if tiene), 1)
        # ...pero todos los items siguen apuntando al archivo del grupo.
        for item in grupo.items.all():
            self.assertTrue(item.comprobante)

    def test_beneficio_con_cantidad_mayor_a_uno_se_aprueba_completo(self):
        from voluntarios.models import PagoBeneficio

        response = self._post_grupo([
            {
                'tipo_pago': 'beneficio',
                'asignacion_beneficio_id': self.asignacion_beneficio.id,
                'tipo_pago_beneficio': 'normal',
                'cantidad': 5,
                'monto': '10000',
            },
        ])
        self.assertEqual(response.status_code, 201, response.content)
        grupo_id = response.json()['grupo']['id']

        self._login_tesorero('director_beneficio')
        accion = self.client.post(
            '/api/portal/tesoreria/solicitudes/grupo/%s/accion/' % grupo_id,
            data=json.dumps({'accion': 'aprobar'}),
            content_type='application/json',
        )
        self.assertEqual(accion.status_code, 200, accion.content)

        pago = PagoBeneficio.objects.get(asignacion=self.asignacion_beneficio)
        self.assertEqual(pago.cantidad_tarjetas, 5)
        self.assertEqual(pago.monto, Decimal('10000'))

        self.asignacion_beneficio.refresh_from_db()
        self.assertEqual(self.asignacion_beneficio.tarjetas_vendidas, 5)
        self.assertEqual(self.asignacion_beneficio.tarjetas_disponibles, 0)
        self.assertEqual(self.asignacion_beneficio.monto_pendiente, Decimal('0'))
        self.assertEqual(self.asignacion_beneficio.estado_pago, 'completo')


class TesoreriaGrupoAprobacionAtomicaTest(PortalGrupoBaseTest):
    """C2 / I1: la aprobacion es atomica y 'Observar' no aplica a grupos."""

    rut = '18111222-5'
    clave_bombero = '183'
    username = 'cvera.42'

    def _crear_grupo_con_dos_cuotas(self):
        grupo = GrupoSolicitudPago.objects.create(
            voluntario=self.voluntario, portal_user=self.portal_user,
            fecha_pago=date(2026, 7, 27), cuenta_bancaria_destino=self.cuenta,
            monto_total=self.precio_cuota * 2,
        )
        for mes in (1, 2):
            SolicitudPagoPortal.objects.create(
                voluntario=self.voluntario, portal_user=self.portal_user,
                tipo_pago='cuota', nombre_pago='Cuota %02d/2026' % mes,
                monto_solicitado=self.precio_cuota, cuota_mes=mes, cuota_anio=2026,
                fecha_pago=date(2026, 7, 27), grupo=grupo,
            )
        return grupo

    def test_si_un_item_falla_se_revierte_el_grupo_completo(self):
        from voluntarios.models import PagoCuota

        grupo = self._crear_grupo_con_dos_cuotas()
        # La cuota 02/2026 ya fue pagada por fuera: registrar_pago_cuota
        # levantara ValueError al procesar ese item del grupo.
        tesorero = self._login_tesorero('director_atomico')
        PagoCuota.objects.create(
            voluntario=self.voluntario, mes=2, anio=2026,
            fecha_pago=date(2026, 7, 1), monto_pagado=self.precio_cuota,
            created_by=tesorero,
        )

        response = self.client.post(
            '/api/portal/tesoreria/solicitudes/grupo/%s/accion/' % grupo.id,
            data=json.dumps({'accion': 'aprobar'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn('Ya existe un pago', response.json()['error'])

        # La cuota 01/2026 NO debe haber quedado registrada.
        self.assertEqual(PagoCuota.objects.filter(voluntario=self.voluntario, mes=1).count(), 0)
        self.assertEqual(PagoCuota.objects.filter(voluntario=self.voluntario).count(), 1)

        grupo.refresh_from_db()
        self.assertEqual(grupo.estado, 'pendiente')
        for item in grupo.items.all():
            self.assertEqual(item.estado, 'pendiente')
            self.assertIsNone(item.pago_cuota_id)

    def test_observar_no_esta_disponible_para_grupos(self):
        grupo = self._crear_grupo_con_dos_cuotas()
        self._login_tesorero('director_observar')

        response = self.client.post(
            '/api/portal/tesoreria/solicitudes/grupo/%s/accion/' % grupo.id,
            data=json.dumps({'accion': 'observar', 'feedback': 'Voucher borroso'}),
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn('Observar no esta disponible', response.json()['error'])

        grupo.refresh_from_db()
        self.assertEqual(grupo.estado, 'pendiente')



class PortalSolicitudSimpleTest(PortalGrupoBaseTest):
    """El flujo de solicitud simple sigue funcionando tras compartir el validador."""

    rut = '18111222-6'
    clave_bombero = '184'
    username = 'cvera.43'

    def _post_simple(self, **extra):
        payload = {
            'tipo_pago': 'cuota',
            'nombre_pago': 'Cuota 01/2026',
            'monto_solicitado': str(self.precio_cuota),
            'cuota_mes': 1,
            'cuota_anio': 2026,
            'fecha_pago': '2026-07-27',
            'cuenta_bancaria_destino_id': str(self.cuenta.id),
            'comprobante': _archivo_comprobante(),
        }
        payload.update(extra)
        return self.client.post('/api/portal/solicitudes/', payload)

    def test_crear_solicitud_simple_de_cuota(self):
        response = self._post_simple()
        self.assertEqual(response.status_code, 201, response.content)
        solicitud = SolicitudPagoPortal.objects.get(id=response.json()['solicitud']['id'])
        self.assertEqual(solicitud.tipo_pago, 'cuota')
        self.assertEqual(solicitud.monto_solicitado, self.precio_cuota)
        self.assertIsNone(solicitud.grupo)

    def test_solicitud_simple_con_monto_incorrecto_es_rechazada(self):
        response = self._post_simple(monto_solicitado='1')
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn('monto exacto', response.json()['error'])

    def test_solicitud_simple_con_comprobante_invalido_es_rechazada(self):
        response = self._post_simple(comprobante=_archivo_comprobante('voucher.exe', b'x', 'application/octet-stream'))
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn('comprobante debe ser un archivo', response.json()['error'])


class ComprobanteAnualTodosLosTiposTest(PortalGrupoBaseTest):
    """El comprobante anual debe incluir todo tipo de pago del año y llegar en un solo correo."""

    def test_anual_incluye_cuota_aniversario_beneficio_y_rifa(self):
        from django.core import mail
        from voluntarios.comprobantes import enviar_comprobante_anual, pagos_del_anio
        from voluntarios.models import CuotaAniversario
        from voluntarios.portal_utils import registrar_pago_rifa
        from voluntarios.utils_tesoreria import (registrar_pago_aniversario, registrar_pago_beneficio,
                                                 registrar_pago_cuota)

        tesorero = User.objects.create_user(username='tesorero_anual', password='x12345678')
        datos = {'fecha_pago': date(2026, 5, 10), 'metodo_pago': 'efectivo'}
        registrar_pago_cuota(self.voluntario.id, 1, 2026, self.precio_cuota, datos, tesorero)
        cuota_aniv = CuotaAniversario.objects.create(anio=2026, monto=Decimal('10000'))
        registrar_pago_aniversario(cuota_aniv.id, self.voluntario.id, datos, tesorero)
        registrar_pago_beneficio(self.asignacion_beneficio.id, 'normal', 2, Decimal('4000'), datos, tesorero)
        registrar_pago_rifa(self.asignacion_rifa.id, Decimal('20000'), datos, tesorero)

        conceptos = pagos_del_anio(self.voluntario, 2026)
        self.assertEqual({c['tipo'] for c in conceptos},
                         {'Cuotas sociales', 'Cuota de aniversario', 'Beneficios', 'Rifas'})
        self.assertEqual(sum(c['monto'] for c in conceptos), Decimal('39000'))

        self.voluntario.email = 'voluntario@example.com'
        self.voluntario.save()
        mail.outbox.clear()
        self.assertTrue(enviar_comprobante_anual(self.voluntario, 2026))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(len(mail.outbox[0].attachments), 1)
        self.assertIn('Comprobante anual', mail.outbox[0].subject)


class PortalGuardiasAPITest(TestCase):

    def setUp(self):
        self.ana, self.beto, self.caro = [
            Voluntario.objects.create(
                nombre=n, apellido_paterno='Guardia', rut=r, clave_bombero=c,
                fecha_nacimiento=date(1990, 1, 1), fecha_ingreso=date(2015, 1, 1), estado_bombero='activo',
            ) for n, r, c in [('Ana', '11111111-1', '101'), ('Beto', '22222222-2', '102'), ('Caro', '33333333-3', '103')]
        ]
        self.client.force_login(self.ana.portal_profile.user)

    def _registrar(self, **cambios):
        datos = {
            'tipo': 'nocturna', 'fecha': '2026-01-10', 'hora': '22:00', 'a_cargo': self.beto.id,
            'conductores': [self.beto.id], 'voluntarios': [self.ana.id, self.beto.id], 'observaciones': 'ok', **cambios,
        }
        return self.client.post('/api/portal/guardias/', json.dumps(datos), content_type='application/json')

    def _guardias_de(self, voluntario):
        self.client.force_login(voluntario.portal_profile.user)
        return self.client.get('/api/portal/guardias/').json()['guardias']

    def test_aparece_a_los_participantes_y_no_a_otros(self):
        guardia = self._registrar()
        self.assertEqual(guardia.status_code, 201)
        self.assertEqual([v['id'] for v in guardia.json()['guardia']['voluntarios']], [self.ana.id])
        self.assertEqual(guardia.json()['guardia']['hora'], '22:00')
        self.assertEqual([g['mi_rol'] for g in self._guardias_de(self.ana)], ['Voluntario'])
        self.assertEqual([g['mi_rol'] for g in self._guardias_de(self.beto)], ['A cargo'])
        self.assertEqual(self._guardias_de(self.caro), [])

    def test_rechaza_datos_invalidos(self):
        self.assertEqual(self._registrar(tipo='otra').status_code, 400)
        self.assertEqual(self._registrar(a_cargo=None).status_code, 400)
        self.assertEqual(self._registrar(fecha='2099-01-01').status_code, 400)
        self.assertEqual(self._registrar(voluntarios=[99999]).status_code, 400)
        self.assertEqual(self._registrar(voluntarios='x').status_code, 400)
        self.assertEqual(self._registrar().status_code, 201)
        self.assertEqual(self._registrar().status_code, 409)

    def test_solo_borra_quien_la_registro(self):
        url = f"/api/portal/guardias/{self._registrar().json()['guardia']['id']}/"
        self.client.force_login(self.beto.portal_profile.user)
        self.assertEqual(self.client.delete(url).status_code, 404)
        self.client.force_login(self.ana.portal_profile.user)
        self.assertEqual(self.client.delete(url).status_code, 200)

    def test_requiere_sesion(self):
        self.client.logout()
        self.assertEqual(self.client.get('/api/portal/guardias/').status_code, 401)
        self.assertEqual(self.client.get('/api/portal/guardias/voluntarios/').status_code, 401)


class PortalHojaDatosTest(TestCase):
    URL = '/api/portal/hojas-datos/'

    def setUp(self):
        self.ana, self.beto = [
            Voluntario.objects.create(
                nombre=n, apellido_paterno='Hoja', rut=r, clave_bombero=c,
                fecha_nacimiento=date(1990, 1, 1), fecha_ingreso=date(2015, 1, 1), estado_bombero='activo',
            ).portal_profile.user for n, r, c in [('Ana', '11111111-1', '101'), ('Beto', '22222222-2', '102')]
        ]
        self.client.force_login(self.ana)

    def _guardar(self, datos):
        return self.client.post(self.URL, json.dumps({'datos': datos}), content_type='application/json')

    def test_pagina_tiene_todos_los_campos(self):
        from voluntarios.hoja_datos import CAMPOS
        html = self.client.get('/portal/hoja-datos/').content.decode()
        for name in CAMPOS:
            self.assertEqual(html.count(f' name="{name}"'), 1, name)
        self.client.logout()
        self.assertEqual(self.client.get('/portal/hoja-datos/').status_code, 302)

    def test_guardar_editar_y_pdf(self):
        r = self._guardar({'codigo': '10-0-1', 'fecha': '2026-12-08', 'direccion': 'los ñandúes', 'uso_casa': True, 'inventado': 'x'})
        self.assertEqual(r.status_code, 201)
        url = f"{self.URL}{r.json()['hoja']['id']}/"
        self.assertEqual(self.client.get(url).json()['datos'],
                         {'codigo': '10-0-1', 'fecha': '2026-12-08', 'direccion': 'LOS ÑANDÚES', 'uso_casa': True})
        self.assertEqual(self.client.put(url, json.dumps({'datos': {'codigo': '10-4'}}), content_type='application/json').status_code, 200)
        self.assertEqual([h['codigo'] for h in self.client.get(self.URL).json()['hojas']], ['10-4'])
        pdf = self.client.get(f'{url}pdf/')
        self.assertTrue(pdf.content.startswith(b'%PDF'))
        self.assertIn('Hoja_de_datos_10-4_', pdf['Content-Disposition'])

    def test_rechaza_invalidos(self):
        for datos in ({}, None, {'fecha': 'ayer'}, {'codigo': 'x' * 301}):
            self.assertEqual(self._guardar(datos).status_code, 400)

    def test_nadie_ve_hojas_ajenas(self):
        url = f"{self.URL}{self._guardar({'codigo': '10-1'}).json()['hoja']['id']}/"
        self.client.force_login(self.beto)
        self.assertEqual(self.client.get(self.URL).json()['hojas'], [])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(f'{url}pdf/').status_code, 404)
        self.assertEqual(self.client.delete(url).status_code, 404)


class RolGuardiasTest(TestCase):
    CASILLA = '/api/rol-guardias/casilla/'

    def setUp(self):
        datos = [
            ('Ana Carla', 'Prueba', 'Uno', '604'), ('Carmen Ana', 'Prueba', 'Dos', '2'),
            ('Bruno Ivan', 'Ejemplo', 'Uno', '3'), ('Oscar Bruno', 'Ejemplo', 'Ejemplo', '4'),
            ('Dario Elias', 'Ficción', 'Tres', '5'),
        ]
        self.vol = [Voluntario.objects.create(
            nombre=n, apellido_paterno=p, apellido_materno=m, clave_bombero=c, rut=f'1111111{i}-1',
            fecha_nacimiento=date(1990, 1, 1), fecha_ingreso=date(2015, 1, 1), estado_bombero='activo',
        ) for i, (n, p, m, c) in enumerate(datos)]
        self._entrar('Teniente Cuarto')

    def _entrar(self, rol):
        user = User.objects.create_user(f'guardias_{rol}', password='x')
        user.groups.add(Group.objects.get_or_create(name=rol)[0])
        self.client.force_login(user)

    def _guardar(self, texto, **cambios):
        datos = {'fecha': '2027-01-04', 'turno': 'nocturna', 'rol': 'voluntario', 'posicion': 0, 'texto': texto, **cambios}
        return self.client.put(self.CASILLA, json.dumps(datos), content_type='application/json')

    def _mes(self, mes=1):
        return self.client.get(f'/api/rol-guardias/?anio=2027&mes={mes}').json()['casillas']

    def test_reconoce_por_clave_y_por_nombre(self):
        casos = [
            ('604', 0), ('Ana C Prueba', 0), ('carmen prueba', 1), ('Bruno Ejemplo', 2), ('Oscar Ejemplo', 3),
            ('VH Elias Ficcion', 4), ('Nadie Conocido', None), ('Prueba', None), ('C Prueba', None),
            ('Tte 4 Bruno Ejemplo', 2), ('Teniente 2° Oscar Ejemplo', 3), ('Capitán Dario Ficción Tres', 4), ('Tte 4', None),
        ]
        for texto, indice in casos:
            casilla = self._guardar(texto).json()['casilla']
            self.assertEqual(casilla['voluntario_id'], None if indice is None else self.vol[indice].id, texto)
        self.assertEqual(self._guardar('dario ficcion').json()['casilla']['texto'], 'Dario Ficción')

    def test_teniente_cuarto_solo_ve_guardias(self):
        datos = self.client.get('/api/rol-guardias/?anio=2027&mes=1').json()
        self.assertEqual((datos['puede_editar'], datos['solo_guardias']), (True, True))
        for url in ['/api/voluntarios/', '/api/voluntarios/lista-activos-simple/', '/api/sanciones/',
                    '/api/uniformes/', '/api/felicitaciones/', '/api/movimientos-financieros/', '/api/eventos-asistencia/',
                    '/api/voluntarios/deudores-cuotas-listado/', '/api/auth/users/']:
            self.assertEqual(self.client.get(url).status_code, 403, url)

    def _cuota(self, voluntario_id, cantidad):
        return self.client.put('/api/rol-guardias/cuotas/', json.dumps({'voluntario_id': voluntario_id, 'cantidad': cantidad}),
                               content_type='application/json')

    def test_cuotas_se_ajustan_y_viajan_con_el_mes(self):
        self.assertEqual(self._cuota(self.vol[1].id, 3).status_code, 200)
        self._cuota(self.vol[2].id, 1)
        self._cuota(self.vol[2].id, 2)
        self._cuota(self.vol[3].id, 1)
        self._cuota(self.vol[3].id, None)
        datos = self.client.get('/api/rol-guardias/cuotas/').json()
        por_id = {v['id']: v for v in datos['voluntarios']}
        self.assertEqual([por_id[v.id]['cuota'] for v in self.vol[1:4]], [3, 2, None])
        self.assertEqual(por_id[self.vol[1].id]['etiqueta'], 'Carmen Prueba')
        self.assertIsInstance(por_id[self.vol[1].id]['anios'], int)
        mes = self.client.get('/api/rol-guardias/?anio=2027&mes=1').json()
        self.assertEqual(mes['cuotas'], {str(self.vol[1].id): 3, str(self.vol[2].id): 2})

    def test_cuotas_invalidas_y_permisos(self):
        for voluntario_id, cantidad in [(self.vol[1].id, -1), (self.vol[1].id, 32), (self.vol[1].id, '2'),
                                        (self.vol[1].id, 1.5), (str(self.vol[1].id), 1)]:
            self.assertEqual(self._cuota(voluntario_id, cantidad).status_code, 400, (voluntario_id, cantidad))
        self.assertEqual(self._cuota(999999, 1).status_code, 404)
        self.vol[4].estado_bombero = 'renunciado'
        self.vol[4].save()
        self.assertEqual(self._cuota(self.vol[4].id, 1).status_code, 404)
        self._entrar('Capitán')
        self.assertEqual(self.client.get('/api/rol-guardias/cuotas/').status_code, 403)  # solo quien edita ve cuotas
        self.assertEqual(self.client.get('/api/rol-guardias/?anio=2026&mes=1').json()['cuotas'], {})
        self.assertEqual(self._cuota(self.vol[1].id, 1).status_code, 403)
        self._entrar('Tesorero')
        self.assertEqual(self.client.get('/api/rol-guardias/cuotas/').status_code, 403)

    def _marcar(self, asistencia, **extra):
        datos = {'fecha': '2026-01-03', 'turno': 'diurna', 'rol': 'voluntario', 'posicion': 0, 'asistencia': asistencia, **extra}
        return self.client.put('/api/rol-guardias/asistencia/', json.dumps(datos), content_type='application/json')

    def test_asistencia_reemplazo_y_recuperacion(self):
        self.assertEqual(self._marcar('asistio').status_code, 404)  # casilla vacía
        self._guardar('Carmen Prueba', fecha='2026-01-03', turno='diurna')
        self.assertEqual(self._marcar('asistio').json()['casilla']['asistencia'], 'asistio')
        casilla = self._marcar('reemplazo', reemplazo='Bruno Ejemplo').json()['casilla']
        self.assertEqual((casilla['asistencia'], casilla['reemplazo_id'], casilla['reemplazo_texto']),
                         ('reemplazo', self.vol[2].id, 'Bruno Ejemplo'))
        casilla = self._marcar('recupera', recupera_fecha='2026-01-10').json()['casilla']
        self.assertEqual((casilla['recupera_fecha'], casilla['reemplazo_id']), ('2026-01-10', None))
        for asistencia, extra in [('otra', {}), ('reemplazo', {}), ('reemplazo', {'reemplazo': 'Carmen Prueba'}),
                                  ('recupera', {}), ('recupera', {'recupera_fecha': '2026-01-03'}), ('recupera', {'recupera_fecha': 'x'})]:
            self.assertEqual(self._marcar(asistencia, **extra).status_code, 400, (asistencia, extra))
        futura = date.today() + timedelta(days=7)
        self._guardar('Carmen Prueba', fecha=futura.isoformat(), turno='nocturna')
        self.assertEqual(self._marcar('asistio', fecha=futura.isoformat(), turno='nocturna').status_code, 400)
        self.assertEqual(self._marcar('reemplazo', fecha=futura.isoformat(), turno='nocturna', reemplazo='604').status_code, 200)
        # Si cambia la persona de la casilla, lo marcado se borra; si se reescribe igual, se mantiene
        self._guardar('carmen prueba', fecha='2026-01-03', turno='diurna')
        self.assertEqual(self.client.get('/api/rol-guardias/?anio=2026&mes=1').json()['casillas'][0]['asistencia'], 'recupera')
        self._guardar('Bruno Ejemplo', fecha='2026-01-03', turno='diurna')
        casilla = self.client.get('/api/rol-guardias/?anio=2026&mes=1').json()['casillas'][0]
        self.assertEqual((casilla['asistencia'], casilla['recupera_fecha']), ('', None))
        self._entrar('Capitán')
        self.assertEqual(self._marcar('asistio').status_code, 403)

    def test_portal_muestra_sus_guardias(self):
        # Viernes 8 noche y sábado 9 día cuentan; jueves 7 noche es semanal
        for fecha, turno, rol in [('2027-01-07', 'nocturna', 'voluntario'), ('2027-01-08', 'nocturna', 'voluntario'),
                                  ('2027-01-09', 'diurna', 'conductor')]:
            self._guardar('Carmen Prueba', fecha=fecha, turno=turno, rol=rol)
        self._guardar('Bruno Ejemplo', fecha='2027-01-09', turno='diurna', rol='a_cargo')
        self._cuota(self.vol[1].id, 2)
        self.client.put('/api/rol-guardias/asistencia/', json.dumps({
            'fecha': '2027-01-09', 'turno': 'diurna', 'rol': 'a_cargo', 'posicion': 0, 'asistencia': 'reemplazo', 'reemplazo': 'Carmen Prueba',
        }), content_type='application/json')
        self.client.force_login(self.vol[1].portal_profile.user)
        datos = self.client.get('/api/portal/rol-guardias/?anio=2027&mes=1').json()
        self.assertEqual((datos['cuota'], datos['fin_de_semana'], len(datos['guardias'])), (2, 2, 3))
        self.assertEqual([g['fin_de_semana'] for g in datos['guardias']], [False, True, True])
        self.assertEqual([(r['titular'], r['rol']) for r in datos['reemplazos']], [('Bruno Ejemplo', 'a_cargo')])
        self.assertEqual(self.client.get('/api/portal/rol-guardias/?anio=2027&mes=2').json()['guardias'], [])
        self.assertEqual(self.client.get('/api/portal/rol-guardias/?anio=2027&mes=13').status_code, 400)
        self._entrar('Teniente Cuarto 2')
        self.assertEqual(self.client.get('/api/portal/rol-guardias/').status_code, 403)

    def test_horario_de_cada_turno(self):
        from datetime import datetime as dt
        from voluntarios.rol_guardias_views import ventana_turno
        casos = [  # sábado diurna, viernes y sábado nocturna (fin de semana), domingo y jueves nocturna (semanal)
            (date(2027, 1, 9), 'diurna', dt(2027, 1, 9, 14), dt(2027, 1, 9, 21)),
            (date(2027, 1, 8), 'nocturna', dt(2027, 1, 8, 21), dt(2027, 1, 9, 14)),
            (date(2027, 1, 9), 'nocturna', dt(2027, 1, 9, 21), dt(2027, 1, 10, 14)),
            (date(2027, 1, 10), 'nocturna', dt(2027, 1, 10, 22), dt(2027, 1, 11, 8)),
            (date(2027, 1, 7), 'nocturna', dt(2027, 1, 7, 22), dt(2027, 1, 8, 8)),
        ]
        for fecha, turno, desde, hasta in casos:
            inicio, fin = ventana_turno(fecha, turno)
            self.assertEqual((timezone.localtime(inicio).replace(tzinfo=None), timezone.localtime(fin).replace(tzinfo=None)), (desde, hasta), (fecha, turno))

    def test_voluntario_marca_desde_el_cuartel(self):
        from unittest import mock
        from voluntarios.rol_guardias_views import distancia_metros
        cuartel = (-41.4700, -72.9400)
        self.assertEqual(distancia_metros(*cuartel, *cuartel), 0)
        self.assertTrue(100 < distancia_metros(*cuartel, -41.4712, -72.9400) < 150)
        # El teniente fija el cuartel
        poner = lambda **d: self.client.put('/api/rol-guardias/cuartel/', json.dumps(d), content_type='application/json')
        self.assertEqual(poner(latitud=cuartel[0], longitud=cuartel[1], precision=500).status_code, 400)
        self.assertEqual(poner(latitud=cuartel[0], longitud=cuartel[1], precision=20, radio_metros=5).status_code, 400)
        self.assertEqual(poner(latitud=95, longitud=cuartel[1], precision=20).status_code, 400)
        self.assertTrue(poner(latitud=cuartel[0], longitud=cuartel[1], precision=20, radio_metros=100).json()['configurado'])
        self._guardar('Carmen Prueba', fecha='2027-01-09', turno='diurna')
        self._guardar('Bruno Ejemplo', fecha='2027-01-09', turno='diurna', posicion=1)
        self.client.force_login(self.vol[1].portal_profile.user)

        def marcar(ahora, lat=cuartel[0], precision=15, posicion=0):
            datos = {'fecha': '2027-01-09', 'turno': 'diurna', 'rol': 'voluntario', 'posicion': posicion,
                     'latitud': lat, 'longitud': cuartel[1], 'precision': precision}
            with mock.patch('voluntarios.rol_guardias_views._ahora', return_value=timezone.make_aware(ahora)):
                return self.client.post('/api/portal/rol-guardias/marcar/', json.dumps(datos), content_type='application/json')
        from datetime import datetime as dt
        self.assertIn('todavía no empieza', marcar(dt(2027, 1, 9, 13, 0)).json()['error'])
        self.assertIn('ya terminó', marcar(dt(2027, 1, 9, 21, 5)).json()['error'])
        self.assertIn('m del cuartel', marcar(dt(2027, 1, 9, 15), lat=-41.4712).json()['error'])
        self.assertIn('poco precisa', marcar(dt(2027, 1, 9, 15), precision=400).json()['error'])
        self.assertEqual(marcar(dt(2027, 1, 9, 15), posicion=1).status_code, 404)  # la casilla es de otro
        casilla = marcar(dt(2027, 1, 9, 13, 40), lat=-41.4705).json()['casilla']
        self.assertEqual((casilla['asistencia'], casilla['autoregistro_distancia'] > 0), ('', True))
        self.assertIn('ya está marcada', marcar(dt(2027, 1, 9, 15)).json()['error'])
        with mock.patch('voluntarios.rol_guardias_views._ahora', return_value=timezone.make_aware(dt(2027, 1, 9, 16))):
            guardia = self.client.get('/api/portal/rol-guardias/?anio=2027&mes=1').json()['guardias'][0]
        self.assertEqual((guardia['puede_marcar'], guardia['horario']), (False, '14:00 a 21:00'))
        # El teniente confirma: queda "asistió" y se conserva lo que marcó el voluntario
        self.client.force_login(User.objects.get(username='guardias_Teniente Cuarto'))
        with mock.patch('django.utils.timezone.localdate', return_value=date(2027, 1, 10)):
            casilla = self._marcar('asistio', fecha='2027-01-09').json()['casilla']
        self.assertEqual((casilla['asistencia'], casilla['autoregistro_en'] is not None), ('asistio', True))
        self._guardar('Bruno Ejemplo', fecha='2027-01-09', turno='diurna')
        casilla = self.client.get('/api/rol-guardias/?anio=2027&mes=1').json()['casillas'][0]
        self.assertEqual((casilla['asistencia'], casilla['autoregistro_en']), ('', None))
        self.assertEqual(self.client.post('/api/portal/rol-guardias/marcar/', '{}', content_type='application/json').status_code, 403)

    def test_portal_ve_el_calendario_sin_asistencias(self):
        self._guardar('Carmen Prueba', fecha='2026-01-03', turno='diurna')
        self._guardar('Bruno Ejemplo', fecha='2026-01-03', turno='diurna', posicion=1)
        self._marcar('falto')
        self.client.force_login(self.vol[2].portal_profile.user)
        datos = self.client.get('/api/portal/rol-guardias/calendario/?anio=2026&mes=1').json()
        self.assertEqual((datos['yo'], [c['texto'] for c in datos['casillas']]), (self.vol[2].id, ['Carmen Prueba', 'Bruno Ejemplo']))
        self.assertNotIn('asistencia', datos['casillas'][0])
        self.assertEqual(self.client.get('/api/portal/rol-guardias/calendario/?anio=2026').status_code, 400)
        self.assertEqual(self.client.get('/portal/calendario-guardias/').status_code, 200)

    def test_mis_guardias_suma_las_del_rol_sin_repetir(self):
        from unittest import mock
        from voluntarios.models import ReporteGuardia
        from datetime import datetime
        anio = date.today().year
        sabado = date(anio, 1, 1) + timedelta(days=(5 - date(anio, 1, 1).weekday()) % 7)
        for turno in ('diurna', 'nocturna'):
            self._guardar('Carmen Prueba', fecha=sabado.isoformat(), turno=turno)
            with mock.patch('django.utils.timezone.localdate', return_value=sabado + timedelta(days=2)):
                self._marcar('asistio', fecha=sabado.isoformat(), turno=turno)
        self._guardar('Bruno Ejemplo', fecha=(sabado + timedelta(days=1)).isoformat(), turno='diurna')
        with mock.patch('django.utils.timezone.localdate', return_value=sabado + timedelta(days=2)):
            self._marcar('reemplazo', fecha=(sabado + timedelta(days=1)).isoformat(), turno='diurna', reemplazo='Carmen Prueba')
        # La nocturna del sábado también se registró con el formulario, el domingo de madrugada
        madrugada = timezone.make_aware(datetime.combine(sabado + timedelta(days=1), datetime.min.time().replace(hour=2)))
        reporte = ReporteGuardia.objects.create(tipo='nocturna', fecha_hora=madrugada, a_cargo=self.vol[1])
        ReporteGuardia.objects.create(tipo='preventiva', fecha_hora=madrugada, a_cargo=self.vol[1])
        self.client.force_login(self.vol[1].portal_profile.user)
        datos = self.client.get('/api/portal/guardias/').json()
        self.assertEqual((datos['total_anio'], datos['del_rol']), (4, 3))  # 2 formularios + 3 del rol - 1 repetida
        reporte.delete()

    def test_reconoce_claves_de_cargo(self):
        self.assertEqual(self._guardar('603').json()['casilla']['cargo'], 'Teniente Tercero')
        self.assertEqual(self._guardar('46').json()['casilla']['cargo'], '')

    def test_guarda_reemplaza_y_borra(self):
        self._guardar('604')
        self._guardar('Bruno Ejemplo')
        self.assertEqual([c['texto'] for c in self._mes()], ['Bruno Ejemplo'])
        self.assertEqual(self._mes(2), [])
        self._guardar('  ')
        self.assertEqual(self._mes(), [])

    def test_rechaza_casillas_invalidas(self):
        for cambios in [{'rol': 'otro'}, {'posicion': 5}, {'rol': 'a_cargo', 'posicion': 1}, {'posicion': '0'},
                        {'turno': 'diurna'}, {'fecha': 'x'}, {'texto': 'x' * 121}]:
            self.assertEqual(self._guardar(**{'texto': '604', **cambios}).status_code, 400, cambios)
        self.assertEqual(self.client.get('/api/rol-guardias/?anio=2027&mes=13').status_code, 400)

    def test_permisos(self):
        for rol in ['Ayudante', 'Capitán', 'Director']:
            self._entrar(rol)
            datos = self.client.get('/api/rol-guardias/?anio=2027&mes=1').json()
            self.assertEqual((datos['puede_editar'], datos['solo_guardias']), (False, False))
            self.assertEqual(self._guardar('604').status_code, 403)
            self.assertEqual(self.client.post('/api/rol-guardias/importar/').status_code, 403)
        self._entrar('Tesorero')
        self.assertEqual(self.client.get('/api/rol-guardias/?anio=2027&mes=1').status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get('/api/rol-guardias/?anio=2027&mes=1').status_code, 401)

    def _importar(self, celdas):
        from io import BytesIO
        from openpyxl import Workbook
        libro, salida = Workbook(), BytesIO()
        libro.active.title = 'GUARDIAS'
        for lugar, valor in celdas.items():
            libro.active[lugar] = valor
        libro.save(salida)
        salida.seek(0)
        salida.name = 'guardias.xlsx'
        return self.client.post('/api/rol-guardias/importar/', {'archivo': salida})

    def test_importa_la_planilla_y_reemplaza_el_mes(self):
        from datetime import datetime
        self._guardar('604')
        self._guardar('604', fecha='2027-02-01')
        respuesta = self._importar({
            'B9': datetime(2027, 1, 1), 'B10': 'A CARGO:  604', 'B11': 'CONDUCTOR  Ana C Prueba', 'B12': 'VOLUNTARIO; Carmen Prueba',
            'Q8': 'DIURNA 14:00 a 21:00', 'Q9': datetime(2027, 1, 2), 'Q10': 'A CARGO: Nadie Conocido', 'Q12': 'VOLUNTARIO:',
        })
        self.assertEqual(respuesta.json(), {'success': True, 'anio': 2027, 'mes': 1, 'total': 4})
        self.assertEqual({(c['fecha'], c['turno'], c['rol'], c['texto']) for c in self._mes()}, {
            ('2027-01-01', 'nocturna', 'a_cargo', '604'), ('2027-01-01', 'nocturna', 'conductor', 'Ana C Prueba'),
            ('2027-01-01', 'nocturna', 'voluntario', 'Carmen Prueba'), ('2027-01-02', 'diurna', 'a_cargo', 'Nadie Conocido'),
        })
        self.assertEqual(len(self._mes(2)), 1)

    def test_importar_archivo_malo_no_borra_el_mes(self):
        from datetime import datetime
        from django.core.files.uploadedfile import SimpleUploadedFile
        self._guardar('604')
        malo = self.client.post('/api/rol-guardias/importar/', {'archivo': SimpleUploadedFile('x.xlsx', b'nada')})
        self.assertEqual(malo.status_code, 400)
        self.assertEqual(self._importar({'A1': 'hola'}).status_code, 400)
        self.assertEqual(self._importar({
            'B9': datetime(2027, 1, 1), 'B10': 'A CARGO: 604', 'C9': datetime(2027, 2, 1), 'C10': 'A CARGO: 604',
        }).status_code, 400)
        self.assertEqual(len(self._mes()), 1)
