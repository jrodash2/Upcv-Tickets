(() => {
    const dialogo = document.getElementById('compras-avisos-modal');
    if (!dialogo || !window.bootstrap?.Modal) return;

    const modal = bootstrap.Modal.getOrCreateInstance(dialogo);
    const formulario = dialogo.querySelector('form');
    const boton = formulario.querySelector('[type="submit"]');
    const contador = document.getElementById('compras-avisos-contador');
    const error = dialogo.querySelector('[data-aviso-error]');
    const campos = Object.fromEntries(
        Array.from(dialogo.querySelectorAll('[data-aviso]'), campo => [campo.dataset.aviso, campo])
    );
    const colores = {
        URGENTE: 'badge bg-danger',
        IMPORTANTE: 'badge bg-warning text-dark',
        INFORMATIVO: 'badge bg-info text-dark',
    };
    const encabezados = { Accept: 'application/json' };
    let avisoActual;

    async function consultarPendientes() {
        const respuesta = await fetch(dialogo.dataset.pendientesUrl, { headers: encabezados });
        if (!respuesta.ok) throw new Error('No se pudieron consultar los avisos.');
        return respuesta.json();
    }

    function actualizar({ aviso, pendientes }) {
        contador.textContent = pendientes;
        avisoActual = aviso;
        if (!aviso) return;

        campos.titulo.textContent = aviso.titulo;
        campos.contenido.textContent = aviso.contenido;
        campos.prioridad.textContent = aviso.prioridad;
        campos.prioridad.className = colores[aviso.nivel] || 'badge bg-secondary';
        campos.fecha_publicacion.textContent = aviso.fecha_publicacion;
        campos.autor.textContent = aviso.autor ? ` · Publicado por ${aviso.autor}` : '';
    }

    formulario.addEventListener('submit', async evento => {
        evento.preventDefault();
        if (!avisoActual || boton.disabled) return;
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
                actualizar(await consultarPendientes());
            } else {
                if (!respuesta.ok) throw new Error('No se pudo registrar la lectura.');
                actualizar(await respuesta.json());
            }
            if (!avisoActual) modal.hide();
        } catch {
            error.textContent = 'No se pudo actualizar la lectura. Intenta de nuevo o abre la bandeja de avisos.';
            error.hidden = false;
        } finally {
            boton.disabled = false;
        }
    });

    consultarPendientes().then(datos => {
        actualizar(datos);
        if (avisoActual) modal.show();
    }).catch(() => {
        // La campana sigue enlazando a la bandeja si la consulta inicial falla.
    });
})();
