function normalizarBusqueda(texto) {
  return texto.normalize('NFD').replace(/\p{M}/gu, '').toLocaleLowerCase('es').trim();
}

for (const selector of document.querySelectorAll('[data-selector-usuarios]')) {
  const opciones = Array.from(selector.querySelectorAll('[data-usuario-opcion]'), fila => ({
    fila,
    texto: normalizarBusqueda(fila.textContent),
    casilla: fila.querySelector('input[type="checkbox"]'),
  }));
  if (opciones.length === 0) continue;

  const filtro = selector.querySelector('[data-filtro-usuarios]');
  const busqueda = filtro.querySelector('input[type="search"]');
  const total = filtro.querySelector('[data-total-usuarios]');
  const sinResultados = selector.querySelector('[data-usuarios-sin-resultados]');

  function actualizar() {
    const palabras = normalizarBusqueda(busqueda.value).split(/\s+/);
    let visibles = 0;
    let seleccionados = 0;
    for (const { fila, texto, casilla } of opciones) {
      fila.hidden = !palabras.every(palabra => texto.includes(palabra));
      if (!fila.hidden) visibles += 1;
      if (casilla.checked) seleccionados += 1;
    }
    sinResultados.hidden = visibles > 0;
    total.textContent = `Seleccionados: ${seleccionados} · ${visibles} de ${opciones.length} visibles`;
  }

  filtro.hidden = false;
  busqueda.addEventListener('input', actualizar);
  selector.addEventListener('change', actualizar);
  window.addEventListener('pageshow', actualizar);
  actualizar();
}
