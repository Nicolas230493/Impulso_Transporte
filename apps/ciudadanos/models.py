import datetime as dt
import uuid

from django.contrib.postgres.indexes import GinIndex, OpClass
from django.db import models
from django.db.models.functions import Concat, Upper

from apps.core.models import ModeloBase


class Ciudadano(ModeloBase):
    class TipoDocumento(models.TextChoices):
        DNI = "DNI", "DNI"
        LC = "LC", "Libreta cívica"
        LE = "LE", "Libreta de enrolamiento"
        PAS = "PAS", "Pasaporte"
        OTRO = "OTRO", "Otro"

    class Sexo(models.TextChoices):
        F = "F", "Femenino"
        M = "M", "Masculino"
        X = "X", "X"

    class GrupoSanguineo(models.TextChoices):
        A_POS = "A+", "A+"
        A_NEG = "A-", "A-"
        B_POS = "B+", "B+"
        B_NEG = "B-", "B-"
        AB_POS = "AB+", "AB+"
        AB_NEG = "AB-", "AB-"
        O_POS = "0+", "0+"
        O_NEG = "0-", "0-"

    class Donante(models.TextChoices):
        SI = "SI", "Sí"
        NO = "NO", "No"
        NO_INFORMA = "NO_INFORMA", "No informa"

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    tipo_documento = models.CharField(max_length=5, choices=TipoDocumento.choices, default=TipoDocumento.DNI)
    numero_documento = models.CharField(max_length=20)
    sexo = models.CharField(max_length=1, choices=Sexo.choices)
    apellido = models.CharField(max_length=100, db_index=True)
    nombre = models.CharField(max_length=100)
    fecha_nacimiento = models.DateField()
    nacionalidad = models.CharField(max_length=60, default="Argentina")
    telefono = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    domicilio_calle = models.CharField(max_length=120, blank=True)
    domicilio_numero = models.CharField(max_length=10, blank=True)
    domicilio_piso_depto = models.CharField(max_length=20, blank=True)
    localidad = models.CharField(max_length=80, default="La Banda")
    provincia = models.CharField(max_length=80, default="Santiago del Estero")
    codigo_postal = models.CharField(max_length=10, blank=True, default="4300")
    grupo_sanguineo = models.CharField(max_length=3, choices=GrupoSanguineo.choices, blank=True)
    donante_organos = models.CharField(max_length=10, choices=Donante.choices, default=Donante.NO_INFORMA)
    foto = models.ForeignKey("core.Archivo", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    observaciones = models.TextField(blank=True)

    class Meta:
        ordering = ["apellido", "nombre"]
        constraints = [
            models.UniqueConstraint(fields=["tipo_documento", "numero_documento"], name="ciudadano_documento_unico"),
        ]
        indexes = [
            GinIndex(OpClass(Upper(Concat("apellido", models.Value(" "), "nombre")), name="gin_trgm_ops"), name="ciudadano_nombre_trgm"),
        ]

    def __str__(self) -> str:
        return f"{self.apellido}, {self.nombre} ({self.tipo_documento} {self.numero_documento})"

    @property
    def nombre_completo(self) -> str:
        return f"{self.apellido}, {self.nombre}"

    def edad(self, a_fecha: dt.date | None = None) -> int:
        hoy = a_fecha or dt.date.today()
        n = self.fecha_nacimiento
        return hoy.year - n.year - ((hoy.month, hoy.day) < (n.month, n.day))

    @property
    def domicilio(self) -> str:
        partes = [f"{self.domicilio_calle} {self.domicilio_numero}".strip(), self.domicilio_piso_depto, self.localidad]
        return ", ".join(p for p in partes if p)
