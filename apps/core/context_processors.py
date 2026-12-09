from . import permisos as _perm


class _Permisos:
    """Permite en templates: {% if perms_imp.tramite_ver %}."""

    def __init__(self, usuario):
        self._usuario = usuario
        self._cache: dict[str, bool] = {}

    def __getattr__(self, nombre: str) -> bool:
        if nombre.startswith("_"):
            raise AttributeError(nombre)
        codigo = nombre.replace("_", ".", 1)
        if codigo not in _perm.PERMISOS:
            return False
        if codigo not in self._cache:
            self._cache[codigo] = _perm.tiene(self._usuario, codigo)
        return self._cache[codigo]


def permisos(request):
    usuario = getattr(request, "user", None)
    lista = False
    if usuario is not None and usuario.is_authenticated:
        from apps.cuentas.otp import requiere_2fa

        lista = (usuario.is_verified() or not requiere_2fa(usuario)) and not usuario.debe_cambiar_password
    return {"perms_imp": _Permisos(usuario), "cuenta_lista": lista}
