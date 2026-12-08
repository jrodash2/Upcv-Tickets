from io import BytesIO

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from .models import Departamento, Insumo, InsumoSolicitud, Seccion, Servicio, ServicioSolicitud, SolicitudCompra, UsuarioDepartamento


class ReporteSolicitudesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user('admin-exporta')
        cls.admin.groups.add(Group.objects.get_or_create(name='Administrador')[0])
        cls.otro = User.objects.create_user('super-sin-grupo', is_staff=True, is_superuser=True)
        departamento = Departamento.objects.create(id_departamento='reporte', nombre='Finanzas')
        seccion = Seccion.objects.create(nombre='Almacén', departamento=departamento)
        cls.justificacion = '=1+1\n' + ('Descripción extendida. ' * 1600) + 'palabrafinalúnica'
        cls.solicitud = SolicitudCompra.objects.bulk_create([
            SolicitudCompra(usuario=cls.otro, seccion=seccion, descripcion=cls.justificacion),
            SolicitudCompra(usuario=cls.otro, seccion=seccion, descripcion='Otra justificación'),
        ])[0]
        insumo = Insumo.objects.create(
            renglon=1, codigo_insumo='001', nombre='Papel', nombre_presentacion='Caja',
            codigo_presentacion='002', cantidad_unidad_presentacion='100',
        )
        cls.solicitud.insumos.add(insumo)
        InsumoSolicitud.objects.create(solicitud=cls.solicitud, insumo=insumo, cantidad=4)
        servicio = Servicio.objects.create(concepto='Reparto', renglon='100', unidad_medida='Viaje')
        ServicioSolicitud.objects.create(solicitud=cls.solicitud, servicio=servicio, cantidad=2, observacion='=2+2')

    def test_listado_y_exportacion_requieren_grupo(self):
        self.client.force_login(self.otro)
        for nombre in ('exportar_solicitudes_excel', 'administracion_solicitudes_listado'):
            self.assertEqual(self.client.get(reverse(f'scompras:{nombre}')).status_code, 403)

    def test_tabla_busca_y_devuelve_la_justificacion_completa(self):
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse('scompras:administracion_solicitudes_listado'), {
            'draw': 3, 'length': 1, 'search[value]': 'Almacén palabrafinalúnica',
        }).json()
        self.assertEqual(respuesta['draw'], 3)
        self.assertEqual(respuesta['recordsTotal'], 2)
        self.assertEqual(respuesta['recordsFiltered'], 1)
        self.assertEqual(respuesta['data'][0]['justificacion'], self.justificacion)

    def test_excel_exporta_detalles_y_conserva_texto_sin_formulas(self):
        self.client.force_login(self.admin)
        respuesta = self.client.get(reverse('scompras:exportar_solicitudes_excel'))
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('.xlsx', respuesta['Content-Disposition'])
        libro = load_workbook(BytesIO(b''.join(respuesta.streaming_content)))
        self.addCleanup(libro.close)
        hoja = libro['Solicitudes']
        self.assertEqual(hoja.max_row, 3)
        self.assertEqual(hoja['T2'].data_type, 's')
        fragmentos = [fila[-1] for fila in libro['Textos extensos'].iter_rows(min_row=2, values_only=True)]
        self.assertEqual(''.join(fragmentos), self.justificacion)
        self.assertEqual(libro['Insumos']['H2'].value, 4)
        self.assertEqual(libro['Insumos vinculados']['C2'].value, '001')
        self.assertEqual(libro['Servicios']['K2'].value, '=2+2')
        self.assertEqual(libro['Servicios']['K2'].data_type, 's')

    def test_reporte_de_ubicacion_usa_la_plantilla_y_limita_los_detalles(self):
        otra = Seccion.objects.create(nombre='Otra ubicación', departamento=self.solicitud.seccion.departamento)
        externa = SolicitudCompra.objects.bulk_create([
            SolicitudCompra(usuario=self.otro, seccion=otra, descripcion='Solicitud de otra sección'),
        ])[0]
        detalle = InsumoSolicitud.objects.get(solicitud=self.solicitud)
        InsumoSolicitud.objects.create(solicitud=externa, insumo=detalle.insumo, cantidad=77)
        externa.insumos.add(detalle.insumo)
        ServicioSolicitud.objects.create(
            solicitud=externa, servicio=ServicioSolicitud.objects.get(solicitud=self.solicitud).servicio, cantidad=99,
        )
        url = reverse('scompras:exportar_solicitudes_seccion_excel', args=[self.solicitud.seccion_id])
        self.client.force_login(self.otro)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.admin)
        respuesta = self.client.get(url)
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn(f'ubicacion-{self.solicitud.seccion_id}', respuesta['Content-Disposition'])
        libro = load_workbook(BytesIO(b''.join(respuesta.streaming_content)))
        self.addCleanup(libro.close)
        self.assertEqual(libro.sheetnames, ['Hoja2', 'Hoja1', 'Textos extensos'])
        hoja = libro['Hoja2']
        self.assertEqual(hoja.max_column, 27)
        self.assertEqual(hoja.max_row, 4)
        self.assertEqual([hoja[f'{columna}1'].value for columna in ('A', 'B', 'C', 'O', 'AA')],
                         ['codigo_correlativo', 'descripcion_solicitud', 'fecha_solicitud', 'tipo_solicitado', 'observacion'])
        tabla = hoja.tables['SolicitudesPorUbicacion']
        self.assertEqual(tabla.ref, 'A1:AA4')
        self.assertEqual(tabla.tableStyleInfo.name, 'TableStyleMedium7')
        self.assertTrue(tabla.tableStyleInfo.showRowStripes)
        self.assertEqual(hoja['C2'].number_format, 'm/d/yy h:mm')
        self.assertEqual(hoja['B2'].data_type, 's')
        self.assertEqual([hoja[f'O{fila}'].value for fila in (2, 3, 4)], ['INSUMO', 'SERVICIO', 'NULL'])
        self.assertEqual((hoja['Q2'].value, hoja['T2'].value, hoja['V2'].value), (4, '001', 'Caja'))
        self.assertEqual((hoja['Q3'].value, hoja['V3'].value, hoja['AA3'].value), (2, 'Servicio', '=2+2'))
        self.assertEqual(hoja['AA3'].data_type, 's')
        fragmentos = [fila[-1] for fila in libro['Textos extensos'].iter_rows(min_row=2, values_only=True) if fila[0] == 2]
        self.assertEqual(''.join(fragmentos), self.justificacion)
        inexistente = reverse('scompras:exportar_solicitudes_seccion_excel', args=[999999])
        self.assertEqual(self.client.get(inexistente).status_code, 404)

    def test_vistas_de_ubicacion_sin_tabla_repetida_y_con_boton_restringido(self):
        seccion = self.solicitud.seccion
        self.otro.groups.add(Group.objects.get_or_create(name='scompras')[0])
        UsuarioDepartamento.objects.create(usuario=self.otro, departamento=seccion.departamento, seccion=seccion)
        detalle = reverse('scompras:detalle_seccion', args=[seccion.departamento_id, seccion.pk])
        usuario = reverse('scompras:detalle_seccion_usuario')
        descarga = reverse('scompras:exportar_solicitudes_seccion_excel', args=[seccion.pk])
        for cuenta, rutas in ((self.admin, (detalle,)), (self.otro, (detalle, usuario))):
            self.client.force_login(cuenta)
            for ruta in rutas:
                respuesta = self.client.get(ruta)
                self.assertContains(respuesta, 'id="crear-solicitud-titulo"')
                self.assertContains(respuesta, 'Todas las Solicitudes')
                self.assertNotContains(respuesta, 'id="solicitudesTable"')
                if cuenta == self.admin:
                    self.assertContains(respuesta, descarga)
                else:
                    self.assertNotContains(respuesta, descarga)
