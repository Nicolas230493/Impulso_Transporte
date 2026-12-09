import uuid

from django.conf import settings

from . import contexto, parametros
from .red import ip_cliente


class SaludMiddleware:
    """Responde /salud/ antes de la validación de Host: lo usan los healthchecks internos de Docker."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == "/salud/":
            from .views import salud

            return salud(request)
        return self.get_response(request)


class ContextoPeticionMiddleware:
    """Asigna request_id e IP real a la petición y al contexto (auditoría y logs)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.request_id = str(uuid.uuid4())
        request.ip_cliente = ip_cliente(request)
        token = contexto.establecer(contexto.Contexto(request_id=request.request_id, ip=request.ip_cliente))
        try:
            respuesta = self.get_response(request)
        finally:
            contexto.restablecer(token)
        respuesta["X-Request-ID"] = request.request_id
        return respuesta


class UsuarioContextoMiddleware:
    """Completa el usuario en el contexto y aplica la expiración por inactividad (SEC-06)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            contexto.actual().usuario_id = request.user.pk
            minutos = parametros.entero("SESION_INACTIVIDAD_MIN", 30) or 30
            request.session.set_expiry(minutos * 60)
        return self.get_response(request)


class CabecerasSeguridadMiddleware:
    """SEC-17: CSP sin unsafe-inline en scripts, Permissions-Policy y no-store en páginas privadas."""

    CSP = (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; "
        "form-action 'self'; frame-ancestors 'none'"
    )
    PERMISOS = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        respuesta = self.get_response(request)
        respuesta.setdefault("Content-Security-Policy", self.CSP)
        respuesta.setdefault("Permissions-Policy", self.PERMISOS)
        respuesta.setdefault("Referrer-Policy", settings.SECURE_REFERRER_POLICY)
        respuesta.setdefault("X-Content-Type-Options", "nosniff")
        if request.user.is_authenticated if hasattr(request, "user") else False:
            respuesta.setdefault("Cache-Control", "no-store")
        return respuesta


class ErroresNegocioMiddleware:
    """Convierte errores de negocio en mensajes (HTML) o en JSON §10.11 (API)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        from django.contrib import messages
        from django.core.exceptions import ValidationError
        from django.shortcuts import redirect
        from django.utils.http import url_has_allowed_host_and_scheme

        from .excepciones import ErrorNegocio
        from .http import error

        if isinstance(exception, ValidationError):
            exception = ErrorNegocio(" ".join(exception.messages), "VALIDACION")
        if not isinstance(exception, ErrorNegocio):
            return None
        if request.path.startswith("/api/") or request.headers.get("Accept", "").startswith("application/json"):
            return error(exception.codigo, exception.mensaje, exception.status)
        messages.error(request, exception.mensaje)
        destino = request.META.get("HTTP_REFERER") or "/"
        if not url_has_allowed_host_and_scheme(destino, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
            destino = "/"
        respuesta = redirect(destino)
        respuesta.status_code = 303
        return respuesta
