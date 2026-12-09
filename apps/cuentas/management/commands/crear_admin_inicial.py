"""SEC-24: crea el primer Administrador de forma interactiva. Sin contraseñas por defecto."""

import getpass
import sys

from django.contrib.auth import password_validation
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.auditoria.services import Accion, registrar_sistema
from apps.core.permisos import ADMINISTRADOR
from apps.cuentas.models import Usuario


class Command(BaseCommand):
    help = "Crea el Administrador inicial (interactivo). Debe configurar 2FA en el primer ingreso."

    def handle(self, *args, **opciones):
        if not sys.stdin.isatty():
            raise CommandError("Este comando es interactivo. Ejecutalo con una terminal (docker compose exec -it ...).")
        username = input("Usuario: ").strip()
        if not username or Usuario.objects.filter(username=username).exists():
            raise CommandError("Usuario vacío o existente.")
        nombre = input("Nombre: ").strip()
        apellido = input("Apellido: ").strip()
        email = input("Correo (opcional): ").strip() or None
        clave = getpass.getpass("Contraseña: ")
        if clave != getpass.getpass("Repetir contraseña: "):
            raise CommandError("Las contraseñas no coinciden.")
        usuario = Usuario(username=username, first_name=nombre, last_name=apellido, email=email)
        try:
            password_validation.validate_password(clave, usuario)
        except ValidationError as e:
            raise CommandError(" ".join(e.messages)) from e
        with transaction.atomic():
            usuario.set_password(clave)
            usuario.debe_cambiar_password = False
            usuario.save()
            usuario.groups.add(Group.objects.get(name=ADMINISTRADOR))
            registrar_sistema(Accion.CREAR, "usuario", usuario.pk, f"Administrador inicial {username} creado por comando")
        self.stdout.write(self.style.SUCCESS(f"Administrador '{username}' creado. Deberá configurar 2FA al ingresar."))
