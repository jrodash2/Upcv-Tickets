from datetime import datetime, timezone as utc
from zoneinfo import ZoneInfo

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Departamento, Seccion, SolicitudCompra, UsuarioDepartamento


class DashboardScomprasTests(TestCase):
    def test_agrupa_por_anio_local_y_limita_las_cifras_a_la_seccion_asignada(self):
        usuario = User.objects.create_user('dashboard-compras')
        usuario.groups.add(Group.objects.get_or_create(name='scompras')[0])
        departamento = Departamento.objects.create(id_departamento='dashboard', nombre='Compras')
        seccion = Seccion.objects.create(nombre='Sección propia', departamento=departamento)
        otra = Seccion.objects.create(nombre='Sección ajena', departamento=departamento)
        UsuarioDepartamento.objects.create(usuario=usuario, departamento=departamento, seccion=seccion)

        def solicitud(seccion, estado, fecha):
            return SolicitudCompra(
                usuario=usuario, seccion=seccion, estado=estado, fecha_solicitud=fecha,
                descripcion='Solicitud de prueba',
            )

        with timezone.override(ZoneInfo('America/Guatemala')):
            anio = timezone.localdate().year
            inicio_utc = datetime(anio, 1, 1, 2, tzinfo=utc.utc)
            inicio_local = datetime(anio, 1, 1, 6, tzinfo=utc.utc)
            SolicitudCompra.objects.bulk_create([
                solicitud(seccion, 'Creada', inicio_utc),
                solicitud(seccion, 'Finalizada', inicio_local),
                solicitud(seccion, 'Rechazada', inicio_local),
                solicitud(otra, 'Finalizada', inicio_local),
            ])
            self.client.force_login(usuario)
            respuesta = self.client.get(reverse('scompras:dashboard_usuario'))
        self.assertContains(respuesta, 'Solicitudes por año')
        self.assertEqual(respuesta.context['solicitudes_anio'], [
            {'anio': anio, 'total': 2}, {'anio': anio - 1, 'total': 1},
        ])
        self.assertEqual(respuesta.context['total_solicitudes'], 3)
        self.assertEqual(respuesta.context['total_anio_actual'], 2)
        self.assertEqual(respuesta.context['total_finalizadas'], 1)
        self.assertEqual([estado['total'] for estado in respuesta.context['solicitudes_estado']], [1, 1, 1])
