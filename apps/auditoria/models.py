from django.conf import settings
from django.db import models


class RegistroAuditoria(models.Model):
    """§14.2. Append-only: sin UPDATE/DELETE para el usuario de la aplicación (AUD-01)."""

    class Accion(models.TextChoices):
        CREAR = "CREAR", "Crear"
        MODIFICAR = "MODIFICAR", "Modificar"
        CAMBIAR_ESTADO = "CAMBIAR_ESTADO", "Cambiar estado"
        ANULAR = "ANULAR", "Anular"
        VER_SENSIBLE = "VER_SENSIBLE", "Ver dato sensible"
        DESCARGAR = "DESCARGAR", "Descargar"
        EXPORTAR = "EXPORTAR", "Exportar"
        LOGIN = "LOGIN", "Inicio de sesión"
        LOGIN_FALLIDO = "LOGIN_FALLIDO", "Inicio de sesión fallido"
        LOGOUT = "LOGOUT", "Cierre de sesión"
        CONFIG = "CONFIG", "Configuración"

    fecha = models.DateTimeField(auto_now_add=True, db_index=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT)
    ip = models.GenericIPAddressField(null=True, blank=True)
    accion = models.CharField(max_length=20, choices=Accion.choices)
    entidad = models.CharField(max_length=50)
    entidad_id = models.CharField(max_length=64, blank=True)
    descripcion = models.CharField(max_length=255)
    cambios = models.JSONField(default=dict, blank=True)
    request_id = models.UUIDField(null=True, blank=True)

    class Meta:
        ordering = ["-fecha", "-id"]
        indexes = [
            models.Index(fields=["entidad", "entidad_id"]),
            models.Index(fields=["usuario", "fecha"]),
            models.Index(fields=["accion"]),
        ]
        verbose_name = "registro de auditoría"
        verbose_name_plural = "registros de auditoría"

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise RuntimeError("La auditoría es de solo inserción.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("La auditoría no se puede borrar.")

    def __str__(self) -> str:
        return f"{self.fecha:%d/%m/%Y %H:%M} {self.accion} {self.entidad}#{self.entidad_id}"
