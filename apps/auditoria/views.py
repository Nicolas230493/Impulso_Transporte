from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render

from apps.core import http
from apps.core.permisos import permiso_requerido
from apps.cuentas.models import Usuario

from .models import RegistroAuditoria


@permiso_requerido("auditoria.ver")
def lista(request):
    qs = RegistroAuditoria.objects.select_related("usuario")
    g = request.GET
    if g.get("usuario"):
        qs = qs.filter(usuario_id=g["usuario"]) if g["usuario"].isdigit() else qs.filter(usuario__username__icontains=g["usuario"])
    if g.get("entidad"):
        qs = qs.filter(entidad=g["entidad"])
    if g.get("entidad_id"):
        qs = qs.filter(entidad_id=g["entidad_id"])
    if g.get("accion"):
        qs = qs.filter(accion=g["accion"])
    if desde := http.fecha_param(g.get("desde")):
        qs = qs.filter(fecha__date__gte=desde)
    if hasta := http.fecha_param(g.get("hasta")):
        qs = qs.filter(fecha__date__lte=hasta)
    params = g.copy()
    params.pop("pagina", None)
    return render(
        request,
        "auditoria/lista.html",
        {
            "pagina": Paginator(qs, 50).get_page(g.get("pagina")),
            "acciones": RegistroAuditoria.Accion.choices,
            "entidades": RegistroAuditoria.objects.order_by("entidad").values_list("entidad", flat=True).distinct(),
            "usuarios": Usuario.objects.order_by("username"),
            "f": g,
            "params": params.urlencode(),
        },
    )


@permiso_requerido("auditoria.ver")
def detalle(request, pk):
    registro = get_object_or_404(RegistroAuditoria.objects.select_related("usuario"), pk=pk)
    return render(request, "auditoria/detalle.html", {"r": registro})
