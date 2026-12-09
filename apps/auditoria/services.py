"""Registro de auditoría. Se escribe en la misma transacción que la operación (AUD-02)."""

import datetime as dt
import uuid
from decimal import Decimal

from django.db import models

from apps.core import contexto
from apps.core.policies import datos_sensibles

from .models import RegistroAuditoria

Accion = RegistroAuditoria.Accion


def _serializable(valor):
    if isinstance(valor, models.Model):
        return str(valor.pk)
    if isinstance(valor, (dt.date, dt.datetime, dt.time, Decimal, uuid.UUID)):
        return str(valor)
    if isinstance(valor, (list, tuple, set)):
        return [_serializable(v) for v in valor]
    if hasattr(valor, "name") and hasattr(valor, "url"):  # FieldFile
        return valor.name or None
    return valor


def instantanea(obj: models.Model, campos: list[str] | None = None) -> dict:
    """Valores actuales de los campos concretos del objeto (FK por id)."""
    datos = {}
    for campo in obj._meta.concrete_fields:
        if campos and campo.name not in campos:
            continue
        datos[campo.name] = _serializable(getattr(obj, campo.attname))
    return datos


def diferencias(antes: dict, despues: dict) -> dict:
    return {k: [antes.get(k), v] for k, v in despues.items() if antes.get(k) != v}


def registrar(
    accion: str,
    entidad: str,
    entidad_id="",
    descripcion: str = "",
    cambios: dict | None = None,
    usuario=None,
    *,
    ip: str | None = None,
) -> RegistroAuditoria:
    ctx = contexto.actual()
    usuario_id = None
    if usuario is not None and getattr(usuario, "is_authenticated", False):
        usuario_id = usuario.pk
    elif usuario is None:
        usuario_id = ctx.usuario_id
    return RegistroAuditoria.objects.create(
        usuario_id=usuario_id,
        ip=ip or ctx.ip,
        accion=accion,
        entidad=entidad,
        entidad_id=str(entidad_id or ""),
        descripcion=(descripcion or "")[:255],
        cambios=datos_sensibles.filtrar_cambios(entidad, {k: _serializable(v) for k, v in (cambios or {}).items()}),
        request_id=ctx.request_id,
    )


def registrar_sistema(accion: str, entidad: str, entidad_id="", descripcion: str = "", cambios=None):
    """Operación del sistema (comandos programados): usuario nulo."""
    ctx = contexto.actual()
    return RegistroAuditoria.objects.create(
        usuario=None,
        ip=None,
        accion=accion,
        entidad=entidad,
        entidad_id=str(entidad_id or ""),
        descripcion=descripcion[:255],
        cambios=datos_sensibles.filtrar_cambios(entidad, cambios or {}),
        request_id=ctx.request_id,
    )


def registrar_creacion(obj, entidad: str, descripcion: str, usuario=None):
    return registrar(
        Accion.CREAR, entidad, obj.pk, descripcion, {k: [None, v] for k, v in instantanea(obj).items() if v not in (None, "")}, usuario
    )


def registrar_modificacion(obj, entidad: str, antes: dict, descripcion: str, usuario=None):
    cambios = diferencias(antes, instantanea(obj))
    if not cambios:
        return None
    return registrar(Accion.MODIFICAR, entidad, obj.pk, descripcion, cambios, usuario)
