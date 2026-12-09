from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import ModeloBase


class Estado(models.TextChoices):
    INICIADO = "INICIADO", "Iniciado"
    DOCUMENTACION_COMPLETA = "DOCUMENTACION_COMPLETA", "Documentación completa"
    EN_EVALUACION = "EN_EVALUACION", "En evaluación"
    OBSERVADO = "OBSERVADO", "Observado"
    PENDIENTE_AUTORIZACION = "PENDIENTE_AUTORIZACION", "Pendiente de autorización"
    APROBADO = "APROBADO", "Aprobado"
    LISTO_PARA_ENTREGA = "LISTO_PARA_ENTREGA", "Listo para entrega"
    ENTREGADO = "ENTREGADO", "Entregado"
    RECHAZADO = "RECHAZADO", "Rechazado"
    ANULADO = "ANULADO", "Anulado"
    VENCIDO = "VENCIDO", "Vencido"


ESTADOS_FINALES = frozenset({Estado.ENTREGADO, Estado.RECHAZADO, Estado.ANULADO, Estado.VENCIDO})
ESTADOS_ABIERTOS = frozenset(set(Estado) - ESTADOS_FINALES)


class Tramite(ModeloBase):
    numero = models.CharField(max_length=20, unique=True)
    ciudadano = models.ForeignKey("ciudadanos.Ciudadano", on_delete=models.PROTECT, related_name="tramites")
    tipo_tramite = models.ForeignKey("catalogos.TipoTramite", on_delete=models.PROTECT)
    estado = models.CharField(max_length=30, choices=Estado.choices, default=Estado.INICIADO, db_index=True)
    estado_previo_observacion = models.CharField(max_length=30, choices=Estado.choices, blank=True)
    fecha_inicio = models.DateField(db_index=True)
    licencia_previa = models.ForeignKey(
        "licencias.Licencia", null=True, blank=True, on_delete=models.PROTECT, related_name="tramites_posteriores"
    )
    licencia_previa_numero_externo = models.CharField(max_length=50, blank=True)
    antiguedad_declarada_desde = models.DateField(
        null=True, blank=True, help_text="RN-TRA-05: antigüedad declarada si la licencia previa no está en el sistema."
    )
    motivo = models.TextField(blank=True)
    denuncia_numero = models.CharField(max_length=50, blank=True)
    atendido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="tramites_atendidos")
    documentacion_verificada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    documentacion_verificada_en = models.DateTimeField(null=True, blank=True)
    autorizado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    autorizado_en = models.DateTimeField(null=True, blank=True)
    motivo_rechazo = models.TextField(blank=True)
    motivo_anulacion = models.TextField(blank=True)
    observacion_actual = models.TextField(blank=True)
    fecha_cierre = models.DateTimeField(null=True, blank=True)
    ultima_actividad = models.DateTimeField(auto_now_add=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["-fecha_inicio", "-id"]
        indexes = [
            models.Index(fields=["ciudadano", "estado"]),
            models.Index(fields=["atendido_por"]),
        ]
        constraints = [
            # RN-TRA-02: un solo trámite abierto por ciudadano y tipo.
            models.UniqueConstraint(
                fields=["ciudadano", "tipo_tramite"],
                condition=~Q(estado__in=sorted(e.value for e in ESTADOS_FINALES)),
                name="tramite_abierto_unico_por_tipo",
            ),
        ]

    def __str__(self) -> str:
        return self.numero

    @property
    def es_final(self) -> bool:
        return self.estado in ESTADOS_FINALES

    @property
    def editable(self) -> bool:
        return self.estado in (Estado.INICIADO, Estado.OBSERVADO)


class TramiteCategoria(models.Model):
    class Resultado(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        OTORGADA = "OTORGADA", "Otorgada"
        DENEGADA = "DENEGADA", "Denegada"

    tramite = models.ForeignKey(Tramite, on_delete=models.CASCADE, related_name="categorias")
    categoria = models.ForeignKey("catalogos.Categoria", on_delete=models.PROTECT)
    resultado = models.CharField(max_length=10, choices=Resultado.choices, default=Resultado.PENDIENTE)

    class Meta:
        ordering = ["categoria__codigo"]
        constraints = [models.UniqueConstraint(fields=["tramite", "categoria"], name="tramite_categoria_unica")]


class DocumentoTramite(ModeloBase):
    class EstadoDoc(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente"
        PRESENTADO = "PRESENTADO", "Presentado"
        VERIFICADO = "VERIFICADO", "Verificado"
        RECHAZADO = "RECHAZADO", "Rechazado"
        NO_APLICA = "NO_APLICA", "No aplica"

    tramite = models.ForeignKey(Tramite, on_delete=models.CASCADE, related_name="documentos")
    requisito = models.ForeignKey("catalogos.Requisito", on_delete=models.PROTECT)
    obligatorio = models.BooleanField(default=True)
    estado = models.CharField(max_length=12, choices=EstadoDoc.choices, default=EstadoDoc.PENDIENTE)
    archivo = models.ForeignKey("core.Archivo", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    verificado_por = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    verificado_en = models.DateTimeField(null=True, blank=True)
    motivo_rechazo = models.TextField(blank=True)
    comentario = models.TextField(blank=True, help_text="Motivo de NO_APLICA u observación de la verificación.")
    es_sensible = models.BooleanField(default=False)
    orden = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["orden", "id"]
        constraints = [models.UniqueConstraint(fields=["tramite", "requisito"], name="documento_requisito_unico")]

    def __str__(self) -> str:
        return f"{self.tramite} · {self.requisito}"

    @property
    def resuelto(self) -> bool:
        return self.estado in (self.EstadoDoc.VERIFICADO, self.EstadoDoc.NO_APLICA)


class HistorialEstado(models.Model):
    """Append-only. Solo lo crea services.cambiar_estado()."""

    tramite = models.ForeignKey(Tramite, on_delete=models.CASCADE, related_name="historial")
    estado_anterior = models.CharField(max_length=30, choices=Estado.choices, blank=True)
    estado_nuevo = models.CharField(max_length=30, choices=Estado.choices)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT)
    fecha = models.DateTimeField(auto_now_add=True, db_index=True)
    comentario = models.TextField(blank=True)

    class Meta:
        ordering = ["fecha", "id"]
        verbose_name_plural = "historial de estados"

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise RuntimeError("El historial de estados es de solo inserción.")
        super().save(*args, **kwargs)
