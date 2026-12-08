from functools import wraps

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, OuterRef, Q, Subquery
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .avisos_forms import AvisoCompraForm
from .avisos_sesion import GRUPO_DESTINATARIO
from .models import AvisoCompra, AvisoCompraLectura
from .permissions import GRUPO_ADMIN, is_in_group


def acceso_avisos(grupo):
    def decorator(view):
        @never_cache
        @login_required(login_url='scompras:signin')
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if not request.user.is_active or not is_in_group(request.user, grupo):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return wrapped
    return decorator


def pagina(request, queryset):
    return Paginator(queryset, 20).get_page(request.GET.get('page'))


def autor(aviso):
    usuario = aviso.publicado_por
    if usuario is not None:
        return usuario.get_full_name() or usuario.get_username()
    return ''


@acceso_avisos(GRUPO_ADMIN)
@require_GET
def panel(request):
    avisos = AvisoCompra.objects.all()
    resumen = avisos.aggregate(
        total=Count('pk'),
        borradores=Count('pk', filter=Q(estado=AvisoCompra.Estado.BORRADOR)),
        archivados=Count('pk', filter=Q(estado=AvisoCompra.Estado.ARCHIVADO)),
    )
    resumen['vigentes'] = avisos.vigentes().count()
    busqueda = request.GET.get('q', '').strip()[:200]
    estado = request.GET.get('estado', '')
    prioridad = request.GET.get('prioridad', '')
    orden = request.GET.get('orden', 'recientes')
    if busqueda:
        avisos = avisos.filter(Q(titulo__icontains=busqueda) | Q(contenido__icontains=busqueda))
    if estado in AvisoCompra.Estado.values:
        avisos = avisos.filter(estado=estado)
    if prioridad in AvisoCompra.Prioridad.values:
        avisos = avisos.filter(prioridad=prioridad)
    if orden == 'prioridad':
        avisos = avisos.por_prioridad()
    elif orden == 'titulo':
        avisos = avisos.order_by('titulo', 'pk')
    elif orden == 'antiguos':
        avisos = avisos.order_by('fecha_creacion', 'pk')
    else:
        avisos = avisos.order_by('-fecha_creacion', '-pk')

    avisos = avisos.select_related('publicado_por').annotate(total_lecturas=Count('lecturas'))
    return render(request, 'scompras/avisos/panel.html', {
        'resumen': resumen, 'pagina': pagina(request, avisos), 'busqueda': busqueda,
        'estado': estado, 'prioridad': prioridad, 'orden': orden,
        'estados': AvisoCompra.Estado.choices, 'prioridades': AvisoCompra.Prioridad.choices,
    })


@acceso_avisos(GRUPO_ADMIN)
@require_http_methods(['GET', 'POST'])
@csrf_protect
@transaction.atomic
def editor(request, pk=None):
    aviso = None
    if pk is not None:
        avisos = AvisoCompra.objects.all()
        if request.method == 'POST':
            avisos = avisos.select_for_update()
        aviso = get_object_or_404(avisos, pk=pk, estado=AvisoCompra.Estado.BORRADOR)

    if request.method == 'POST':
        accion = request.POST.get('accion')
        if accion not in ('borrador', 'publicar'):
            return HttpResponseBadRequest('Acción inválida.')
        publicar = accion == 'publicar'
        formulario = AvisoCompraForm(request.POST, instance=aviso, publicar=publicar)
        if formulario.is_valid():
            aviso = formulario.save(commit=False)
            if publicar:
                aviso.estado = AvisoCompra.Estado.PUBLICADO
                aviso.publicado_por = request.user
            aviso.save()
            if publicar:
                mensaje = 'Publicación programada.' if aviso.fecha_publicacion > timezone.now() else 'Aviso publicado.'
            else:
                mensaje = 'Borrador guardado.'
            messages.success(request, mensaje)
            return redirect('scompras:avisos_detalle_admin', pk=aviso.pk)
    else:
        formulario = AvisoCompraForm(instance=aviso)

    return render(request, 'scompras/avisos/editor.html', {'formulario': formulario, 'aviso': aviso})


@acceso_avisos(GRUPO_ADMIN)
@require_GET
def detalle_admin(request, pk):
    aviso = get_object_or_404(AvisoCompra.objects.select_related('publicado_por'), pk=pk)
    return render(request, 'scompras/avisos/detalle.html', {'aviso': aviso, 'autor': autor(aviso)})


@acceso_avisos(GRUPO_ADMIN)
@require_POST
@csrf_protect
@transaction.atomic
def accion_admin(request, pk):
    aviso = get_object_or_404(AvisoCompra.objects.select_for_update(), pk=pk)
    accion = request.POST.get('accion')
    if accion == 'copiar' and aviso.estado != AvisoCompra.Estado.BORRADOR:
        copia = AvisoCompra.objects.create(titulo=aviso.titulo, contenido=aviso.contenido, prioridad=aviso.prioridad)
        messages.success(request, 'Se creó un borrador nuevo a partir del aviso.')
        return redirect('scompras:avisos_editar', pk=copia.pk)
    if accion == 'archivar' and aviso.estado != AvisoCompra.Estado.ARCHIVADO:
        aviso.estado = AvisoCompra.Estado.ARCHIVADO
        aviso.activo = False
        aviso.save(update_fields=['estado', 'activo'])
        messages.success(request, 'Aviso archivado.')
    elif accion in ('activar', 'desactivar') and aviso.estado == AvisoCompra.Estado.PUBLICADO:
        aviso.activo = accion == 'activar'
        aviso.save(update_fields=['activo'])
        messages.success(request, 'Aviso activado.' if aviso.activo else 'Aviso desactivado.')
    else:
        return HttpResponseBadRequest('Acción no disponible para este aviso.')
    return redirect('scompras:avisos_detalle_admin', pk=pk)


@acceso_avisos(GRUPO_ADMIN)
@require_GET
def lecturas(request, pk):
    aviso = get_object_or_404(AvisoCompra, pk=pk)
    registros = aviso.lecturas.all()
    usuarios = get_user_model().objects.filter(is_active=True, groups__name=GRUPO_DESTINATARIO)
    usuarios = usuarios.annotate(fecha_lectura=Subquery(
        registros.filter(usuario_id=OuterRef('pk')).values('fecha_lectura')[:1]
    )).order_by('first_name', 'last_name', 'username', 'pk')
    resumen = usuarios.aggregate(total=Count('pk'), leidos=Count('fecha_lectura'))
    total, leidos = resumen['total'], resumen['leidos']
    otras_lecturas = registros.exclude(usuario_id__in=usuarios.values('pk'))
    historicas = otras_lecturas.count()
    ver_historicas = request.GET.get('historicas') == '1' and historicas > 0
    if ver_historicas:
        usuarios = get_user_model().objects.filter(pk__in=otras_lecturas.values('usuario_id')).annotate(
            fecha_lectura=Subquery(registros.filter(usuario_id=OuterRef('pk')).values('fecha_lectura')[:1])
        ).order_by('first_name', 'last_name', 'username', 'pk')
    return render(request, 'scompras/avisos/lecturas.html', {
        'aviso': aviso, 'pagina': pagina(request, usuarios), 'total': total,
        'leidos': leidos, 'pendientes': total - leidos,
        'porcentaje': round(leidos * 100 / total, 1) if total else 0,
        'historicas': historicas, 'ver_historicas': ver_historicas,
    })


@acceso_avisos(GRUPO_DESTINATARIO)
@require_GET
def bandeja(request):
    avisos = AvisoCompra.objects.vigentes().con_lectura(request.user).por_prioridad().select_related('publicado_por')
    return render(request, 'scompras/avisos/bandeja.html', {'pagina': pagina(request, avisos)})


def estado_pendientes(usuario):
    pendientes = AvisoCompra.objects.pendientes_para(usuario)
    siguiente = pendientes.por_prioridad().select_related('publicado_por').first()
    return {
        'pendientes': pendientes.count() if siguiente else 0,
        'aviso': {
            'titulo': siguiente.titulo, 'contenido': siguiente.contenido,
            'prioridad': siguiente.get_prioridad_display(), 'nivel': siguiente.prioridad,
            'fecha_publicacion': date_format(timezone.localtime(siguiente.fecha_publicacion), 'DATETIME_FORMAT'),
            'autor': autor(siguiente),
            'url_leer': reverse('scompras:avisos_leer', args=[siguiente.pk]),
        } if siguiente else None,
    }


@acceso_avisos(GRUPO_DESTINATARIO)
@require_GET
def pendientes(request):
    if request.GET.get('resumen') == '1':
        avisos = AvisoCompra.objects.pendientes_para(request.user).por_prioridad()
        return JsonResponse({'avisos': list(avisos.values('id', 'titulo', 'prioridad'))})
    return JsonResponse(estado_pendientes(request.user))


@acceso_avisos(GRUPO_DESTINATARIO)
@require_POST
@csrf_protect
def leer(request, pk):
    with transaction.atomic():
        aviso = get_object_or_404(AvisoCompra.objects.vigentes().select_for_update(), pk=pk)
        AvisoCompraLectura.objects.get_or_create(aviso=aviso, usuario=request.user)

    if request.headers.get('Accept') == 'application/json':
        return JsonResponse(estado_pendientes(request.user))
    return redirect('scompras:avisos_bandeja')
