from django_otp import user_has_device
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.core.permisos import ROLES_CON_2FA_OBLIGATORIO, roles_de


def requiere_2fa(usuario) -> bool:
    from django.conf import settings

    if user_has_device(usuario, confirmed=True):
        return True
    if roles_de(usuario) & ROLES_CON_2FA_OBLIGATORIO:
        return True
    return bool(getattr(settings, "REQUIERE_2FA_OPERATIVOS", True))


def dispositivo_confirmado(usuario) -> TOTPDevice | None:
    return TOTPDevice.objects.filter(user=usuario, confirmed=True).first()
