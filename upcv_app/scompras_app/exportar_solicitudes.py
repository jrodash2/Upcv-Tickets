from datetime import datetime
from tempfile import TemporaryFile

from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

from .models import (
    AuditoriaSolicitudCompra, CDP, ConstanciaDisponibilidad, InsumoSolicitud,
    Seccion, ServicioSolicitud, SolicitudCompra, SolicitudPasoEstado,
)
from .permissions import is_admin_group

TIPO_XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
LIMITE_TEXTO = 32767
CLAVES = ('ID solicitud', 'Correlativo')

# Cada detalle conserva la clave de la solicitud para cruzar las hojas en Excel.
HOJAS = (
    ('Solicitudes', SolicitudCompra, (
        ('ID solicitud', 'id'), ('Correlativo', 'codigo_correlativo'),
        ('Fecha de solicitud', 'fecha_solicitud'), ('Estado registrado', 'estado'),
        ('Prioridad', 'prioridad'), ('Usuario solicitante', 'usuario__username'),
        ('Nombres del solicitante', 'usuario__first_name'), ('Apellidos del solicitante', 'usuario__last_name'),
        ('Departamento', 'seccion__departamento__nombre'), ('Sección', 'seccion__nombre'),
        ('Código producto', 'producto__codigo'), ('Producto', 'producto__nombre'),
        ('Código subproducto', 'subproducto__codigo'), ('Subproducto', 'subproducto__nombre'),
        ('Analista asignado', 'analista_asignado__username'),
        ('Fecha de asignación', 'fecha_asignacion_analista'), ('Tipo de proceso', 'tipo_proceso__nombre'),
        ('Subtipo de proceso', 'subtipo_proceso__nombre'), ('Paso actual', 'paso_actual'),
        ('Justificación', 'descripcion'),
    )),
    ('Insumos', InsumoSolicitud, (*zip(CLAVES, ('solicitud_id', 'solicitud__codigo_correlativo')),
        ('ID detalle', 'id'), ('Renglón asignado', 'renglon'), ('Renglón de catálogo', 'insumo__renglon'),
        ('Código insumo', 'insumo__codigo_insumo'), ('Insumo', 'insumo__nombre'), ('Cantidad', 'cantidad'),
        ('Código presentación', 'insumo__codigo_presentacion'), ('Presentación', 'insumo__nombre_presentacion'),
        ('Cantidad por presentación', 'insumo__cantidad_unidad_presentacion'),
        ('Características de catálogo', 'insumo__caracteristicas'), ('Características especiales', 'caracteristica_especial'),
    )),
    ('Insumos vinculados', SolicitudCompra.insumos.through, (
        *zip(CLAVES, ('solicitudcompra_id', 'solicitudcompra__codigo_correlativo')),
        ('Código insumo', 'insumo__codigo_insumo'), ('Insumo', 'insumo__nombre'),
        ('Código presentación', 'insumo__codigo_presentacion'), ('Presentación', 'insumo__nombre_presentacion'),
    )),
    ('Servicios', ServicioSolicitud, (*zip(CLAVES, ('solicitud_id', 'solicitud__codigo_correlativo')),
        ('ID detalle', 'id'), ('Servicio de catálogo', 'servicio__concepto'),
        ('Nombre personalizado', 'nombre_override'), ('Cantidad', 'cantidad'),
        ('Renglón', 'servicio__renglon'), ('Unidad', 'servicio__unidad_medida'),
        ('Características de catálogo', 'servicio__caracteristica_especial'),
        ('Características especiales', 'caracteristica_especial'), ('Observación', 'observacion'),
    )),
    ('CDP y CDO', CDP, (*zip(CLAVES, ('solicitud_id', 'solicitud__codigo_correlativo')),
        ('ID CDP', 'id'), ('Año presupuestario', 'renglon__presupuesto_anual__anio'),
        ('Renglón', 'renglon__codigo_renglon'), ('Descripción del renglón', 'renglon__descripcion'),
        ('Monto CDP', 'monto'), ('Estado CDP', 'estado'), ('Creación CDP', 'fecha_creacion'),
        ('Actualización CDP', 'fecha_actualizacion'), ('ID CDO', 'cdo__id'),
        ('Monto CDO', 'cdo__monto'), ('Creación CDO', 'cdo__fecha_creacion'),
    )),
    ('Constancias', ConstanciaDisponibilidad, (*zip(CLAVES, ('solicitud_id', 'solicitud__codigo_correlativo')),
        ('Número', 'numero'), ('Ejercicio fiscal', 'ejercicio_fiscal'),
        ('Fecha de creación', 'fecha_creacion'), ('Usuario', 'creado_por__username'),
    )),
    ('Pasos del proceso', SolicitudPasoEstado, (*zip(CLAVES, ('solicitud_id', 'solicitud__codigo_correlativo')),
        ('Número de paso', 'paso__numero'), ('Paso', 'paso__titulo'), ('Completado', 'completado'),
        ('Fecha de cumplimiento', 'fecha_completado'), ('Completado por', 'completado_por__username'), ('Nota', 'nota'),
    )),
    ('Historial', AuditoriaSolicitudCompra, (*zip(CLAVES, ('solicitud_pk', 'correlativo')),
        ('Administrador', 'usuario__username'), ('Fecha de cambio', 'fecha'), ('Fecha anterior', 'fecha_anterior'),
        ('Fecha nueva', 'fecha_nueva'), ('Estado anterior', 'estado_anterior'), ('Estado nuevo', 'estado_nuevo'),
        ('Observación', 'observacion'),
    )),
)


def celda(hoja, valor):
    if isinstance(valor, datetime):
        valor = timezone.localtime(valor).replace(tzinfo=None) if timezone.is_aware(valor) else valor
    resultado = WriteOnlyCell(hoja, value=valor)
    if isinstance(valor, str):
        resultado.data_type = 's'
        resultado.alignment = Alignment(vertical='top', wrap_text=True)
    return resultado


def crear_hoja(libro, nombre, encabezados):
    hoja = libro.create_sheet(nombre)
    hoja.freeze_panes = 'C2'
    for indice, titulo in enumerate(encabezados, start=1):
        hoja.column_dimensions[get_column_letter(indice)].width = 64 if titulo == 'Justificación' else 24
    celdas = [celda(hoja, titulo) for titulo in encabezados]
    for item in celdas:
        item.font = Font(color='FFFFFF', bold=True)
        item.fill = PatternFill('solid', fgColor='234C73')
    hoja.append(celdas)
    return hoja


def guardar_excel(destino):
    libro = Workbook(write_only=True)
    textos = None
    for nombre, modelo, columnas in HOJAS:
        encabezados, campos = zip(*columnas)
        hoja = crear_hoja(libro, nombre, encabezados)
        registros = modelo.objects.order_by('pk')
        if modelo is AuditoriaSolicitudCompra:
            registros = registros.filter(solicitud__isnull=False)
        fila_excel = 1
        for fila_excel, registro in enumerate(registros.values_list(*campos).iterator(chunk_size=1000), start=2):
            celdas = []
            for titulo, valor in zip(encabezados, registro):
                if isinstance(valor, str):
                    valor = ILLEGAL_CHARACTERS_RE.sub('', valor)
                    if len(valor) > LIMITE_TEXTO:
                        if textos is None:
                            textos = crear_hoja(libro, 'Textos extensos', (
                                'Hoja', 'Fila', 'ID solicitud', 'Campo', 'Fragmento', 'Texto',
                            ))
                        for numero, comienzo in enumerate(range(0, len(valor), LIMITE_TEXTO), start=1):
                            fragmento = valor[comienzo:comienzo + LIMITE_TEXTO]
                            textos.append([celda(textos, dato) for dato in (
                                nombre, fila_excel, registro[0], titulo, numero, fragmento,
                            )])
                celdas.append(celda(hoja, valor))
            hoja.append(celdas)
        hoja.auto_filter.ref = f'A1:{get_column_letter(len(encabezados))}{fila_excel}'
    libro.save(destino)


COLUMNAS_UBICACION = (
    'codigo_correlativo', 'descripcion_solicitud', 'fecha_solicitud', 'estado', 'prioridad',
    'producto_id', 'subproducto_id', 'tipo_proceso_id', 'subtipo_proceso_id', 'paso_actual',
    'seccion_id', 'nombre_seccion', 'usuario_id', 'nombre_usuario', 'tipo_solicitado',
    'detalle_id', 'cantidad', 'renglon', 'item_id', 'codigo_item', 'nombre_item',
    'presentacion', 'cantidad_presentacion', 'codigo_presentacion', 'caracteristicas_catalogo',
    'caracteristica_solicitada', 'observacion',
)
ANCHO_UBICACION = (
    19.85546875, 81.140625, 16.7109375, 10.28515625, None, 14, 17.140625, 17.5703125,
    20.85546875, 13.7109375, 12.5703125, 21.28515625, 12.5703125, 33.42578125,
    16.42578125, 12.28515625, 10.85546875, 10.140625, 10.140625, 14.28515625,
    81.140625, 14.85546875, 23.7109375, 21.85546875, 81.140625, 81.140625, 14,
)


def renglon_excel(valor):
    return int(valor) if valor and valor.isascii() and valor.isdecimal() and len(valor) <= 15 else valor


def datos_insumo(insumo, detalle=None):
    return (
        'INSUMO', detalle.pk if detalle else 'NULL', detalle.cantidad if detalle else 'NULL',
        renglon_excel(detalle.renglon) if detalle else None, insumo.pk, insumo.codigo_insumo,
        insumo.nombre, insumo.nombre_presentacion, insumo.cantidad_unidad_presentacion,
        insumo.codigo_presentacion, insumo.caracteristicas, detalle.caracteristica_especial if detalle else None,
        'NULL',
    )


def filas_ubicacion(seccion):
    solicitudes = SolicitudCompra.objects.filter(seccion=seccion).select_related('usuario').prefetch_related(
        Prefetch('insumos_solicitud', queryset=InsumoSolicitud.objects.select_related('insumo').order_by('pk')),
        Prefetch('servicios_solicitud', queryset=ServicioSolicitud.objects.select_related('servicio').order_by('pk')),
        'insumos',
    ).order_by('codigo_correlativo', 'pk')
    for solicitud in solicitudes.iterator(chunk_size=500):
        usuario = solicitud.usuario
        datos = (
            solicitud.codigo_correlativo, solicitud.descripcion, solicitud.fecha_solicitud,
            solicitud.estado, solicitud.prioridad,
            *(str(pk) if pk is not None else 'NULL' for pk in (
                solicitud.producto_id, solicitud.subproducto_id, solicitud.tipo_proceso_id, solicitud.subtipo_proceso_id,
            )),
            solicitud.paso_actual, seccion.pk, seccion.nombre, solicitud.usuario_id,
            usuario.get_full_name() or usuario.get_username(),
        )
        detalles = list(solicitud.insumos_solicitud.all())
        servicios = list(solicitud.servicios_solicitud.all())
        con_detalle = {detalle.insumo_id for detalle in detalles}
        vinculados = [insumo for insumo in solicitud.insumos.all() if insumo.pk not in con_detalle]
        for detalle in detalles:
            yield datos + datos_insumo(detalle.insumo, detalle)
        for insumo in vinculados:
            yield datos + datos_insumo(insumo)
        for detalle in servicios:
            servicio = detalle.servicio
            yield datos + (
                'SERVICIO', detalle.pk, detalle.cantidad, renglon_excel(servicio.renglon), servicio.pk,
                'NULL', servicio.concepto, 'Servicio', 'NULL', 'NULL',
                *(valor if valor is not None else 'NULL' for valor in (
                    servicio.caracteristica_especial, detalle.caracteristica_especial, detalle.observacion,
                )),
            )
        if not (detalles or servicios or vinculados):
            yield datos + ('NULL',) * 13


def guardar_excel_ubicacion(destino, seccion):
    libro = Workbook()
    hoja = libro.active
    hoja.title = 'Hoja2'
    libro.create_sheet('Hoja1')
    for indice, ancho in enumerate(ANCHO_UBICACION, start=1):
        if ancho is not None:
            hoja.column_dimensions[get_column_letter(indice)].width = ancho
    hoja.append(COLUMNAS_UBICACION)
    textos = None
    for fila, registro in enumerate(filas_ubicacion(seccion), start=2):
        for columna, valor in enumerate(registro, start=1):
            if isinstance(valor, str):
                valor = ILLEGAL_CHARACTERS_RE.sub('', valor)
                if len(valor) > LIMITE_TEXTO:
                    if textos is None:
                        textos = libro.create_sheet('Textos extensos')
                        textos.append(('Fila de Hoja2', 'Campo', 'Fragmento', 'Texto'))
                    for numero, inicio in enumerate(range(0, len(valor), LIMITE_TEXTO), start=1):
                        textos.append((fila, COLUMNAS_UBICACION[columna - 1], numero, None))
                        fragmento = textos.cell(textos.max_row, 4, valor[inicio:inicio + LIMITE_TEXTO])
                        fragmento.data_type = 's'
                hoja.cell(fila, columna, valor).data_type = 's'
            elif isinstance(valor, datetime):
                fecha = timezone.localtime(valor).replace(tzinfo=None) if timezone.is_aware(valor) else valor
                hoja.cell(fila, columna, fecha).number_format = 'm/d/yy h:mm'
            else:
                hoja.cell(fila, columna, valor)
    tabla = Table(displayName='SolicitudesPorUbicacion', ref=f'A1:AA{max(2, hoja.max_row)}')
    tabla.tableStyleInfo = TableStyleInfo(
        name='TableStyleMedium7', showFirstColumn=False, showLastColumn=False,
        showRowStripes=True, showColumnStripes=False,
    )
    hoja.add_table(tabla)
    libro.save(destino)


@never_cache
@require_GET
def exportar_solicitudes(request, seccion_id=None):
    if not is_admin_group(request.user):
        raise PermissionDenied
    seccion = get_object_or_404(Seccion, pk=seccion_id) if seccion_id is not None else None
    ubicacion = f'-ubicacion-{seccion.pk}' if seccion is not None else ''
    archivo = TemporaryFile()
    try:
        if seccion is None:
            guardar_excel(archivo)
        else:
            guardar_excel_ubicacion(archivo, seccion)
        archivo.seek(0)
        return FileResponse(
            archivo, as_attachment=True, content_type=TIPO_XLSX,
            filename=f'solicitudes-de-compra{ubicacion}-{timezone.localdate():%Y-%m-%d}.xlsx',
        )
    except Exception:
        archivo.close()
        raise
