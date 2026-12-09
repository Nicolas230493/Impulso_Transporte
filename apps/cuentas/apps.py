from django.apps import AppConfig
from django.db.models.signals import post_migrate


class CuentasConfig(AppConfig):
    name = "apps.cuentas"
    label = "cuentas"
    verbose_name = "Cuentas"

    def ready(self) -> None:
        from . import senales  # noqa: F401
        from .roles import sincronizar_roles

        post_migrate.connect(sincronizar_roles, sender=self)
