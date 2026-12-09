"""Reportes exportables REP-01..REP-07 (§12.2). Solo columnas no sensibles."""

import datetime as dt
from dataclasses import dataclass

from django.utils import timezone

from apps.core import excel, pdf
from apps.core.policies import datos_sensibles
from apps.licencias.services import proximas_a_vencer
from apps.tramites.models import Estado, Tramite

from . import selectors as s


@dataclass(frozen=True)
class Reporte:
    codigo: str
    nombre: str
    formatos: tuple[str, ...]
    solo_supervision: bool = False


REPORTES = {
    "REP-01": Reporte("REP-01", "Parte diario de la oficina", ("pdf",)),
    "REP-02": Reporte("REP-02", "Resumen mensual", ("pdf", "xlsx")),
    "REP-03": Reporte("REP-03", "Resumen anual", ("pdf", "xlsx")),
    "REP-04": Reporte("REP-04", "Listado de trámites filtrado", ("xlsx",)),
    "REP-05": Reporte("REP-05", "Recaudación por período", ("pdf", "xlsx")),
    "REP-06": Reporte("REP-06", "Licencias próximas a vencer", ("xlsx",)),
    "REP-07": Reporte("REP-07", "Productividad por empleado", ("pdf", "xlsx"), solo_supervision=True),
}


def _m(valor) -> str:
    texto = f"{float(valor or 0):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"$ {texto}"


def _secciones_resumen(desde, hasta) -> list[tuple[str, list[str], list[list]]]:
    res = s.resumen(desde, hasta)
    pend = s.pendientes_por_antiguedad()
    rec = s.recaudacion(desde, hasta)
    aus = s.ausentismo(desde, hasta)
    obs = s.observados(desde, hasta)
    return [
        (
            "Resumen",
            ["Indicador", "Valor"],
            [
                ["Trámites iniciados", res["tramites_periodo"]],
                ["Trámites pendientes (hoy)", res["pendientes"]],
                ["Licencias entregadas", res["entregadas"]],
                ["Recaudación registrada", _m(rec["total"])],
                ["Turnos asignados", aus["asignados"]],
                ["Ausentismo a turnos (%)", aus["porcentaje"]],
                ["Trámites observados", obs["cantidad"]],
            ],
        ),
        (
            "Trámites por día y tipo",
            ["Fecha", "Tipo", "Cantidad"],
            [[f["fecha_inicio"].strftime("%d/%m/%Y"), f["tipo_tramite__nombre"], f["cantidad"]] for f in s.tramites_diarios(desde, hasta)],
        ),
        (
            "Tiempo de resolución (días)",
            ["Tipo", "Entregados", "Promedio", "Mediana"],
            [[f["tipo"], f["cantidad"], f["promedio"], f["mediana"]] for f in s.tiempo_resolucion(desde, hasta)],
        ),
        ("Pendientes por antigüedad", ["Tramo", "Cantidad"], [[k, v] for k, v in pend["tramos"].items()]),
        (
            "Exámenes",
            ["Tipo", "Categoría", "Total", "Aprobados", "Desaprobados", "% aprob. 1er intento"],
            [
                [f["tipo"], f["categoria__codigo"] or "", f["total"], f["aprobados"], f["desaprobados"], f["pct_primer_intento"]]
                for f in s.examenes_resultados(desde, hasta)
            ],
        ),
        (
            "Recaudación",
            ["Concepto", "Medio", "Pagos", "Total"],
            [[f["concepto"], f["medio"], f["cantidad"], _m(f["total"])] for f in rec["por_concepto"]],
        ),
        ("Motivos de observación", ["Motivo", "Cantidad"], [[m, n] for m, n in obs["motivos"]]),
    ]


def _listado_tramites(desde, hasta, filtros) -> tuple[str, list[str], list[list]]:
    qs = Tramite.objects.filter(fecha_inicio__range=(desde, hasta)).select_related("ciudadano", "tipo_tramite", "atendido_por")
    if filtros.get("estado"):
        qs = qs.filter(estado=filtros["estado"])
    if filtros.get("tipo"):
        qs = qs.filter(tipo_tramite__codigo=filtros["tipo"])
    campos = datos_sensibles.campos_para_reporte(
        "tramite", ["numero", "fecha_inicio", "tipo", "estado", "ciudadano", "documento", "operador"]
    )
    filas = []
    for t in qs.order_by("fecha_inicio", "numero"):
        valores = {
            "numero": t.numero,
            "fecha_inicio": t.fecha_inicio.strftime("%d/%m/%Y"),
            "tipo": t.tipo_tramite.nombre,
            "estado": Estado(t.estado).label,
            "ciudadano": t.ciudadano.nombre_completo,
            "documento": f"{t.ciudadano.tipo_documento} {t.ciudadano.numero_documento}",
            "operador": str(t.atendido_por),
        }
        filas.append([valores[c] for c in campos])
    return ("Trámites", [c.replace("_", " ").capitalize() for c in campos], filas)


def generar(codigo: str, formato: str, desde: dt.date, hasta: dt.date, filtros: dict | None = None) -> tuple[bytes, int]:
    """Devuelve (contenido, cantidad de filas de datos)."""
    filtros = filtros or {}
    reporte = REPORTES[codigo]
    titulo = f"{reporte.nombre} · {desde:%d/%m/%Y} a {hasta:%d/%m/%Y}"
    if codigo == "REP-01":
        hoy = hasta
        hojas = _secciones_resumen(hoy, hoy)
        tramites = Tramite.objects.filter(fecha_inicio=hoy).select_related("ciudadano", "tipo_tramite").order_by("numero")
        hojas.append(
            (
                "Trámites del día",
                ["Número", "Tipo", "Estado", "Ciudadano"],
                [[t.numero, t.tipo_tramite.nombre, Estado(t.estado).label, t.ciudadano.nombre_completo] for t in tramites],
            )
        )
        titulo = f"{reporte.nombre} · {hoy:%d/%m/%Y}"
    elif codigo in ("REP-02", "REP-03"):
        hojas = _secciones_resumen(desde, hasta)
    elif codigo == "REP-04":
        hojas = [_listado_tramites(desde, hasta, filtros)]
    elif codigo == "REP-05":
        rec = s.recaudacion(desde, hasta)
        hojas = [
            (
                "Recaudación",
                ["Concepto", "Medio", "Pagos", "Total"],
                [[f["concepto"], f["medio"], f["cantidad"], float(f["total"])] for f in rec["por_concepto"]]
                + [["TOTAL", "", "", float(rec["total"])]],
            )
        ]
    elif codigo == "REP-06":
        dias = int(filtros.get("dias") or 90)
        hojas = [
            (
                "Próximas a vencer",
                ["Número oficial", "Titular", "Documento", "Vencimiento", "Teléfono"],
                [
                    [
                        lic.numero_oficial,
                        lic.ciudadano.nombre_completo,
                        f"{lic.ciudadano.tipo_documento} {lic.ciudadano.numero_documento}",
                        lic.fecha_vencimiento.strftime("%d/%m/%Y"),
                        lic.ciudadano.telefono,
                    ]
                    for lic in proximas_a_vencer(dias)
                ],
            )
        ]
    elif codigo == "REP-07":
        hojas = [
            (
                "Productividad",
                ["Usuario", "Trámites iniciados", "Documentos verificados", "Entregas"],
                [[f["usuario"], f["iniciados"], f["verificados"], f["entregas"]] for f in s.productividad(desde, hasta)],
            )
        ]
    else:  # pragma: no cover
        raise KeyError(codigo)
    filas = sum(len(h[2]) for h in hojas)
    if formato == "xlsx":
        return excel.libro(hojas), filas
    bloques = []
    for nombre, encabezados, datos in hojas:
        bloques += [("subtitulo", nombre), ("tabla", encabezados, datos)]
    return pdf.documento(titulo, bloques, apaisado=codigo in ("REP-04",)), filas


def rango_por_defecto(codigo: str) -> tuple[dt.date, dt.date]:
    hoy = timezone.localdate()
    if codigo == "REP-01":
        return hoy, hoy
    if codigo == "REP-03":
        return hoy.replace(month=1, day=1), hoy
    return hoy.replace(day=1), hoy
