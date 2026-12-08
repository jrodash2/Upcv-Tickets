from django import forms
from django.utils import timezone

from .models import AvisoCompra


class AvisoCompraForm(forms.ModelForm):
    class Meta:
        model = AvisoCompra
        fields = ('titulo', 'contenido', 'prioridad', 'fecha_publicacion', 'fecha_expiracion')
        widgets = {
            'titulo': forms.TextInput(attrs={'class': 'form-control'}),
            'contenido': forms.Textarea(attrs={'class': 'form-control', 'rows': 8}),
            'prioridad': forms.Select(attrs={'class': 'form-select'}),
            'fecha_publicacion': forms.DateTimeInput(
                format='%Y-%m-%dT%H:%M', attrs={'type': 'datetime-local', 'class': 'form-control'},
            ),
            'fecha_expiracion': forms.DateTimeInput(
                format='%Y-%m-%dT%H:%M', attrs={'type': 'datetime-local', 'class': 'form-control'},
            ),
        }
        labels = {'titulo': 'Título', 'fecha_publicacion': 'Fecha de publicación', 'fecha_expiracion': 'Fecha de expiración'}

    def __init__(self, *args, publicar=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.publicar = publicar

    def clean(self):
        datos = super().clean()
        publicacion = datos.get('fecha_publicacion')
        expiracion = datos.get('fecha_expiracion')
        if self.publicar and 'fecha_publicacion' in datos:
            ahora = timezone.now()
            if publicacion is not None and publicacion < ahora:
                self.add_error('fecha_publicacion', 'Usa una fecha futura o deja el campo vacío para publicar ahora.')
            elif publicacion is None:
                publicacion = datos['fecha_publicacion'] = ahora

        if expiracion and publicacion and expiracion <= publicacion:
            self.add_error('fecha_expiracion', 'La expiración debe ser posterior a la publicación.')
        return datos
