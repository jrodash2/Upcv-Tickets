from django.apps import AppConfig

class scomprasAppConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'scompras_app'

    def ready(self):
        from . import avisos_sesion  # Registra el receptor de inicio de sesión.
