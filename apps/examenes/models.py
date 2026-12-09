from django.conf import settings
from django.db import models

from apps.core.models import ModeloBase


class Examen(ModeloBase):
    class Tipo(models.TextChoices):
        PSICOFISICO = "PSICOFISICO", "Psicofísico"
        TEORICO = "TEORICO", "Teórico"
        PRACTICO = "PRACTICO", "Práctico"

    class Resultado(models.TextChoices):
        APROBADO = "APROBADO", "Aprobado"
        DESAPROBADO = "DESAPROBADO", "Desaprobado"
        AUSENTE = "AUSENTE", "Ausente"
        APTO = "APTO", "Apto"
        APTO_CON_RESTRICCIONES = "APTO_CON_RESTRICCIONES", "Apto con restricciones"
        NO_APTO = "NO_APTO", "No apto"

    RESULTADOS_POR_TIPO = {
        "PSICOFISICO": {"APTO", "APTO_CON_RESTRICCIONES", "NO_APTO", "AUSENTE"},
        "TEORICO": {"APROBADO", "DESAPROBADO", "AUSENTE"},
        "PRACTICO": {"APROBADO", "DESAPROBADO", "AUSENTE"},
    }
    APROBATORIOS = {"APROBADO", "APTO", "APTO_CON_RESTRICCIONES"}

    tramite = models.ForeignKey("tramites.Tramite", on_delete=models.PROTECT, related_name="examenes")
    tipo = models.CharField(max_length=12, choices=Tipo.choices)
    categoria = models.ForeignKey("catalogos.Categoria", null=True, blank=True, on_delete=models.PROTECT)
    intento = models.PositiveIntegerField()
    fecha = models.DateTimeField()
    evaluador = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="examenes_evaluados")
    resultado = models.CharField(max_length=25, choices=Resultado.choices)
    puntaje = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    restricciones = models.TextField(blank=True)  # sensible
    observaciones = models.TextField(blank=True)  # sensible en psicofísico
    turno = models.ForeignKey("turnos.Turno", null=True, blank=True, on_delete=models.PROTECT, related_name="examenes")
    anulado = models.BooleanField(default=False)
    motivo_anulacion = models.TextField(blank=True)
    anulado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["fecha", "id"]
        indexes = [models.Index(fields=["tramite", "tipo"]), models.Index(fields=["fecha"])]
        verbose_name = "examen"
        verbose_name_plural = "exámenes"

    def __str__(self) -> str:
        return f"{self.get_tipo_display()} #{self.intento} – {self.get_resultado_display()}"

    @property
    def aprobado(self) -> bool:
        return self.resultado in self.APROBATORIOS
