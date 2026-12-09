import datetime as dt

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.utils import timezone

from apps.auditoria.services import Accion, registrar
from apps.core import http, parametros
from apps.core.excepciones import ErrorNegocio
from apps.core.permisos import permiso_requerido, tiene
from apps.licencias.services import proximas_a_vencer
from apps.tramites.models import Estado, Tramite

from . import exportaciones
from . import selectors as s


@login_required
def dashboard(request):
    u = request.user
    hoy = timezone.localdate()
    ctx = {"hoy": hoy, "ver_tablero": tiene(u, "tramite.ver") or tiene(u, "reporte.ver")}
    if ctx["ver_tablero"]:
        ctx["resumen"] = s.resumen(hoy.replace(day=1), hoy)
        ctx["ultimos"] = Tramite.objects.select_related("ciudadano", "tipo_tramite").order_by("-creado_en")[:8]
        ctx["observados"] = Tramite.objects.filter(estado=Estado.OBSERVADO).select_related("ciudadano")[:8]
        ctx["pendientes_autorizacion"] = Tramite.objects.filter(estado=Estado.PENDIENTE_AUTORIZACION).count()
    if tiene(u, "reporte.ver"):
        ctx["proximas"] = proximas_a_vencer()[:8]
        ctx["dias_aviso"] = parametros.entero("DIAS_AVISO_VENCIMIENTO", 30)
    if tiene(u, "examen.registrar"):
        from apps.examenes.services import bandeja

        ctx["bandeja"] = bandeja(hoy)
    return render(request, "reportes/dashboard.html", ctx)


def _rango(request, defecto_dias: int = 30) -> tuple[dt.date, dt.date]:
    hoy = timezone.localdate()
    hasta = http.fecha_param(request.GET.get("hasta"), hoy)
    desde = http.fecha_param(request.GET.get("desde"), hasta - dt.timedelta(days=defecto_dias))
    if desde > hasta:
        raise ErrorNegocio("La fecha desde es posterior a la fecha hasta.", "RANGO_INVALIDO")
    maximo = parametros.entero("REPORTE_MAX_DIAS", 366) or 366
    if (hasta - desde).days + 1 > maximo:
        raise ErrorNegocio(f"El rango máximo es de {maximo} días.", "RANGO_EXCEDIDO")
    return desde, hasta


@permiso_requerido("reporte.ver", "tramite.ver", alguno=True)
def api_resumen(request):
    desde, hasta = _rango(request)
    datos = s.resumen(desde, hasta)
    if not tiene(request.user, "reporte.ver"):
        datos = {k: datos[k] for k in ("pendientes", "turnos_hoy", "tramites_periodo")}  # vista limitada
    return http.ok(datos)


@permiso_requerido("reporte.ver", "tramite.ver", alguno=True)
def api_serie_semanal(request):
    return http.ok(s.serie_semanal())


@permiso_requerido("reporte.ver")
def indice(request):
    desde, hasta = _rango(request)
    return render(
        request,
        "reportes/indice.html",
        {
            "desde": desde,
            "hasta": hasta,
            "reportes": [r for r in exportaciones.REPORTES.values() if not r.solo_supervision or tiene(request.user, "reporte.exportar")],
            "diarios": s.tramites_diarios(desde, hasta),
            "resolucion": s.tiempo_resolucion(desde, hasta),
            "pendientes": s.pendientes_por_antiguedad(),
            "entregas": s.entregas(desde, hasta),
            "recaudacion": s.recaudacion(desde, hasta),
            "examenes": s.examenes_resultados(desde, hasta),
            "proximas_mes": s.licencias_proximas_por_mes(),
            "productividad": s.productividad(desde, hasta),
            "ausentismo": s.ausentismo(desde, hasta),
            "observados": s.observados(desde, hasta),
            "estados": Estado.choices,
        },
    )


@permiso_requerido("reporte.exportar")
def exportar(request, codigo):
    reporte = exportaciones.REPORTES.get(codigo)
    if reporte is None:
        raise Http404
    formato = request.GET.get("formato") or reporte.formatos[0]
    if formato not in reporte.formatos:
        raise ErrorNegocio(f"{reporte.nombre} se exporta en: {', '.join(reporte.formatos)}.")
    if reporte.solo_supervision and not (tiene(request.user, "reporte.exportar") and tiene(request.user, "reporte.ver")):
        raise PermissionDenied
    d0, h0 = exportaciones.rango_por_defecto(codigo)
    request_get = request.GET.copy()
    request_get.setdefault("desde", d0.isoformat())
    request_get.setdefault("hasta", h0.isoformat())
    request.GET = request_get
    desde, hasta = _rango(request)
    filtros = {k: request.GET.get(k, "") for k in ("estado", "tipo", "dias")}
    contenido, filas = exportaciones.generar(codigo, formato, desde, hasta, filtros)
    registrar(
        Accion.EXPORTAR,
        "reporte",
        codigo,
        f"Exportación {codigo} ({formato})",
        {"filtros": [None, {"desde": str(desde), "hasta": str(hasta), **{k: v for k, v in filtros.items() if v}}], "filas": [None, filas]},
        request.user,
    )
    tipo = "application/pdf" if formato == "pdf" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    respuesta = HttpResponse(contenido, content_type=tipo)
    respuesta["Content-Disposition"] = f'attachment; filename="{codigo}_{desde:%Y%m%d}_{hasta:%Y%m%d}.{formato}"'
    return respuesta
