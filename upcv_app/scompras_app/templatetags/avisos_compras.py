from django import template

from ..avisos_sesion import AVISOS_AL_INICIAR, GRUPO_DESTINATARIO
from ..models import AvisoCompra
from ..permissions import GRUPO_ADMIN

register = template.Library()


@register.simple_tag(takes_context=True)
def avisos_encabezado(context):
    request = context.get('request')
    if request is None or not request.user.is_authenticated or not request.user.is_active:
        return {}

    grupos = set(request.user.groups.filter(
        name__in=(GRUPO_ADMIN, GRUPO_DESTINATARIO)
    ).values_list('name', flat=True))
    encabezado = {
        'es_administrador': GRUPO_ADMIN in grupos,
        'es_destinatario': GRUPO_DESTINATARIO in grupos,
    }
    if encabezado['es_destinatario']:
        ids = list(AvisoCompra.objects.pendientes_para(request.user).order_by().values_list('pk', flat=True))
        inicio = request.session.pop(AVISOS_AL_INICIAR, False)
        encabezado.update(pendientes=len(ids), ids_pendientes=ids, mostrar_modal=inicio and bool(ids))
    return encabezado
