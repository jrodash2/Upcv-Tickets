from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver

from .permissions import is_in_group

GRUPO_DESTINATARIO = 'scompras'
AVISOS_AL_INICIAR = 'scompras_avisos_al_iniciar'


@receiver(user_logged_in, dispatch_uid='scompras.avisos_al_iniciar')
def preparar_avisos_al_iniciar(sender, request, user, **kwargs):
    if request is not None and is_in_group(user, GRUPO_DESTINATARIO):
        request.session[AVISOS_AL_INICIAR] = True
