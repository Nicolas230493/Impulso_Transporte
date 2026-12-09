from django.shortcuts import redirect
from django_otp import user_has_device

from .otp import requiere_2fa

LIBRES = ("/login/", "/logout/", "/static/", "/salud/", "/cuenta/2fa/configurar/", "/cuenta/password/")


class SeguridadCuentaMiddleware:
    """Exige 2FA completado (SEC-02, TS-10) y cambio de contraseña en el primer ingreso (SEC-03)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        usuario = request.user
        ruta = request.path
        if not usuario.is_authenticated:
            return self.get_response(request)
        protegida = not ruta.startswith(LIBRES) or ruta.startswith("/cuenta/password/")
        if protegida and requiere_2fa(usuario) and not usuario.is_verified():
            destino = "/login/2fa/" if user_has_device(usuario, confirmed=True) else "/cuenta/2fa/configurar/"
            return self._bloquear(request, destino)
        if not ruta.startswith(LIBRES) and usuario.debe_cambiar_password:
            return self._bloquear(request, "/cuenta/password/")
        return self.get_response(request)

    @staticmethod
    def _bloquear(request, destino):
        if request.path.startswith("/api/") or request.method != "GET":
            from django.http import JsonResponse

            return JsonResponse(
                {"ok": False, "error": {"codigo": "SEGUNDO_FACTOR", "mensaje": "Completá la verificación de la cuenta."}},
                status=403,
            )
        return redirect(destino)
