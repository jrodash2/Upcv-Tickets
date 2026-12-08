from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import BloqueoSolicitudesCompra, Departamento, Seccion, SolicitudCompra, UsuarioDepartamento


class BloqueosSolicitudesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        usuarios = get_user_model().objects
        cls.administrador = usuarios.create_user('configura-bloqueos')
        cls.administrador.groups.add(Group.objects.get_or_create(name='Administrador')[0])
        cls.solicitante = usuarios.create_user('solicitante-bloqueado')
        cls.solicitante.groups.add(Group.objects.get_or_create(name='scompras')[0])
        cls.staff = usuarios.create_user('staff-bloqueos', is_staff=True, is_superuser=True)
        cls.depto = Departamento.objects.create(id_departamento='BLOQ', nombre='Departamento de prueba')
        cls.seccion = Seccion.objects.create(nombre='Sección de prueba', departamento=cls.depto)
        UsuarioDepartamento.objects.create(
            usuario=cls.solicitante, departamento=cls.depto, seccion=cls.seccion,
        )

    def registrar_bloqueo(self):
        hoy = timezone.localdate()
        return BloqueoSolicitudesCompra.objects.create(
            fecha_inicio=hoy, fecha_fin=hoy + timedelta(days=2), aviso='Cierre <temporal>',
        )

    def test_menu_sustituye_el_formulario_y_bloquea_post_directos(self):
        self.registrar_bloqueo()
        self.client.force_login(self.solicitante)
        solicitudes = reverse('scompras:detalle_seccion_usuario')
        seccion = reverse('scompras:detalle_seccion', args=[self.depto.pk, self.seccion.pk])
        departamento = reverse('scompras:detalle_departamento', args=[self.depto.pk])
        aviso = self.client.get(solicitudes)
        self.assertContains(aviso, 'Cierre &lt;temporal&gt;', status_code=403)
        self.assertTemplateNotUsed(aviso, 'scompras/detalle_seccion_usuario.html')
        self.assertNotContains(self.client.get(seccion), 'Crear Solicitud')
        for url in (solicitudes, seccion, departamento):
            with self.subTest(url=url):
                self.assertContains(self.client.post(url, {
                    'descripcion': 'Intento de creación', 'prioridad': 'Media', 'seccion': self.seccion.pk,
                }), 'Creación de solicitudes suspendida', status_code=403)
        self.assertFalse(SolicitudCompra.objects.exists())

    def test_fechas_inclusivas_y_reapertura_automatica(self):
        bloqueo = self.registrar_bloqueo()
        self.client.force_login(self.solicitante)
        url = reverse('scompras:detalle_seccion_usuario')
        for fecha, status in (
            (bloqueo.fecha_inicio - timedelta(days=1), 200),
            (bloqueo.fecha_inicio, 403),
            (bloqueo.fecha_fin, 403),
            (bloqueo.fecha_fin + timedelta(days=1), 200),
        ):
            with self.subTest(fecha=fecha), patch('scompras_app.bloqueos_solicitudes.timezone.localdate', return_value=fecha):
                self.assertEqual(self.client.get(url).status_code, status)
        with patch('scompras_app.bloqueos_solicitudes.timezone.localdate', return_value=bloqueo.fecha_fin + timedelta(days=1)):
            respuesta = self.client.post(url, {'descripcion': 'Solicitud tras la reapertura', 'prioridad': 'Alta'})
        self.assertRedirects(respuesta, url, fetch_redirect_response=False)
        self.assertTrue(SolicitudCompra.objects.filter(usuario=self.solicitante).exists())

    def test_puede_crear_si_no_pertenece_al_grupo_bloqueado(self):
        self.registrar_bloqueo()
        self.client.force_login(self.administrador)
        url = reverse('scompras:detalle_seccion', args=[self.depto.pk, self.seccion.pk])
        respuesta = self.client.post(url, {'descripcion': 'Solicitud administrativa', 'prioridad': 'Media'})
        self.assertRedirects(respuesta, url, fetch_redirect_response=False)
        self.assertTrue(SolicitudCompra.objects.filter(usuario=self.administrador).exists())

    def test_administrador_programa_y_cancela_bloqueo(self):
        hoy = timezone.localdate()
        url = reverse('scompras:bloqueos_solicitudes')
        datos = {'fecha_inicio': hoy, 'fecha_fin': hoy, 'aviso': 'Cierre por inventario'}
        self.assertEqual(self.client.get(url).status_code, 302)
        for usuario in (self.solicitante, self.staff):
            self.client.force_login(usuario)
            self.assertEqual(self.client.get(url).status_code, 403)
            self.assertEqual(self.client.post(url, datos).status_code, 403)
        self.client.force_login(self.administrador)
        self.assertContains(self.client.get(url), 'Bloqueo de solicitudes de compra')
        self.assertContains(self.client.post(url, datos | {'fecha_fin': hoy - timedelta(days=1)}),
                            'La fecha final debe ser igual o posterior')
        self.assertFalse(BloqueoSolicitudesCompra.objects.exists())
        self.assertRedirects(self.client.post(url, datos), url)
        bloqueo = BloqueoSolicitudesCompra.objects.get()
        self.assertEqual(bloqueo.creado_por, self.administrador)
        cancelar = reverse('scompras:bloqueo_solicitudes_cancelar', args=[bloqueo.pk])
        self.assertEqual(self.client.get(cancelar).status_code, 405)
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.administrador)
        self.assertEqual(cliente.post(cancelar).status_code, 403)
        self.assertRedirects(self.client.post(cancelar), url)
        bloqueo.refresh_from_db()
        self.assertTrue(bloqueo.cancelado)
        self.client.force_login(self.solicitante)
        self.assertEqual(self.client.get(reverse('scompras:detalle_seccion_usuario')).status_code, 200)

    def test_autorizar_al_crear_y_revocar_en_un_bloqueo_existente(self):
        hoy = timezone.localdate()
        panel = reverse('scompras:bloqueos_solicitudes')
        solicitudes = reverse('scompras:detalle_seccion_usuario')
        datos = {
            'fecha_inicio': hoy, 'fecha_fin': hoy, 'aviso': 'Cierre de prueba',
            'usuarios_habilitados': [self.solicitante.pk],
        }
        self.client.force_login(self.administrador)
        self.assertRedirects(self.client.post(panel, datos), panel)
        bloqueo = BloqueoSolicitudesCompra.objects.get()
        editar = reverse('scompras:bloqueo_solicitudes_excepciones', args=[bloqueo.pk])
        self.assertEqual(list(bloqueo.usuarios_habilitados.all()), [self.solicitante])
        respuesta = self.client.get(editar)
        self.assertContains(respuesta, self.solicitante.username)
        self.assertNotContains(respuesta, self.staff.username)

        self.client.force_login(self.solicitante)
        self.assertEqual(self.client.get(solicitudes).status_code, 200)
        respuesta = self.client.post(solicitudes, {'descripcion': 'Solicitud autorizada', 'prioridad': 'Alta'})
        self.assertRedirects(respuesta, solicitudes, fetch_redirect_response=False)
        self.assertTrue(SolicitudCompra.objects.filter(usuario=self.solicitante).exists())
        self.assertEqual(self.client.post(editar, {}).status_code, 403)

        self.client.force_login(self.administrador)
        self.assertEqual(self.client.post(editar, {'usuarios_habilitados': [self.staff.pk]}).status_code, 200)
        self.assertEqual(list(bloqueo.usuarios_habilitados.all()), [self.solicitante])
        self.assertRedirects(self.client.post(editar, {}), panel)
        self.client.force_login(self.solicitante)
        self.assertEqual(self.client.get(solicitudes).status_code, 403)

    def test_una_excepcion_no_anula_otro_bloqueo_vigente(self):
        primero = self.registrar_bloqueo()
        segundo = self.registrar_bloqueo()
        primero.usuarios_habilitados.add(self.solicitante)
        self.client.force_login(self.solicitante)
        solicitudes = reverse('scompras:detalle_seccion_usuario')
        self.assertEqual(self.client.get(solicitudes).status_code, 403)
        segundo.usuarios_habilitados.add(self.solicitante)
        self.assertEqual(self.client.get(solicitudes).status_code, 200)

    def test_selector_muestra_nombre_completo_y_ubicaciones(self):
        self.solicitante.first_name = 'María José'
        self.solicitante.last_name = 'López'
        self.solicitante.save(update_fields=['first_name', 'last_name'])
        UsuarioDepartamento.objects.create(usuario=self.solicitante, departamento=self.depto)
        sin_ubicacion = get_user_model().objects.create_user('sin-ubicacion')
        sin_ubicacion.groups.add(Group.objects.get(name='scompras'))
        bloqueo = self.registrar_bloqueo()
        bloqueo.usuarios_habilitados.add(self.solicitante)

        self.client.force_login(self.administrador)
        for ruta in (
            reverse('scompras:bloqueos_solicitudes'),
            reverse('scompras:bloqueo_solicitudes_excepciones', args=[bloqueo.pk]),
        ):
            respuesta = self.client.get(ruta)
            self.assertContains(respuesta, 'María José López')
            self.assertContains(respuesta, '@solicitante-bloqueado')
            self.assertContains(respuesta, 'Departamento de prueba · Sección de prueba')
            self.assertContains(respuesta, 'Sin ubicación asignada')
            self.assertContains(respuesta, 'selector_usuarios.js')
        self.assertContains(respuesta, 'checked')
