"""Indicadores IND-01..IND-10 (§12.1). Ninguno expone datos sensibles (§13.3)."""

import datetime as dt
import statistics
from collections import Counter

from django.db.models import Count, OuterRef, Q, Subquery, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from apps.examenes.models import Examen
from apps.licencias.models import Entrega, Licencia
from apps.pagos.models import Pago
from apps.tramites.models import ESTADOS_FINALES, Estado, HistorialEstado, Tramite
from apps.turnos.models import Turno


def tramites_diarios(desde: dt.date, hasta: dt.date):  # IND-01
    return list(
        Tramite.objects.filter(fecha_inicio__range=(desde, hasta))
        .values("fecha_inicio", "tipo_tramite__nombre")
        .annotate(cantidad=Count("id"))
        .order_by("fecha_inicio", "tipo_tramite__nombre")
    )


def tiempo_resolucion(desde: dt.date, hasta: dt.date):  # IND-02
    entregado = HistorialEstado.objects.filter(tramite=OuterRef("pk"), estado_nuevo=Estado.ENTREGADO).values("fecha")[:1]
    filas = (
        Tramite.objects.filter(estado=Estado.ENTREGADO)
        .annotate(fecha_entrega=Subquery(entregado))
        .filter(fecha_entrega__date__range=(desde, hasta))
        .values_list("tipo_tramite__nombre", "fecha_inicio", "fecha_entrega")
    )
    por_tipo: dict[str, list[int]] = {}
    for tipo, inicio, entrega in filas:
        por_tipo.setdefault(tipo, []).append((timezone.localdate(entrega) - inicio).days)
    return [
        {"tipo": t, "cantidad": len(d), "promedio": round(sum(d) / len(d), 1), "mediana": statistics.median(d)}
        for t, d in sorted(por_tipo.items())
    ]


def pendientes_por_antiguedad(hoy: dt.date | None = None):  # IND-03
    hoy = hoy or timezone.localdate()
    tramos = {"0–7 días": 0, "8–15 días": 0, "16–30 días": 0, "más de 30 días": 0}
    por_estado: Counter = Counter()
    for estado, inicio in Tramite.objects.exclude(estado__in=ESTADOS_FINALES).values_list("estado", "fecha_inicio"):
        dias = (hoy - inicio).days
        clave = "0–7 días" if dias <= 7 else "8–15 días" if dias <= 15 else "16–30 días" if dias <= 30 else "más de 30 días"
        tramos[clave] += 1
        por_estado[Estado(estado).label] += 1
    return {"tramos": tramos, "por_estado": dict(por_estado), "total": sum(tramos.values())}


def entregas(desde: dt.date, hasta: dt.date):  # IND-04
    return Entrega.objects.filter(fecha__date__range=(desde, hasta)).count()


def recaudacion(desde: dt.date, hasta: dt.date):  # IND-05
    qs = Pago.objects.filter(estado=Pago.Estado.REGISTRADO, fecha_pago__range=(desde, hasta))
    return {
        "por_concepto": list(
            qs.values("concepto", "medio").annotate(total=Sum("monto"), cantidad=Count("id")).order_by("concepto", "medio")
        ),
        "total": qs.aggregate(t=Sum("monto"))["t"] or 0,
    }


def examenes_resultados(desde: dt.date, hasta: dt.date):  # IND-06
    qs = Examen.objects.filter(anulado=False, fecha__date__range=(desde, hasta))
    filas = []
    for f in (
        qs.values("tipo", "categoria__codigo")
        .annotate(
            total=Count("id"),
            aprobados=Count("id", filter=Q(resultado__in=Examen.APROBATORIOS)),
            primer_intento=Count("id", filter=Q(intento=1)),
            aprobados_primer=Count("id", filter=Q(intento=1, resultado__in=Examen.APROBATORIOS)),
        )
        .order_by("tipo", "categoria__codigo")
    ):
        f["desaprobados"] = f["total"] - f["aprobados"]
        f["pct_primer_intento"] = round(100 * f["aprobados_primer"] / f["primer_intento"], 1) if f["primer_intento"] else None
        f["tipo"] = Examen.Tipo(f["tipo"]).label
        filas.append(f)
    return filas


def licencias_proximas_por_mes(dias: int = 90):  # IND-07
    hoy = timezone.localdate()
    qs = Licencia.objects.filter(estado=Licencia.Estado.VIGENTE, fecha_vencimiento__range=(hoy, hoy + dt.timedelta(days=dias)))
    conteo = Counter(f"{v:%m/%Y}" for v in qs.values_list("fecha_vencimiento", flat=True))
    return dict(sorted(conteo.items(), key=lambda kv: (kv[0][3:], kv[0][:2])))


def productividad(desde: dt.date, hasta: dt.date):  # IND-08
    from apps.cuentas.models import Usuario
    from apps.tramites.models import DocumentoTramite

    iniciados = dict(Tramite.objects.filter(fecha_inicio__range=(desde, hasta)).values_list("atendido_por").annotate(n=Count("id")))
    verificados = dict(
        DocumentoTramite.objects.filter(verificado_en__date__range=(desde, hasta), estado="VERIFICADO")
        .values_list("verificado_por")
        .annotate(n=Count("id"))
    )
    entregados = dict(Entrega.objects.filter(fecha__date__range=(desde, hasta)).values_list("entregado_por").annotate(n=Count("id")))
    ids = set(iniciados) | set(verificados) | set(entregados)
    usuarios = {u.pk: u for u in Usuario.objects.filter(pk__in=ids)}
    return sorted(
        (
            {
                "usuario": str(usuarios[i]),
                "iniciados": iniciados.get(i, 0),
                "verificados": verificados.get(i, 0),
                "entregas": entregados.get(i, 0),
            }
            for i in ids
            if i in usuarios
        ),
        key=lambda f: f["usuario"],
    )


def ausentismo(desde: dt.date, hasta: dt.date):  # IND-09
    qs = Turno.objects.filter(fecha__range=(desde, hasta)).exclude(estado__in=["CANCELADO", "REPROGRAMADO"])
    total = qs.count()
    ausentes = qs.filter(estado="AUSENTE").count()
    return {"asignados": total, "ausentes": ausentes, "porcentaje": round(100 * ausentes / total, 1) if total else 0}


def observados(desde: dt.date, hasta: dt.date, top: int = 10):  # IND-10
    qs = HistorialEstado.objects.filter(estado_nuevo=Estado.OBSERVADO, fecha__date__range=(desde, hasta))
    motivos = Counter((c or "").strip().capitalize()[:80] for c in qs.values_list("comentario", flat=True))
    return {"cantidad": qs.count(), "motivos": motivos.most_common(top)}


# --- Dashboard ------------------------------------------------------------------------


def resumen(desde: dt.date, hasta: dt.date) -> dict:
    hoy = timezone.localdate()
    return {
        "tramites_periodo": Tramite.objects.filter(fecha_inicio__range=(desde, hasta)).count(),
        "pendientes": Tramite.objects.exclude(estado__in=ESTADOS_FINALES).count(),
        "entregadas": entregas(desde, hasta),
        "turnos_hoy": Turno.objects.filter(fecha=hoy).exclude(estado__in=["CANCELADO", "REPROGRAMADO"]).count(),
    }


def serie_semanal(semanas: int = 8) -> dict:
    hoy = timezone.localdate()
    inicio = hoy - dt.timedelta(days=hoy.weekday()) - dt.timedelta(weeks=semanas - 1)
    lunes = [inicio + dt.timedelta(weeks=i) for i in range(semanas)]

    def agrupar(fechas):
        c = Counter((f - dt.timedelta(days=f.weekday())) for f in fechas)
        return [c.get(lu, 0) for lu in lunes]

    iniciados = Tramite.objects.filter(fecha_inicio__gte=inicio).values_list("fecha_inicio", flat=True)
    entregados = Entrega.objects.filter(fecha__date__gte=inicio).annotate(d=TruncDate("fecha")).values_list("d", flat=True)
    return {
        "etiquetas": [f"{lu:%d/%m}" for lu in lunes],
        "iniciados": agrupar(iniciados),
        "entregados": agrupar(entregados),
    }
