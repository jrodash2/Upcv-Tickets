# Avisos y Comunicados de Compras

El grupo **Administrador** administra avisos y consulta su seguimiento desde **Avisos** en el menú lateral de Compras. La campana del encabezado y la bandeja son para miembros activos del grupo **scompras**. Los privilegios de staff o superusuario por sí solos no conceden acceso al sistema de avisos.

## Publicación y lectura

- **Guardar borrador** conserva el aviso para edición. **Publicar aviso** publica de inmediato si la fecha de publicación está vacía, o programa el aviso si se indica una fecha futura. La expiración es opcional y debe ser posterior a la publicación. Django interpreta las fechas en la zona horaria configurada.
- La bandeja y el modal incluyen avisos publicados y activos desde su fecha de publicación hasta el instante de expiración. Las consultas determinan la vigencia sin tareas programadas. Primero aparecen los urgentes, después los importantes y finalmente los informativos. Dentro de cada prioridad aparecen primero los publicados más recientemente.
- El inicio de sesión existente emite la señal `user_logged_in`. Compras usa una marca de sesión para abrir el modal Bootstrap en la primera página con un encabezado de Compras. Si se cierra, el aviso queda pendiente y puede consultarse desde la campana o aparecer de nuevo en el siguiente inicio de sesión. Una petición GET nunca crea una lectura.
- Mientras la pestaña de Compras está visible, la campana consulta el resumen cada 15 segundos y también al volver a la pestaña. Un aviso que entra en vigencia genera una notificación dentro de la página con acceso al modal.
- **Marcar como leído** hace un POST con CSRF. El servidor verifica la vigencia y registra una fila por aviso y usuario autenticado. En el modal, la respuesta actualiza el contador y carga el siguiente aviso. La bandeja también admite el POST de un formulario normal.
- **Seguimiento de Lectura** calcula sus cifras sobre los miembros activos actuales de `scompras`. Las lecturas de personas que dejaron de pertenecer a ese conjunto se pueden consultar por separado. Para corregir un aviso publicado, crea un borrador a partir del aviso y publícalo como nuevo comunicado. Conserva o archiva el original según corresponda.

## Archivos de la implementación

Todas las rutas, vistas, plantillas y activos nuevos están dentro de `upcv_app/scompras_app`.

| Archivo o directorio | Función |
| --- | --- |
| `models.py` | Modelos `AvisoCompra` y `AvisoCompraLectura` y consultas de vigencia, orden y lectura. |
| `migrations/0030_avisos_compra.py` | Crea las dos tablas, el índice de vigencia y la restricción única de lectura. Depende de `0029_auditoriasolicitudcompra` y del modelo de usuario configurado. |
| `avisos.py`, `avisos_forms.py`, `urls.py` | Permisos, vistas HTML y JSON, formulario, rutas y cambios transaccionales. |
| `apps.py`, `avisos_sesion.py`, `templatetags/avisos_compras.py` | Señal de inicio de sesión e integración con el encabezado. |
| `templates/scompras/avisos/`, `static/scompras/avisos/modal.js` | Panel, editor, detalle, seguimiento, bandeja, campana y modal. |
| `templates/scompras/base.html`, `basecatalogo.html`, `base_home.html` | Incorporan los componentes de avisos en los encabezados y menús existentes. |
| `templates/scompras/sin_seccion.html` | Atiende la rama existente del dashboard para destinatarios sin sección asignada. |
| `test_avisos.py` | Pruebas de los flujos administrativos y de lectura. |

## Rutas

| Método | Ruta desde el prefijo habitual `/scompras/` | Función |
| --- | --- | --- |
| GET | `avisos/` | Bandeja del destinatario. |
| GET | `avisos/pendientes/` | Contador y primer aviso pendiente en JSON. Con `?resumen=1` devuelve los identificadores, títulos y prioridades para actualizar las notificaciones. |
| POST | `avisos/<pk>/leer/` | Confirma la lectura individual. |
| GET | `avisos/administracion/` | Panel, estadísticas, búsqueda, filtros, orden y paginación. |
| GET, POST | `avisos/administracion/nuevo/` | Crea un borrador o publica. |
| GET | `avisos/administracion/<pk>/` | Detalle administrativo. |
| GET, POST | `avisos/administracion/<pk>/editar/` | Edita o publica un borrador. |
| POST | `avisos/administracion/<pk>/accion/` | Archiva, activa, desactiva o crea un borrador nuevo a partir de otro aviso. |
| GET | `avisos/administracion/<pk>/lecturas/` | Seguimiento de Lectura. |

## Despliegue en IIS

1. En desarrollo ya se generó `0030_avisos_compra.py`. Valida los comandos de abajo con la configuración habitual de la aplicación en una base de ensayo que esté al día hasta `0029_auditoriasolicitudcompra`. En ese punto, el plan de Compras debe mostrar únicamente las operaciones de creación de `0030`. Si aparecen migraciones históricas de Compras o Tickets pendientes, revisa el estado de la base antes del despliegue. El repositorio tiene defectos previos en esos historiales cuando se ejecutan desde una base vacía.
2. Respalda la base de producción y los archivos del sitio. En la ventana de actualización, detén el grupo de aplicaciones de IIS de Compras y actualiza la carpeta completa `upcv_app/scompras_app/` junto al `manage.py` del servidor. Conserva la estructura de carpetas de migraciones, plantillas y archivos estáticos. La entrega no requiere actualizar archivos globales como `settings.py`, el `urls.py` raíz, WSGI, `web.config` o `requirements.txt`. No necesita `gestion_empleados`, Redis, Celery ni WebSockets. El sitio debe servir su Bootstrap existente.
3. Desde PowerShell, abre el directorio que contiene `manage.py` y activa el mismo entorno virtual que usa IIS. Con los ajustes habituales del sitio ejecuta lo siguiente.

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py showmigrations scompras_app
python manage.py migrate --plan
```

El `makemigrations --check --dry-run` comprueba coherencia. No generes migraciones en IIS. Si el chequeo global detecta diferencias de otras aplicaciones, revísalas por separado. Confirma que la base de Compras tiene `0029` aplicada y examina el plan específico.

```powershell
python manage.py migrate scompras_app 0030 --plan
python manage.py migrate scompras_app 0030 --noinput
python manage.py collectstatic --noinput
python manage.py showmigrations scompras_app
python manage.py check
```

Si Compras usa un alias distinto de `default` en el servidor, añade `--database <alias>` a los comandos `showmigrations` y `migrate` para usar el alias que ya contiene las tablas de Compras. `collectstatic` recopila `scompras/avisos/modal.js` y `scompras/avisos/avisos.css` y `scompras/avisos/panel.css` en el directorio de archivos estáticos habitual del sitio.

4. Inicia el grupo de aplicaciones. Comprueba con cuentas de ensayo de los grupos `Administrador` y `scompras` el acceso al panel y al formulario. Publica un aviso de prueba en ensayo. Comprueba que el modal se abra al ingresar como destinatario, que el contador baje al confirmar y que la lectura aparezca en el seguimiento.

## Validación de desarrollo

- La migración `0030` se generó con el historial habilitado. La configuración aislada de Compras pasa `check` y `makemigrations --check --dry-run`. Se verificaron el plan y el SQL, y se ejecutaron las operaciones reales de `0030` en PostgreSQL local, donde se comprobaron el índice y la restricción única.
- Las pruebas funcionales aisladas de Compras usan una base PostgreSQL desechable creada a partir de los modelos actuales. Pasan las 14 pruebas de avisos. La suite aislada ejecuta 55 pruebas, de las cuales pasan 53. Los dos fallos de mensajes de reversión de transferencias ya estaban documentados.
- La prueba en Chromium verificó el inicio de sesión y su redirección, el orden del modal, el registro por AJAX, el contador, cerrar y volver a ingresar, la bandeja, la publicación y el seguimiento. También se verificó la recepción de un aviso en una pestaña ya abierta y el panel compacto a 1366 × 768 y 390 × 844.
- La comprobación del proyecto completo mantiene el aviso previo de namespace duplicado `empleados` (`urls.W005`). Las verificaciones se realizaron en Linux con PostgreSQL local. La comprobación del grupo de aplicaciones de IIS corresponde al entorno de ensayo de Windows.
