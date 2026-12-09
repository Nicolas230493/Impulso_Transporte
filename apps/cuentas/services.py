"""Gestión de usuarios con las reglas P-04, P-05, P-07 y SEC-07."""

import secrets
import string

from django.contrib.auth.models import Group
from django.contrib.sessions.models import Session
from django.db import transaction
from django.utils import timezone
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.auditoria.services import Accion, instantanea, registrar
from apps.core import permisos
from apps.core.excepciones import ErrorNegocio

from .models import Usuario

CAMPOS_AUDITABLES = ["username", "email", "first_name", "last_name", "tipo_documento", "numero_documento", "is_active"]


def _admins_activos(excluir: Usuario | None = None):
    qs = Usuario.objects.filter(is_active=True, groups__name=permisos.ADMINISTRADOR)
    if excluir is not None:
        qs = qs.exclude(pk=excluir.pk)
    return qs.distinct()


def _validar_roles(actor: Usuario, objetivo: Usuario | None, roles_nuevos: set[str]) -> None:
    permisos.exigir(actor, "usuario.gestionar")
    desconocidos = roles_nuevos - set(permisos.ROLES)
    if desconocidos:
        raise ErrorNegocio(f"Roles inexistentes: {', '.join(sorted(desconocidos))}")
    roles_actuales = set(objetivo.roles) if objetivo else set()
    if objetivo is not None and objetivo.pk == actor.pk and roles_nuevos != roles_actuales:
        raise ErrorNegocio("No podés modificar tus propios roles. Lo hace otro Administrador.")  # P-04
    agrega_admin = permisos.ADMINISTRADOR in roles_nuevos and permisos.ADMINISTRADOR not in roles_actuales
    if agrega_admin and permisos.ADMINISTRADOR not in permisos.roles_de(actor):
        raise ErrorNegocio("Solo un Administrador puede asignar el rol Administrador.")  # P-04
    quita_admin = permisos.ADMINISTRADOR in roles_actuales and permisos.ADMINISTRADOR not in roles_nuevos
    if quita_admin and objetivo is not None and not _admins_activos(excluir=objetivo).exists():
        raise ErrorNegocio("Debe existir al menos un Administrador activo.")  # P-07


def contrasenia_temporal() -> str:
    alfabeto = string.ascii_letters + string.digits
    while True:
        clave = "".join(secrets.choice(alfabeto) for _ in range(14))
        if any(c.isdigit() for c in clave) and any(c.isalpha() for c in clave):
            return clave


@transaction.atomic
def crear_usuario(actor: Usuario, datos: dict, roles: set[str]) -> tuple[Usuario, str]:
    _validar_roles(actor, None, roles)
    clave = contrasenia_temporal()
    usuario = Usuario(**datos)
    usuario.email = usuario.email or None
    usuario.debe_cambiar_password = True
    usuario.set_password(clave)
    usuario.save()
    usuario.groups.set(Group.objects.filter(name__in=roles))
    registrar(
        Accion.CREAR,
        "usuario",
        usuario.pk,
        f"Alta de usuario {usuario.username}",
        {**{k: [None, v] for k, v in instantanea(usuario, CAMPOS_AUDITABLES).items()}, "roles": [[], sorted(roles)]},
        actor,
    )
    return usuario, clave


@transaction.atomic
def actualizar_usuario(actor: Usuario, usuario: Usuario, datos: dict, roles: set[str]) -> Usuario:
    usuario = Usuario.objects.select_for_update().get(pk=usuario.pk)
    _validar_roles(actor, usuario, roles)
    antes = instantanea(usuario, CAMPOS_AUDITABLES)
    roles_antes = sorted(usuario.roles)
    for campo, valor in datos.items():
        setattr(usuario, campo, valor)
    usuario.email = usuario.email or None
    if antes["is_active"] and not usuario.is_active:
        _validar_baja(actor, usuario)
    usuario.save()
    usuario.groups.set(Group.objects.filter(name__in=roles))
    cambios = {k: [antes[k], v] for k, v in instantanea(usuario, CAMPOS_AUDITABLES).items() if antes[k] != v}
    if roles_antes != sorted(roles):
        cambios["roles"] = [roles_antes, sorted(roles)]
    if cambios:
        registrar(Accion.MODIFICAR, "usuario", usuario.pk, f"Modificación de usuario {usuario.username}", cambios, actor)
    if not usuario.is_active:
        cerrar_sesiones(usuario)
    return usuario


def _validar_baja(actor: Usuario, usuario: Usuario) -> None:
    if usuario.pk == actor.pk:
        raise ErrorNegocio("No podés desactivar tu propio usuario.")
    if permisos.ADMINISTRADOR in usuario.roles and not _admins_activos(excluir=usuario).exists():
        raise ErrorNegocio("Debe existir al menos un Administrador activo.")  # P-07


@transaction.atomic
def desactivar(actor: Usuario, usuario: Usuario) -> None:
    permisos.exigir(actor, "usuario.gestionar")
    usuario = Usuario.objects.select_for_update().get(pk=usuario.pk)
    _validar_baja(actor, usuario)
    usuario.is_active = False
    usuario.save(update_fields=["is_active"])
    cerrar_sesiones(usuario)
    registrar(Accion.MODIFICAR, "usuario", usuario.pk, f"Baja de usuario {usuario.username}", {"is_active": [True, False]}, actor)


@transaction.atomic
def restablecer_password(actor: Usuario, usuario: Usuario) -> str:
    permisos.exigir(actor, "usuario.gestionar")
    if usuario.pk == actor.pk:
        raise ErrorNegocio("Para tu propia cuenta usá 'Cambiar contraseña'.")
    clave = contrasenia_temporal()
    usuario.set_password(clave)
    usuario.debe_cambiar_password = True
    usuario.save(update_fields=["password", "debe_cambiar_password"])
    cerrar_sesiones(usuario)
    registrar(Accion.MODIFICAR, "usuario", usuario.pk, f"Restablecimiento de contraseña de {usuario.username}", {}, actor)
    return clave


@transaction.atomic
def restablecer_2fa(actor: Usuario, usuario: Usuario) -> None:
    permisos.exigir(actor, "usuario.gestionar")
    TOTPDevice.objects.filter(user=usuario).delete()
    cerrar_sesiones(usuario)
    registrar(Accion.CONFIG, "usuario", usuario.pk, f"Restablecimiento de 2FA de {usuario.username}", {}, actor)


@transaction.atomic
def cambiar_password_propia(usuario: Usuario, nueva: str) -> None:
    usuario.set_password(nueva)
    usuario.debe_cambiar_password = False
    usuario.ultimo_cambio_password = timezone.now()
    usuario.save(update_fields=["password", "debe_cambiar_password", "ultimo_cambio_password"])
    registrar(Accion.MODIFICAR, "usuario", usuario.pk, "Cambio de contraseña", {}, usuario)


def cerrar_sesiones(usuario: Usuario, excepto: str | None = None) -> int:
    """SEC-07: elimina las sesiones activas del usuario."""
    borradas = 0
    for sesion in Session.objects.filter(expire_date__gt=timezone.now()).iterator():
        if sesion.session_key == excepto:
            continue
        if str(sesion.get_decoded().get("_auth_user_id")) == str(usuario.pk):
            sesion.delete()
            borradas += 1
    return borradas
