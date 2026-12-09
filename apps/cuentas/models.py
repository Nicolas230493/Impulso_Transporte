from django.contrib.auth.models import AbstractUser
from django.db import models

from apps.core.permisos import PERMISOS, codename


class Usuario(AbstractUser):
    email = models.EmailField("correo electrónico", unique=True, null=True, blank=True)
    first_name = models.CharField("nombre", max_length=150)
    last_name = models.CharField("apellido", max_length=150)
    tipo_documento = models.CharField(max_length=10, blank=True)
    numero_documento = models.CharField(max_length=20, blank=True)
    debe_cambiar_password = models.BooleanField(default=True)
    ultimo_cambio_password = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["last_name", "first_name"]
        verbose_name = "usuario"
        verbose_name_plural = "usuarios"

    def __str__(self) -> str:
        return self.get_full_name() or self.username

    def save(self, *args, **kwargs):
        # El correo es único pero opcional: vacío se guarda como NULL.
        self.email = self.email or None
        super().save(*args, **kwargs)

    @property
    def roles(self) -> list[str]:
        return list(self.groups.values_list("name", flat=True))


class Permisos(models.Model):
    """Modelo sin tabla que solo aloja los permisos por código del sistema (§5.2)."""

    class Meta:
        managed = False
        default_permissions = ()
        permissions = [(codename(c), d) for c, d in PERMISOS.items()]
