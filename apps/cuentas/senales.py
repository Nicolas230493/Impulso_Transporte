from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from apps.auditoria.services import Accion, registrar
from apps.core.red import ip_cliente


@receiver(user_logged_in)
def al_iniciar(sender, request, user, **kwargs):
    registrar(Accion.LOGIN, "usuario", user.pk, "Inicio de sesión", usuario=user, ip=ip_cliente(request))


@receiver(user_logged_out)
def al_salir(sender, request, user, **kwargs):
    if user is not None:
        registrar(Accion.LOGOUT, "usuario", user.pk, "Cierre de sesión", usuario=user, ip=ip_cliente(request))


@receiver(user_login_failed)
def al_fallar(sender, credentials, request=None, **kwargs):
    nombre = str((credentials or {}).get("username", ""))[:150]
    registrar(
        Accion.LOGIN_FALLIDO,
        "usuario",
        "",
        f"Intento fallido para '{nombre}'",
        ip=ip_cliente(request) if request is not None else None,
    )
