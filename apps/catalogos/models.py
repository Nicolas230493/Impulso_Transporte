import datetime as dt

from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import ModeloBase


class TipoTramite(ModeloBase):
    codigo = models.CharField(max_length=30, unique=True)
    nombre = models.CharField(max_length=100)
    descripcion = models.TextField(blank=True)
    requiere_psicofisico = models.BooleanField(default=False)
    requiere_teorico = models.BooleanField(default=False)
    requiere_practico = models.BooleanField(default=False)
    requiere_licencia_previa = models.BooleanField(default=False)
    requiere_categorias = models.BooleanField(default=True)
    genera_licencia = models.BooleanField(default=True)
    es_ampliacion = models.BooleanField(default=False, help_text="Las categorías solicitadas no pueden estar ya otorgadas (RN-TRA-06).")
    dias_vencimiento_tramite = models.PositiveIntegerField(null=True, blank=True)
    activo = models.BooleanField(default=True)
    orden = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["orden", "nombre"]
        verbose_name = "tipo de trámite"
        verbose_name_plural = "tipos de trámite"

    def __str__(self) -> str:
        return self.nombre

    @property
    def requiere_examenes(self) -> bool:
        return self.requiere_psicofisico or self.requiere_teorico or self.requiere_practico


class Requisito(ModeloBase):
    codigo = models.CharField(max_length=30, unique=True)
    nombre = models.CharField(max_length=150)
    descripcion = models.TextField(blank=True)
    requiere_archivo = models.BooleanField(default=True)
    es_sensible = models.BooleanField(default=False)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["nombre"]

    def __str__(self) -> str:
        return self.nombre


class TipoTramiteRequisito(models.Model):
    tipo_tramite = models.ForeignKey(TipoTramite, on_delete=models.CASCADE, related_name="requisitos")
    requisito = models.ForeignKey(Requisito, on_delete=models.PROTECT)
    obligatorio = models.BooleanField(default=True)
    condicion_edad_min = models.PositiveIntegerField(null=True, blank=True)
    condicion_edad_max = models.PositiveIntegerField(null=True, blank=True)
    orden = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["orden"]
        constraints = [models.UniqueConstraint(fields=["tipo_tramite", "requisito"], name="tipo_requisito_unico")]
        verbose_name = "requisito por tipo de trámite"
        verbose_name_plural = "requisitos por tipo de trámite"

    def __str__(self) -> str:
        return f"{self.tipo_tramite} · {self.requisito}"

    def aplica_a_edad(self, edad: int) -> bool:
        if self.condicion_edad_min is not None and edad < self.condicion_edad_min:
            return False
        return self.condicion_edad_max is None or edad <= self.condicion_edad_max


class Categoria(ModeloBase):
    codigo = models.CharField(max_length=10, unique=True)
    nombre = models.CharField(max_length=100)
    descripcion = models.TextField(blank=True)
    edad_minima = models.PositiveIntegerField(default=17)
    requiere_categoria_previa = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT)
    anios_antiguedad_previa = models.PositiveIntegerField(default=0)
    es_profesional = models.BooleanField(default=False)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ["codigo"]
        verbose_name = "categoría"

    def __str__(self) -> str:
        return f"{self.codigo} – {self.nombre}"


class ReglaVigencia(ModeloBase):
    categoria = models.ForeignKey(Categoria, null=True, blank=True, on_delete=models.PROTECT)
    edad_desde = models.PositiveIntegerField()
    edad_hasta = models.PositiveIntegerField()
    es_primera_licencia = models.BooleanField(null=True, blank=True)
    anios_vigencia = models.PositiveIntegerField()
    vigente_desde = models.DateField()
    vigente_hasta = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["categoria__codigo", "edad_desde"]
        verbose_name = "regla de vigencia"
        verbose_name_plural = "reglas de vigencia"

    def __str__(self) -> str:
        cat = self.categoria.codigo if self.categoria else "todas"
        return f"{cat}: {self.edad_desde}-{self.edad_hasta} años → {self.anios_vigencia} años"

    def clean(self):
        if self.edad_desde > self.edad_hasta:
            raise ValidationError("La edad desde no puede superar a la edad hasta.")


class Arancel(ModeloBase):
    tipo_tramite = models.ForeignKey(TipoTramite, on_delete=models.PROTECT, related_name="aranceles")
    categoria = models.ForeignKey(Categoria, null=True, blank=True, on_delete=models.PROTECT)
    concepto = models.CharField(max_length=150)
    monto = models.DecimalField(max_digits=12, decimal_places=2)
    vigente_desde = models.DateField()
    vigente_hasta = models.DateField(null=True, blank=True)
    norma = models.CharField(max_length=150, blank=True)

    class Meta:
        ordering = ["tipo_tramite__orden", "concepto", "-vigente_desde"]
        constraints = [models.CheckConstraint(condition=models.Q(monto__gt=0), name="arancel_monto_positivo")]
        verbose_name_plural = "aranceles"

    def __str__(self) -> str:
        return f"{self.concepto} ({self.tipo_tramite})"

    def clean(self):
        if self.vigente_hasta and self.vigente_hasta < self.vigente_desde:
            raise ValidationError("La vigencia hasta no puede ser anterior a la vigencia desde.")
        if not self.tipo_tramite_id:
            return
        # Sin superposición de vigencias para el mismo (tipo, categoría, concepto) (§6.3).
        otros = Arancel.objects.filter(
            tipo_tramite_id=self.tipo_tramite_id,
            categoria_id=self.categoria_id,
            concepto__iexact=self.concepto,
        ).exclude(pk=self.pk)
        for otro in otros:
            fin_otro = otro.vigente_hasta or dt.date.max
            fin = self.vigente_hasta or dt.date.max
            if self.vigente_desde <= fin_otro and otro.vigente_desde <= fin:
                raise ValidationError(
                    f"La vigencia se superpone con otro arancel del mismo concepto (desde {otro.vigente_desde:%d/%m/%Y})."
                )
