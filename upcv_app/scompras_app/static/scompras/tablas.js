(() => {
  const $ = window.jQuery;
  if (!$?.fn?.dataTable) return;

  const idioma = {
    search: 'Buscar:',
    lengthMenu: 'Mostrar _MENU_ registros',
    info: 'Mostrando _START_ a _END_ de _TOTAL_ registros',
    infoEmpty: 'Sin registros',
    infoFiltered: '(filtrados de _MAX_ registros)',
    emptyTable: 'No hay registros disponibles.',
    zeroRecords: 'No se encontraron coincidencias.',
    processing: 'Cargando…',
    paginate: { first: 'Primera', previous: 'Anterior', next: 'Siguiente', last: 'Última' },
  };

  function activarTabla(tabla, opciones = {}) {
    if ($.fn.dataTable.isDataTable(tabla)) return $(tabla).DataTable();
    tabla.querySelectorAll('tbody tr').forEach(fila => {
      // DataTables genera su propio mensaje para tablas vacías.
      if (fila.cells.length === 1 && fila.cells[0].hasAttribute('colspan')) fila.remove();
    });
    tabla.classList.add('display');
    return $(tabla).DataTable({
      language: idioma,
      pageLength: 10,
      lengthMenu: [10, 25, 50, 100],
      autoWidth: false,
      order: [],
      ...opciones,
    });
  }

  window.tablasCompras = {
    activar: activarTabla,
    desmontar(tabla) {
      if ($.fn.dataTable.isDataTable(tabla)) $(tabla).DataTable().destroy();
    },
  };

  $(() => {
    document.querySelectorAll('table[data-tabla-compras]').forEach(tabla => activarTabla(tabla));
    const listado = document.querySelector('table[data-solicitudes-listado]');
    if (!listado) return;

    const texto = $.fn.dataTable.render.text();
    activarTabla(listado, {
      serverSide: true,
      processing: true,
      searchDelay: 350,
      ajax: listado.dataset.solicitudesListado,
      columns: [
        { data: 'correlativo', render: texto },
        { data: 'fecha', render: texto },
        { data: 'solicitante', render: texto },
        { data: 'ubicacion', render: texto },
        { data: 'estado', render: texto },
        { data: 'justificacion', render: texto, className: 'compras-justificacion' },
        { data: 'id', orderable: false, searchable: false, render(id, tipo, solicitud) {
          if (tipo !== 'display') return id;
          const enlace = document.createElement('a');
          enlace.href = solicitud.url;
          enlace.className = 'btn btn-outline-primary btn-sm';
          enlace.textContent = 'Ver detalle';
          return enlace.outerHTML;
        } },
      ],
    });
  });
})();
