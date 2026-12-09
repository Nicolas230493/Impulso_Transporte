"""Roles del sistema (P-05): se sincronizan tras cada migrate y no se editan desde la interfaz."""

from apps.core.permisos import ROLES, codename


def sincronizar_roles(sender=None, **kwargs) -> None:
    from django.contrib.auth.models import Group, Permission
    from django.contrib.contenttypes.models import ContentType

    from .models import Permisos

    ct = ContentType.objects.get_for_model(Permisos, for_concrete_model=False)
    for nombre, codigos in ROLES.items():
        grupo, _ = Group.objects.get_or_create(name=nombre)
        perms = list(Permission.objects.filter(content_type=ct, codename__in=[codename(c) for c in codigos]))
        grupo.permissions.set(perms)
