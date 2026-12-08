(() => {
    const dialogo = document.getElementById('compras-avisos-modal');
    if (!dialogo || !window.bootstrap?.Modal || !window.bootstrap?.Toast) return;

    const modal = bootstrap.Modal.getOrCreateInstance(dialogo);
    const notificacion = document.getElementById('compras-avisos-toast');
    const toast = bootstrap.Toast.getOrCreateInstance(notificacion, { autohide: false });
    const campana = document.getElementById('compras-avisos-campana');
    const contador = document.getElementById('compras-avisos-contador');
    const formulario = dialogo.querySelector('form');
    const boton = formulario.querySelector('[type="submit"]');
    const error = dialogo.querySelector('[data-aviso-error]');
    const mensaje = dialogo.querySelector('[data-aviso-mensaje]');
    const restantes = dialogo.querySelector('[data-aviso-restantes]');
    const lista = notificacion.querySelector('[data-aviso-toast-lista]');
    const tituloNotificacion = notificacion.querySelector('[data-aviso-toast-titulo]');
    const campos = Object.fromEntries(
        Array.from(dialogo.querySelectorAll('[data-aviso]'), campo => [campo.dataset.aviso, campo])
    );
    const colores = {
        URGENTE: 'bg-danger',
        IMPORTANTE: 'bg-warning text-dark',
        INFORMATIVO: 'bg-info text-dark',
    };
    const encabezados = { Accept: 'application/json' };
    const resumenUrl = new URL(dialogo.dataset.pendientesUrl, window.location.href);
    resumenUrl.searchParams.set('resumen', '1');

    let conocidos = new Set(JSON.parse(document.getElementById('compras-avisos-iniciales').textContent));
    let novedades = [];
    let avisoActual;
    let consultando = false;
    let enAccion = false;
    let revision = 0;
    let timer;
    const intervaloRecordatorio = 5 * 60 * 1000;
    const claveRecordatorio = `scompras-avisos-recordatorio:${dialogo.dataset.usuario}`;
    let recordatorio = null;
    try {
        recordatorio = Number(sessionStorage.getItem(claveRecordatorio)) || null;
    } catch {
        // El recordatorio sigue disponible en la página si el almacenamiento está bloqueado.
    }

    function actualizarRecordatorio(fecha) {
        recordatorio = fecha;
        try {
            if (fecha === null) sessionStorage.removeItem(claveRecordatorio);
            else sessionStorage.setItem(claveRecordatorio, String(fecha));
        } catch {
            // Se conserva la fecha en memoria.
        }
    }

    function actualizarContador(pendientes) {
        contador.textContent = pendientes;
        if (!pendientes && recordatorio !== null) actualizarRecordatorio(null);
        if (pendientes && recordatorio === null) actualizarRecordatorio(Date.now() + intervaloRecordatorio);
    }

    async function consultar(url) {
        const respuesta = await fetch(url, { headers: encabezados, redirect: 'manual' });
        if (!respuesta.ok) {
            if (respuesta.type === 'opaqueredirect' || respuesta.status === 403) {
                window.clearInterval(timer);
            }
            throw new Error('No se pudieron consultar los avisos.');
        }
        return respuesta.json();
    }

    function mostrarAviso({ aviso, pendientes }) {
        actualizarContador(pendientes);
        avisoActual = aviso;
        if (!aviso) return;

        campos.titulo.textContent = aviso.titulo;
        campos.contenido.textContent = aviso.contenido;
        campos.prioridad.textContent = aviso.prioridad;
        campos.prioridad.className = `badge ${colores[aviso.nivel] || 'bg-secondary'}`;
        campos.fecha_publicacion.textContent = aviso.fecha_publicacion;
        campos.autor.textContent = aviso.autor ? ` · ${aviso.autor}` : '';
        dialogo.dataset.prioridad = aviso.nivel;
        restantes.textContent = pendientes === 1 ? '1 pendiente' : `${pendientes} pendientes`;

        if (!window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
            mensaje.animate(
                [{ opacity: 0, transform: 'translateY(7px)' }, { opacity: 1, transform: 'translateY(0)' }],
                { duration: 230, easing: 'ease-out' }
            );
        }
    }

    async function sondear() {
        if (document.hidden || consultando || enAccion) return;
        consultando = true;
        const version = revision;
        try {
            const { avisos } = await consultar(resumenUrl);
            if (revision !== version) return;
            actualizarContador(avisos.length);
            if (recordatorio !== null && Date.now() >= recordatorio && !document.hidden
                && !document.body.classList.contains('modal-open')) {
                await abrirModal();
                return;
            }

            const nuevos = avisos.filter(aviso => !conocidos.has(aviso.id));
            conocidos = new Set(avisos.map(aviso => aviso.id));
            const sinDescartar = new Set(novedades.map(aviso => aviso.id));
            nuevos.forEach(aviso => sinDescartar.add(aviso.id));
            novedades = avisos.filter(aviso => sinDescartar.has(aviso.id));
            if (!novedades.length) {
                toast.hide();
                return;
            }

            tituloNotificacion.textContent = novedades.length === 1
                ? 'Nuevo aviso de Compras' : `${novedades.length} avisos nuevos de Compras`;
            lista.replaceChildren(...novedades.slice(0, 3).map(aviso => {
                const item = document.createElement('li');
                item.className = 'text-break';
                item.textContent = aviso.prioridad === 'URGENTE' ? `Urgente · ${aviso.titulo}` : aviso.titulo;
                return item;
            }));
            if (novedades.length > 3) {
                const resto = document.createElement('li');
                resto.textContent = `+${novedades.length - 3} más`;
                lista.append(resto);
            }
            if (nuevos.length) toast.show();
        } catch {
            // Un fallo transitorio se vuelve a consultar en el siguiente intervalo.
        } finally {
            consultando = false;
        }
    }

    async function abrirModal() {
        if (enAccion) return;
        enAccion = true;
        revision += 1;
        error.hidden = true;
        try {
            mostrarAviso(await consultar(dialogo.dataset.pendientesUrl));
            if (avisoActual) {
                campana.focus({ preventScroll: true });
                toast.hide();
                modal.show();
            }
        } finally {
            enAccion = false;
        }
    }

    notificacion.addEventListener('hide.bs.toast', () => { novedades = []; });
    notificacion.querySelector('[data-aviso-abrir]').addEventListener('click', evento => {
        evento.preventDefault();
        abrirModal().catch(() => window.location.assign(campana.href));
    });
    dialogo.addEventListener('shown.bs.modal', () => campos.titulo.focus());
    dialogo.addEventListener('hidden.bs.modal', () => {
        if (recordatorio !== null) actualizarRecordatorio(Date.now() + intervaloRecordatorio);
        campana.focus({ preventScroll: true });
    });

    formulario.addEventListener('submit', async evento => {
        evento.preventDefault();
        if (!avisoActual || enAccion) return;
        enAccion = true;
        revision += 1;
        boton.disabled = true;
        error.hidden = true;
        try {
            const respuesta = await fetch(avisoActual.url_leer, {
                method: 'POST',
                headers: {
                    ...encabezados,
                    'X-CSRFToken': formulario.elements.csrfmiddlewaretoken.value,
                },
            });
            if (respuesta.status === 404) {
                mostrarAviso(await consultar(dialogo.dataset.pendientesUrl));
            } else {
                if (!respuesta.ok) throw new Error('No se pudo registrar la lectura.');
                mostrarAviso(await respuesta.json());
            }
            if (!avisoActual) modal.hide();
            else if (dialogo.classList.contains('show')) campos.titulo.focus();
        } catch {
            error.textContent = 'No se pudo confirmar la lectura. Intenta de nuevo o abre la bandeja desde la campana.';
            error.hidden = false;
        } finally {
            boton.disabled = false;
            enAccion = false;
            sondear();
        }
    });

    actualizarContador(conocidos.size);
    timer = window.setInterval(sondear, 15000);
    document.addEventListener('visibilitychange', sondear);
    window.addEventListener('focus', sondear);
    if (dialogo.dataset.autoinicio === 'true') {
        abrirModal().catch(() => {});
    }
})();
