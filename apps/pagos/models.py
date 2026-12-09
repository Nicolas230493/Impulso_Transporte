from django.conf import settings
from django.db import models

from apps.core.models import ModeloBase


class Pago(ModeloBase):
    class Medio(models.TextChoices):
        CAJA_MUNICIPAL = "CAJA_MUNICIPAL", "Caja municipal"
        TRANSFERENCIA = "TRANSFERENCIA", "Transferencia"
        OTRO = "OTRO", "Otro"

    class Estado(models.TextChoices):
        REGISTRADO = "REGISTRADO", "Registrado"
        ANULADO = "ANULADO", "Anulado"

    tramite = models.ForeignKey("tramites.Tramite", on_delete=models.PROTECT, related_name="pagos")
    arancel = models.ForeignKey("catalogos.Arancel", on_delete=models.PROTECT)
    concepto = models.CharField(max_length=150)
    monto = models.DecimalField(max_digits=12, decimal_places=2)
    fecha_pago = models.DateField(db_index=True)
    medio = models.CharField(max_length=15, choices=Medio.choices)
    numero_comprobante = models.CharField(max_length=50)
    comprobante_archivo = models.ForeignKey("core.Archivo", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.REGISTRADO)
    motivo_anulacion = models.TextField(blank=True)
    anulado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    anulado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-fecha_pago", "-id"]
        constraints = [
            # RN-PAG-02
            models.UniqueConstraint(
                fields=["medio", "numero_comprobante"],
                condition=models.Q(estado="REGISTRADO"),
                name="pago_comprobante_unico_por_medio",
            ),
            models.CheckConstraint(condition=models.Q(monto__gt=0), name="pago_monto_positivo"),
        ]

    def __str__(self) -> str:
        return f"{self.concepto} {self.monto} ({self.numero_comprobante})"
