from django.conf import settings
from django.db import models
from django.db.models import F, Q

from apps.core.models import ModeloBase


class Licencia(ModeloBase):
    class Estado(models.TextChoices):
        VIGENTE = "VIGENTE", "Vigente"
        REEMPLAZADA = "REEMPLAZADA", "Reemplazada"
        VENCIDA = "VENCIDA", "Vencida"
        ANULADA = "ANULADA", "Anulada"

    ciudadano = models.ForeignKey("ciudadanos.Ciudadano", on_delete=models.PROTECT, related_name="licencias")
    tramite = models.OneToOneField("tramites.Tramite", null=True, blank=True, on_delete=models.PROTECT, related_name="licencia_emitida")
    numero_oficial = models.CharField(max_length=50, unique=True)
    fecha_emision = models.DateField()
    fecha_vencimiento = models.DateField(db_index=True)
    restricciones = models.TextField(blank=True)  # sensible
    estado = models.CharField(max_length=12, choices=Estado.choices, default=Estado.VIGENTE, db_index=True)
    reemplaza_a = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="reemplazada_por")
    registrada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    carga_historica = models.BooleanField(default=False)
    respaldo = models.ForeignKey("core.Archivo", null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-fecha_emision", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["ciudadano"], condition=Q(estado="VIGENTE"), name="licencia_vigente_unica"),
            models.CheckConstraint(condition=Q(fecha_vencimiento__gt=F("fecha_emision")), name="licencia_vencimiento_posterior"),
        ]

    def __str__(self) -> str:
        return f"Licencia {self.numero_oficial}"

    @property
    def codigos_categorias(self) -> str:
        return ", ".join(self.categorias.values_list("categoria__codigo", flat=True))


class LicenciaCategoria(models.Model):
    licencia = models.ForeignKey(Licencia, on_delete=models.CASCADE, related_name="categorias")
    categoria = models.ForeignKey("catalogos.Categoria", on_delete=models.PROTECT)
    fecha_otorgamiento_original = models.DateField()

    class Meta:
        ordering = ["categoria__codigo"]
        constraints = [models.UniqueConstraint(fields=["licencia", "categoria"], name="licencia_categoria_unica")]


class Entrega(ModeloBase):
    licencia = models.OneToOneField(Licencia, on_delete=models.PROTECT, related_name="entrega")
    fecha = models.DateTimeField()
    receptor_es_titular = models.BooleanField(default=True)
    receptor_tipo_documento = models.CharField(max_length=5)
    receptor_numero_documento = models.CharField(max_length=20)
    receptor_nombre_completo = models.CharField(max_length=200, blank=True)
    autorizacion_archivo = models.ForeignKey("core.Archivo", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    entregado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    observaciones = models.TextField(blank=True)

    class Meta:
        ordering = ["-fecha"]
