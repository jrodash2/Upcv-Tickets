from datetime import datetime
from tempfile import TemporaryFile

from django.core.exceptions import PermissionDenied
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


def guardar_excel(destino, *, seccion=None):
    libro = Workbook(write_only=True)
    textos = None
    for nombre, modelo, columnas in HOJAS:
        encabezados, campos = zip(*columnas)
        hoja = crear_hoja(libro, nombre, encabezados)
        registros = modelo.objects.order_by('pk')
        if modelo is AuditoriaSolicitudCompra:
            registros = registros.filter(solicitud__isnull=False)
        if seccion is not None:
            if modelo is SolicitudCompra:
                registros = registros.filter(seccion=seccion)
            elif modelo is SolicitudCompra.insumos.through:
                registros = registros.filter(solicitudcompra__seccion=seccion)
            else:
                registros = registros.filter(solicitud__seccion=seccion)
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


@never_cache
@require_GET
def exportar_solicitudes(request, seccion_id=None):
    if not is_admin_group(request.user):
        raise PermissionDenied
    seccion = get_object_or_404(Seccion, pk=seccion_id) if seccion_id is not None else None
    ubicacion = f'-ubicacion-{seccion.pk}' if seccion is not None else ''
    archivo = TemporaryFile()
    try:
        guardar_excel(archivo, seccion=seccion)
        archivo.seek(0)
        return FileResponse(
            archivo, as_attachment=True, content_type=TIPO_XLSX,
            filename=f'solicitudes-de-compra{ubicacion}-{timezone.localdate():%Y-%m-%d}.xlsx',
        )
    except Exception:
        archivo.close()
        raise
