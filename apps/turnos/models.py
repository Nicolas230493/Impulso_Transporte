from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.core.models import ModeloBase


class Agenda(ModeloBase):
    class Tipo(models.TextChoices):
        ATENCION = "ATENCION", "Atención"
        PSICOFISICO = "PSICOFISICO", "Psicofísico"
        TEORICO = "TEORICO", "Teórico"
        PRACTICO = "PRACTICO", "Práctico"

    nombre = models.CharField(max_length=100)
    tipo = models.CharField(max_length=12, choices=Tipo.choices)
    dias_semana = ArrayField(models.PositiveSmallIntegerField(), help_text="0=lunes … 6=domingo")
    hora_desde = models.TimeField()
    hora_hasta = models.TimeField()
    duracion_min = models.PositiveIntegerField(default=15)
    cupo_por_franja = models.PositiveIntegerField(default=1)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["nombre"]
        constraints = [
            models.CheckConstraint(condition=models.Q(cupo_por_franja__gte=1), name="agenda_cupo_minimo"),
            models.CheckConstraint(condition=models.Q(duracion_min__gte=1), name="agenda_duracion_minima"),
            models.CheckConstraint(condition=models.Q(hora_hasta__gt=models.F("hora_desde")), name="agenda_horario_valido"),
        ]

    def __str__(self) -> str:
        return self.nombre


class FeriadoOCierre(ModeloBase):
    fecha = models.DateField(db_index=True)
    descripcion = models.CharField(max_length=150)
    agenda = models.ForeignKey(Agenda, null=True, blank=True, on_delete=models.PROTECT, help_text="Vacío = toda la oficina")

    class Meta:
        ordering = ["-fecha"]
        verbose_name = "feriado o cierre"
        verbose_name_plural = "feriados y cierres"

    def __str__(self) -> str:
        return f"{self.fecha:%d/%m/%Y} {self.descripcion}"


class Turno(ModeloBase):
    class Estado(models.TextChoices):
        RESERVADO = "RESERVADO", "Reservado"
        PRESENTE = "PRESENTE", "Presente"
        ATENDIDO = "ATENDIDO", "Atendido"
        AUSENTE = "AUSENTE", "Ausente"
        CANCELADO = "CANCELADO", "Cancelado"
        REPROGRAMADO = "REPROGRAMADO", "Reprogramado"

    OCUPAN_CUPO = ("RESERVADO", "PRESENTE", "ATENDIDO")

    agenda = models.ForeignKey(Agenda, on_delete=models.PROTECT, related_name="turnos")
    fecha = models.DateField()
    hora = models.TimeField()
    ciudadano = models.ForeignKey("ciudadanos.Ciudadano", on_delete=models.PROTECT, related_name="turnos")
    tramite = models.ForeignKey("tramites.Tramite", null=True, blank=True, on_delete=models.PROTECT, related_name="turnos")
    estado = models.CharField(max_length=12, choices=Estado.choices, default=Estado.RESERVADO)
    asignado_a = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    reprogramado_desde = models.OneToOneField("self", null=True, blank=True, on_delete=models.PROTECT, related_name="reprogramado_en")
    observaciones = models.TextField(blank=True)

    class Meta:
        ordering = ["fecha", "hora"]
        indexes = [models.Index(fields=["agenda", "fecha", "hora"]), models.Index(fields=["fecha", "estado"])]
        constraints = [
            models.UniqueConstraint(
                fields=["ciudadano", "agenda", "fecha"],
                condition=models.Q(estado="RESERVADO"),
                name="turno_reservado_unico_por_dia",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.agenda} {self.fecha:%d/%m/%Y} {self.hora:%H:%M} – {self.ciudadano.nombre_completo}"
