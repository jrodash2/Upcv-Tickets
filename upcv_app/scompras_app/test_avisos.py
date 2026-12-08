from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import AvisoCompra, AvisoCompraLectura, Departamento, Seccion, UsuarioDepartamento


class AvisosCompraTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        usuarios = get_user_model().objects
        cls.admin = usuarios.create_user('admin-avisos')
        cls.admin.groups.add(Group.objects.get_or_create(name='Administrador')[0])
        grupo = Group.objects.get_or_create(name='scompras')[0]
        cls.destinatario = usuarios.create_user('destinatario', password='clave-solo-pruebas')
        cls.otro = usuarios.create_user('otro-destinatario')
        cls.destinatario.groups.add(grupo)
        cls.otro.groups.add(grupo)
        cls.superusuario = usuarios.create_user('super-avisos', is_staff=True, is_superuser=True)
        cls.inactivo = usuarios.create_user('ex-destinatario', is_active=False)
        cls.inactivo.groups.add(grupo)
        departamento = Departamento.objects.create(id_departamento='AV', nombre='Compras')
        seccion = Seccion.objects.create(nombre='Solicitudes', departamento=departamento)
        UsuarioDepartamento.objects.create(usuario=cls.destinatario, departamento=departamento, seccion=seccion)

    def url(self, nombre, *args):
        return reverse('scompras:' + nombre, args=args)

    def publicar(self, **campos):
        datos = {
            'titulo': 'Calendario de Compras',
            'contenido': 'Primera línea\nSegunda línea',
            'estado': AvisoCompra.Estado.PUBLICADO,
            'fecha_publicacion': timezone.now() - timedelta(minutes=1),
            'publicado_por': self.admin,
        }
        return AvisoCompra.objects.create(**(datos | campos))

    def pendientes(self):
        return self.client.get(self.url('avisos_pendientes')).json()

    def datos_formulario(self, accion='borrador', **campos):
        return {
            'accion': accion, 'titulo': 'Información de Compras', 'contenido': 'Contenido inicial',
            'prioridad': AvisoCompra.Prioridad.IMPORTANTE,
        } | campos

    def test_panel_y_menu_solo_para_grupo_administrador(self):
        url = self.url('avisos_panel')
        self.assertEqual(self.client.get(url).status_code, 302)
        for usuario in (self.destinatario, self.superusuario):
            self.client.force_login(usuario)
            self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.admin)
        respuesta = self.client.get(url)
        self.assertContains(respuesta, 'Administración de Avisos de Compras')
        self.assertContains(respuesta, 'class="sidebar-link active" href="' + url + '"')
        self.assertNotContains(respuesta, 'compras-avisos-contador')
        self.client.force_login(self.destinatario)
        bandeja = self.client.get(self.url('avisos_bandeja'))
        self.assertNotContains(bandeja, f'href="{url}"')
        self.assertContains(bandeja, 'id="compras-avisos-contador"')

    def test_roles_en_todos_los_endpoints(self):
        aviso = self.publicar()
        for usuario in (self.destinatario, self.superusuario):
            self.client.force_login(usuario)
            for ruta, args in (
                ('avisos_nuevo', ()), ('avisos_detalle_admin', (aviso.pk,)),
                ('avisos_editar', (aviso.pk,)), ('avisos_lecturas', (aviso.pk,)),
            ):
                self.assertEqual(self.client.get(self.url(ruta, *args)).status_code, 403)
            self.assertEqual(self.client.post(self.url('avisos_accion', aviso.pk), {'accion': 'archivar'}).status_code, 403)
        for usuario in (self.admin, self.superusuario):
            self.client.force_login(usuario)
            self.assertEqual(self.client.get(self.url('avisos_bandeja')).status_code, 403)
            self.assertEqual(self.client.get(self.url('avisos_pendientes')).status_code, 403)
            self.assertEqual(self.client.post(self.url('avisos_leer', aviso.pk)).status_code, 403)

    def test_guardar_borrador_editar_y_publicar(self):
        self.client.force_login(self.admin)
        respuesta = self.client.post(self.url('avisos_nuevo'), self.datos_formulario())
        aviso = AvisoCompra.objects.get()
        self.assertRedirects(respuesta, self.url('avisos_detalle_admin', aviso.pk))
        self.assertEqual(aviso.estado, AvisoCompra.Estado.BORRADOR)
        self.assertIsNone(aviso.publicado_por)
        respuesta = self.client.post(self.url('avisos_editar', aviso.pk), self.datos_formulario('publicar', titulo='Texto final'))
        self.assertEqual(respuesta.status_code, 302)
        aviso.refresh_from_db()
        self.assertEqual(aviso.estado, AvisoCompra.Estado.PUBLICADO)
        self.assertEqual(aviso.publicado_por, self.admin)
        self.assertEqual(aviso.titulo, 'Texto final')
        self.assertTrue(AvisoCompra.objects.vigentes().filter(pk=aviso.pk).exists())

    def test_programacion_y_validacion_local_de_fechas(self):
        self.client.force_login(self.admin)
        inicio = timezone.localtime() + timedelta(hours=2)
        formato = '%Y-%m-%dT%H:%M'
        datos = self.datos_formulario('publicar', fecha_publicacion=inicio.strftime(formato))
        invalidos = datos | {'fecha_expiracion': (inicio - timedelta(hours=1)).strftime(formato)}
        respuesta = self.client.post(self.url('avisos_nuevo'), invalidos)
        self.assertContains(respuesta, 'La expiración debe ser posterior a la publicación.')
        respuesta = self.client.post(self.url('avisos_nuevo'), datos | {'titulo': '   '})
        self.assertTrue(respuesta.context['formulario'].errors['titulo'])
        self.assertFalse(AvisoCompra.objects.exists())
        self.client.post(self.url('avisos_nuevo'), datos)
        aviso = AvisoCompra.objects.get()
        self.assertEqual(aviso.fecha_publicacion, inicio.replace(second=0, microsecond=0))
        self.assertFalse(AvisoCompra.objects.vigentes().exists())
        self.assertTrue(AvisoCompra.objects.vigentes(ahora=inicio).exists())

    def test_solo_avisos_vigentes_orden_prioridad_y_fecha(self):
        ahora = timezone.now()
        AvisoCompra.objects.create(titulo='Borrador oculto', contenido='Borrador')
        self.publicar(titulo='Programado oculto', fecha_publicacion=ahora + timedelta(hours=1))
        self.publicar(titulo='Expirado oculto', fecha_expiracion=ahora)
        self.publicar(titulo='Desactivado oculto', activo=False)
        self.publicar(titulo='Archivado oculto', estado=AvisoCompra.Estado.ARCHIVADO)
        self.publicar(titulo='Aviso informativo')
        self.publicar(titulo='Aviso importante', prioridad=AvisoCompra.Prioridad.IMPORTANTE)
        self.publicar(titulo='Urgente anterior', prioridad=AvisoCompra.Prioridad.URGENTE, fecha_publicacion=ahora - timedelta(hours=1))
        self.publicar(titulo='Urgente más reciente', prioridad=AvisoCompra.Prioridad.URGENTE)
        self.client.force_login(self.destinatario)
        datos = self.pendientes()
        self.assertEqual(datos['pendientes'], 4)
        self.assertEqual(datos['aviso']['titulo'], 'Urgente más reciente')
        respuesta = self.client.get(self.url('avisos_bandeja'))
        self.assertNotContains(respuesta, 'oculto')
        self.assertEqual([aviso.titulo for aviso in respuesta.context['pagina']], [
            'Urgente más reciente', 'Urgente anterior', 'Aviso importante', 'Aviso informativo',
        ])

    def test_resumen_en_vivo_refleja_publicaciones_y_lecturas_personales(self):
        aviso = self.publicar()
        self.publicar(titulo='Programado', fecha_publicacion=timezone.now() + timedelta(hours=1))
        url = self.url('avisos_pendientes')
        self.client.force_login(self.destinatario)
        def resumen():
            return self.client.get(url, {'resumen': 1}).json()['avisos']

        self.assertEqual(resumen(), [{'id': aviso.pk, 'titulo': aviso.titulo, 'prioridad': aviso.prioridad}])
        nuevo = self.publicar(titulo='Nuevo urgente', prioridad=AvisoCompra.Prioridad.URGENTE)
        self.assertEqual([item['id'] for item in resumen()], [nuevo.pk, aviso.pk])
        self.client.post(self.url('avisos_leer', nuevo.pk))
        self.assertEqual([item['id'] for item in resumen()], [aviso.pk])
        self.client.force_login(self.otro)
        self.assertEqual([item['id'] for item in resumen()], [nuevo.pk, aviso.pk])

    def test_login_existente_modal_una_vez_y_cerrar_sin_lectura(self):
        aviso = self.publicar()
        login = self.url('signin')
        dashboard = self.url('dashboard_usuario')
        credenciales = {'username': self.destinatario.username, 'password': 'clave-solo-pruebas'}
        respuesta = self.client.post(login, credenciales)
        self.assertRedirects(respuesta, dashboard, fetch_redirect_response=False)
        respuesta = self.client.get(dashboard)
        self.assertContains(respuesta, 'data-autoinicio="true"')
        self.assertEqual(respuesta.context['avisos']['pendientes'], 1)
        self.assertEqual(self.pendientes()['aviso']['titulo'], aviso.titulo)
        self.assertFalse(AvisoCompraLectura.objects.exists())
        self.assertNotContains(self.client.get(dashboard), 'data-autoinicio="true"')
        self.assertContains(self.client.get(self.url('avisos_bandeja')), aviso.titulo)
        self.client.logout()
        self.client.post(login, credenciales)
        self.assertContains(self.client.get(dashboard), 'data-autoinicio="true"')

    def test_login_destinatario_sin_seccion(self):
        self.publicar()
        self.client.force_login(self.otro)
        respuesta = self.client.get(self.url('dashboard_usuario'))
        self.assertContains(respuesta, 'No tienes asignada ninguna sección.')
        self.assertContains(respuesta, 'data-autoinicio="true"')

    def test_lectura_individual_idempotente_y_siguiente_aviso(self):
        primero = self.publicar(prioridad=AvisoCompra.Prioridad.URGENTE)
        segundo = self.publicar(titulo='Siguiente')
        self.client.force_login(self.destinatario)
        url = self.url('avisos_leer', primero.pk)
        self.assertEqual(self.client.get(url).status_code, 405)
        for _ in range(2):
            respuesta = self.client.post(url, {'usuario': self.otro.pk}, headers={'Accept': 'application/json'})
            self.assertEqual(respuesta.json()['pendientes'], 1)
            self.assertEqual(respuesta.json()['aviso']['titulo'], segundo.titulo)
        lectura = AvisoCompraLectura.objects.get()
        self.assertEqual(lectura.usuario, self.destinatario)
        self.assertIsNotNone(lectura.fecha_lectura)
        self.assertContains(self.client.get(self.url('avisos_bandeja')), 'Leído')
        self.client.post(self.url('avisos_leer', segundo.pk))
        self.assertEqual(self.pendientes(), {'pendientes': 0, 'aviso': None})
        self.client.force_login(self.otro)
        self.assertEqual(self.pendientes()['pendientes'], 2)

    def test_rechaza_avisos_no_disponibles_y_exige_csrf(self):
        expirado = self.publicar(fecha_expiracion=timezone.now())
        self.client.force_login(self.destinatario)
        self.assertEqual(self.client.post(self.url('avisos_leer', expirado.pk)).status_code, 404)
        vigente = self.publicar()
        cliente = Client(enforce_csrf_checks=True)
        cliente.force_login(self.destinatario)
        self.assertEqual(cliente.post(self.url('avisos_leer', vigente.pk)).status_code, 403)
        cliente.get(self.url('avisos_bandeja'))
        token = cliente.cookies['csrftoken'].value
        self.assertEqual(cliente.post(self.url('avisos_leer', vigente.pk), headers={'X-CSRFToken': token}).status_code, 302)
        cliente.force_login(self.admin)
        self.assertEqual(cliente.post(self.url('avisos_accion', vigente.pk), {'accion': 'archivar'}).status_code, 403)

    def test_sin_duplicados_en_base_de_datos(self):
        aviso = self.publicar()
        AvisoCompraLectura.objects.create(aviso=aviso, usuario=self.destinatario)
        with self.assertRaises(IntegrityError), transaction.atomic():
            AvisoCompraLectura.objects.create(aviso=aviso, usuario=self.destinatario)

    def test_archivar_desactivar_y_copiar_preserva_original_y_lecturas(self):
        aviso = self.publicar()
        AvisoCompraLectura.objects.create(aviso=aviso, usuario=self.destinatario)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(self.url('avisos_editar', aviso.pk), self.datos_formulario()).status_code, 404)
        url = self.url('avisos_accion', aviso.pk)
        for accion, vigente in [('desactivar', False), ('activar', True), ('archivar', False)]:
            self.assertEqual(self.client.post(url, {'accion': accion}).status_code, 302)
            self.assertEqual(AvisoCompra.objects.vigentes().filter(pk=aviso.pk).exists(), vigente)
        self.client.post(url, {'accion': 'copiar'})
        copia = AvisoCompra.objects.exclude(pk=aviso.pk).get()
        self.assertEqual(copia.estado, AvisoCompra.Estado.BORRADOR)
        self.assertEqual(copia.contenido, aviso.contenido)
        self.assertFalse(copia.lecturas.exists())
        self.assertEqual(aviso.lecturas.count(), 1)

    def test_resumen_filtros_y_seguimiento_limitado_a_destinatarios(self):
        aviso = self.publicar(titulo='Aviso buscado')
        self.publicar(titulo='Otro aviso', estado=AvisoCompra.Estado.ARCHIVADO)
        AvisoCompraLectura.objects.create(aviso=aviso, usuario=self.destinatario)
        AvisoCompraLectura.objects.create(aviso=aviso, usuario=self.inactivo)
        self.client.force_login(self.admin)
        respuesta = self.client.get(self.url('avisos_panel'), {'q': 'buscado', 'estado': 'PUBLICADO', 'orden': 'prioridad'})
        self.assertEqual(respuesta.context['resumen'], {'total': 2, 'vigentes': 1, 'borradores': 0, 'archivados': 1})
        self.assertEqual([obj.pk for obj in respuesta.context['pagina']], [aviso.pk])
        respuesta = self.client.get(self.url('avisos_lecturas', aviso.pk))
        self.assertEqual([respuesta.context[k] for k in ('total', 'leidos', 'pendientes', 'porcentaje')], [2, 1, 1, 50])
        self.assertNotContains(respuesta, self.inactivo.username)
        respuesta = self.client.get(self.url('avisos_lecturas', aviso.pk), {'historicas': 1})
        self.assertContains(respuesta, self.inactivo.username)

    def test_plantillas_escapan_texto(self):
        contenido = '<script>alert("no ejecutar")</script>\nSegunda línea'
        self.publicar(contenido=contenido)
        self.client.force_login(self.destinatario)
        respuesta = self.client.get(self.url('avisos_bandeja'))
        self.assertNotContains(respuesta, '<script>alert(')
        self.assertContains(respuesta, '&lt;script&gt;')
