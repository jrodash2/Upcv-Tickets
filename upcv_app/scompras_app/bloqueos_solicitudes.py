from functools import wraps

from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.cache import add_never_cache_headers
from django.views.decorators.http import require_http_methods, require_POST

from .models import BloqueoSolicitudesCompra, UsuarioDepartamento
from .permissions import is_admin_group, is_in_group


class UsuariosHabilitadosForm(forms.ModelForm):
    class Meta:
        model = BloqueoSolicitudesCompra
        fields = ['usuarios_habilitados']
        widgets = {'usuarios_habilitados': forms.CheckboxSelectMultiple}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        usuario = get_user_model()
        asignaciones = UsuarioDepartamento.objects.select_related('departamento', 'seccion').order_by(
            'departamento__nombre', 'seccion__nombre', 'pk',
        )
        self.fields['usuarios_habilitados'].queryset = usuario.objects.filter(
            is_active=True, groups__name='scompras',
        ).prefetch_related(
            Prefetch('usuariodepartamento_set', queryset=asignaciones, to_attr='ubicaciones_compras'),
        ).order_by('first_name', 'last_name', usuario.USERNAME_FIELD)


class BloqueoSolicitudesCompraForm(UsuariosHabilitadosForm):
    class Meta(UsuariosHabilitadosForm.Meta):
        model = BloqueoSolicitudesCompra
        fields = ['fecha_inicio', 'fecha_fin', 'aviso', 'usuarios_habilitados']
        widgets = {
            **UsuariosHabilitadosForm.Meta.widgets,
            'fecha_inicio': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'fecha_fin': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}),
            'aviso': forms.Textarea(attrs={'rows': 3, 'class': 'form-control'}),
        }


def bloqueo_para(user):
    if is_in_group(user, 'scompras'):
        return BloqueoSolicitudesCompra.vigente(timezone.localdate(), usuario=user)
    return None


def proteger_solicitudes(*, solo_post=False):
    def decorador(vista):
        @wraps(vista)
        def protegida(request, *args, **kwargs):
            if not solo_post or request.method == 'POST':
                bloqueo = bloqueo_para(request.user)
                if bloqueo is not None:
                    respuesta = render(
                        request, 'scompras/bloqueo_solicitudes_aviso.html', {'bloqueo': bloqueo}, status=403,
                    )
                    add_never_cache_headers(respuesta)
                    return respuesta
            return vista(request, *args, **kwargs)
        return protegida
    return decorador


@login_required(login_url='scompras:signin')
@require_http_methods(['GET', 'POST'])
def configurar(request):
    if not is_admin_group(request.user):
        raise PermissionDenied
    form = BloqueoSolicitudesCompraForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        bloqueo = form.save(commit=False)
        bloqueo.creado_por = request.user
        with transaction.atomic():
            bloqueo.save()
            form.save_m2m()
        messages.success(request, 'Bloqueo de solicitudes guardado.')
        return redirect('scompras:bloqueos_solicitudes')

    pagina = Paginator(BloqueoSolicitudesCompra.objects.all(), 20).get_page(request.GET.get('page'))
    return render(request, 'scompras/bloqueo_solicitudes_config.html', {
        'form': form, 'pagina': pagina, 'hoy': timezone.localdate(),
    })


@login_required(login_url='scompras:signin')
@require_POST
def cancelar(request, pk):
    if not is_admin_group(request.user):
        raise PermissionDenied
    bloqueo = get_object_or_404(BloqueoSolicitudesCompra, pk=pk)
    bloqueo.cancelado = True
    bloqueo.save(update_fields=['cancelado'])
    messages.success(request, 'Bloqueo cancelado.')
    return redirect('scompras:bloqueos_solicitudes')


@login_required(login_url='scompras:signin')
@require_http_methods(['GET', 'POST'])
@transaction.atomic
def editar_excepciones(request, pk):
    if not is_admin_group(request.user):
        raise PermissionDenied

    bloqueos = BloqueoSolicitudesCompra.objects.filter(cancelado=False, fecha_fin__gte=timezone.localdate())
    if request.method == 'POST':
        bloqueos = bloqueos.select_for_update()
    bloqueo = get_object_or_404(bloqueos, pk=pk)
    form = UsuariosHabilitadosForm(request.POST if request.method == 'POST' else None, instance=bloqueo)
    if request.method == 'POST' and form.is_valid():
        bloqueo.usuarios_habilitados.set(form.cleaned_data["usuarios_habilitados"])
        messages.success(request, 'Usuarios habilitados actualizados.')
        return redirect('scompras:bloqueos_solicitudes')
    return render(request, 'scompras/bloqueo_solicitudes_excepciones.html', {'bloqueo': bloqueo, 'form': form})
