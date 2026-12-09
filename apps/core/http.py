"""Utilidades HTTP: respuestas JSON (§10.11), límite de peticiones (SEC-20), rangos de fechas."""

import datetime as dt
from functools import wraps

from django.core.cache import cache
from django.http import JsonResponse


def ok(data=None, status: int = 200) -> JsonResponse:
    return JsonResponse({"ok": True, "data": data if data is not None else {}}, status=status)


def error(codigo: str, mensaje: str, status: int = 400) -> JsonResponse:
    return JsonResponse({"ok": False, "error": {"codigo": codigo, "mensaje": mensaje}}, status=status)


def limite_peticiones(maximo: int = 60, ventana_seg: int = 60, clave: str = "general"):
    def decorador(vista):
        @wraps(vista)
        def envoltura(request, *args, **kwargs):
            quien = request.user.pk if request.user.is_authenticated else getattr(request, "ip_cliente", "anon")
            k = f"rl:{clave}:{quien}"
            cache.add(k, 0, ventana_seg)
            try:
                n = cache.incr(k)
            except ValueError:
                cache.set(k, 1, ventana_seg)
                n = 1
            if n > maximo:
                return error("LIMITE", "Demasiadas peticiones. Esperá un momento.", 429)
            return vista(request, *args, **kwargs)

        return envoltura

    return decorador


def fecha_param(valor: str | None, default: dt.date | None = None) -> dt.date | None:
    if not valor:
        return default
    for formato in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return dt.datetime.strptime(valor, formato).date()
        except ValueError:
            continue
    return default
