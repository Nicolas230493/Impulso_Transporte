from django.conf import settings
from django.db import models


class ModeloBase(models.Model):
    """Campos de trazabilidad comunes a todos los modelos de negocio (§6.1)."""

    creado_en = models.DateTimeField(auto_now_add=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    modificado_en = models.DateTimeField(auto_now=True)
    modificado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        abstract = True


class Parametro(models.Model):
    clave = models.CharField(max_length=60, unique=True)
    valor = models.CharField(max_length=200, blank=True)
    descripcion = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["clave"]
        verbose_name = "parámetro"
        verbose_name_plural = "parámetros"

    def __str__(self) -> str:
        return f"{self.clave} = {self.valor}"


class Numerador(models.Model):
    clave = models.CharField(max_length=10)
    anio = models.PositiveIntegerField()
    ultimo = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["clave", "anio"], name="numerador_clave_anio_unico")]


class Archivo(models.Model):
    """Archivo privado. Se sirve solo por /archivos/<uuid>/ tras validar la política de objeto."""

    class Propietario(models.TextChoices):
        DOCUMENTO = "documento", "Documento de trámite"
        PAGO = "pago", "Comprobante de pago"
        ENTREGA = "entrega", "Autorización de entrega"
        FOTO = "foto", "Foto de ciudadano"
        LICENCIA = "licencia", "Respaldo de licencia"

    uuid = models.UUIDField(unique=True, editable=False)
    archivo = models.FileField(max_length=255)
    nombre_original = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=100)
    tamanio_bytes = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    es_sensible = models.BooleanField(default=False)
    propietario_tipo = models.CharField(max_length=20, choices=Propietario.choices)
    propietario_id = models.BigIntegerField(null=True)
    subido_en = models.DateTimeField(auto_now_add=True)
    subido_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        indexes = [models.Index(fields=["propietario_tipo", "propietario_id"])]

    def __str__(self) -> str:
        return self.nombre_original
