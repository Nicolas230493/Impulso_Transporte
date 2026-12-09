"""Contexto de la petición en curso (request_id, IP, usuario) para auditoría y logs."""

from contextvars import ContextVar
from dataclasses import dataclass


@dataclass
class Contexto:
    request_id: str | None = None
    ip: str | None = None
    usuario_id: int | None = None


_contexto: ContextVar[Contexto | None] = ContextVar("impulso_contexto", default=None)


def actual() -> Contexto:
    """Contexto de la petición en curso; fuera de una petición (comandos) devuelve uno vacío."""
    ctx = _contexto.get()
    return ctx if ctx is not None else Contexto()


def establecer(ctx: Contexto):
    return _contexto.set(ctx)


def restablecer(token) -> None:
    _contexto.reset(token)
