import ipaddress

from django.conf import settings


def _valida(ip: str | None) -> str | None:
    if not ip:
        return None
    try:
        return str(ipaddress.ip_address(ip.strip()))
    except ValueError:
        return None


def ip_cliente(request) -> str | None:
    """SEC-05: la IP real la fija Nginx en X-Real-IP. Nunca se usa X-Forwarded-For del cliente."""
    if getattr(settings, "CONFIAR_X_REAL_IP", False):
        ip = _valida(request.META.get("HTTP_X_REAL_IP"))
        if ip:
            return ip
    return _valida(request.META.get("REMOTE_ADDR"))
