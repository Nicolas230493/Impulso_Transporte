from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.core import http
from apps.core.excepciones import ErrorNegocio
from apps.core.permisos import permiso_requerido, tiene
from apps.core.policies import datos_sensibles
from apps.tramites.models import Tramite
from apps.turnos.models import Turno

from . import services
from .forms import ExamenForm
from .models import Examen


@permiso_requerido("examen.registrar")
def bandeja(request):
    fecha = http.fecha_param(request.GET.get("fecha"), timezone.localdate())
    return render(request, "examenes/bandeja.html", {"fecha": fecha, "turnos": services.bandeja(fecha)})


@permiso_requerido("examen.registrar")
def nuevo(request, numero):
    """P-06: el evaluador ve solo los datos mínimos del examinado."""
    tramite = get_object_or_404(Tramite.objects.select_related("ciudadano", "tipo_tramite"), numero=numero)
    tipos = services.tipos_requeridos(tramite)
    form = ExamenForm(
        request.POST or None, tramite=tramite, tipos=tipos, initial={"turno": request.GET.get("turno"), "tipo": request.GET.get("tipo")}
    )
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        turno = Turno.objects.filter(pk=d["turno"], tramite=tramite).first() if d.get("turno") else None
        try:
            examen = services.registrar_examen(
                request.user,
                tramite,
                d["tipo"],
                d["resultado"],
                categoria=d["categoria"],
                puntaje=d["puntaje"],
                restricciones=d["restricciones"],
                observaciones=d["observaciones"],
                turno=turno,
            )
        except ErrorNegocio as e:
            form.add_error(None, e.mensaje)
        else:
            tramite.refresh_from_db()
            messages.success(request, f"Examen registrado: {examen}. Estado del trámite: {tramite.get_estado_display()}.")
            return redirect("examenes:bandeja")
    c = tramite.ciudadano
    return render(
        request,
        "examenes/nuevo.html",
        {
            "form": form,
            "t": tramite,
            "examinado": {
                "nombre": c.nombre_completo,
                "documento": f"{c.tipo_documento} {c.numero_documento}",
                "edad": c.edad(),
                "foto": c.foto,
            },
            "categorias": tramite.categorias.select_related("categoria"),
            "previos": tramite.examenes.select_related("categoria", "evaluador").order_by("fecha"),
            "ver_restricciones": datos_sensibles.puede_ver_restricciones_examen(request.user),
        },
    )


@require_POST
def anular(request, pk):
    if not (tiene(request.user, "examen.registrar") or tiene(request.user, "tramite.autorizar")):
        raise PermissionDenied
    examen = get_object_or_404(Examen.objects.select_related("tramite"), pk=pk)
    services.anular_examen(request.user, examen, request.POST.get("motivo", ""))
    messages.success(request, "Examen anulado. Podés cargar el resultado correcto.")
    if tiene(request.user, "tramite.ver"):
        return redirect("tramites:detalle", numero=examen.tramite.numero)
    return redirect("examenes:nuevo", numero=examen.tramite.numero)
