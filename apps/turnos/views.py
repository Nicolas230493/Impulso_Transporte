from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.ciudadanos.services import buscar_por_documento
from apps.core import http
from apps.core.excepciones import ErrorNegocio
from apps.core.permisos import permiso_requerido
from apps.tramites.models import Tramite

from . import services
from .forms import NuevoTurnoForm, ReprogramarForm
from .models import Agenda, Turno


@permiso_requerido("turno.gestionar")
def agenda_dia(request):
    agendas = Agenda.objects.filter(activo=True)
    agenda = agendas.filter(pk=request.GET.get("agenda") or 0).first() or agendas.first()
    fecha = http.fecha_param(request.GET.get("fecha"), timezone.localdate())
    franjas = services.franjas(agenda, fecha) if agenda else []
    turnos = (
        Turno.objects.filter(agenda=agenda, fecha=fecha).select_related("ciudadano", "tramite").order_by("hora", "id")
        if agenda
        else Turno.objects.none()
    )
    por_hora: dict = {}
    for t in turnos:
        por_hora.setdefault(t.hora, []).append(t)
    filas = [(f, por_hora.get(f.hora, [])) for f in franjas]
    form = NuevoTurnoForm(initial={"agenda": agenda, "fecha": fecha})
    return render(
        request,
        "turnos/agenda.html",
        {
            "agendas": agendas,
            "agenda": agenda,
            "fecha": fecha,
            "filas": filas,
            "form": form,
            "habilitado": bool(agenda and services.dia_habilitado(agenda, fecha)),
            "otros": [t for t in turnos if t.hora not in {f.hora for f in franjas}],
        },
    )


@permiso_requerido("turno.gestionar")
@http.limite_peticiones(120, 60, "disponibilidad")
def api_disponibilidad(request):
    agenda = get_object_or_404(Agenda, pk=request.GET.get("agenda") or 0)
    fecha = http.fecha_param(request.GET.get("fecha"))
    if fecha is None:
        return http.error("VALIDACION", "Fecha inválida.")
    return http.ok(
        {
            "habilitado": services.dia_habilitado(agenda, fecha),
            "franjas": [
                {"hora": f.hora.strftime("%H:%M"), "disponibles": f.disponibles, "cupo": f.cupo}
                for f in services.disponibilidad(agenda, fecha)
            ],
        }
    )


@require_POST
@permiso_requerido("turno.gestionar")
def nuevo(request):
    form = NuevoTurnoForm(request.POST)
    if not form.is_valid():
        raise ErrorNegocio("Datos del turno incompletos: " + "; ".join(f"{k}: {' '.join(v)}" for k, v in form.errors.items()))
    d = form.cleaned_data
    ciudadano = buscar_por_documento("DNI", d["documento"])
    if ciudadano is None:
        raise ErrorNegocio("No existe un ciudadano con ese DNI. Registralo primero.")
    tramite = None
    if d["tramite"]:
        tramite = Tramite.objects.filter(numero=d["tramite"].strip().upper()).first()
        if tramite is None:
            raise ErrorNegocio("No existe ese número de trámite.")
    turno = services.reservar(request.user, d["agenda"], d["fecha"], d["hora"], ciudadano, tramite, d["observaciones"])
    messages.success(request, f"Turno reservado: {turno}.")
    return redirect(reverse("turnos:agenda") + f"?agenda={turno.agenda_id}&fecha={turno.fecha:%Y-%m-%d}")


@require_POST
@permiso_requerido("turno.gestionar")
def cambiar_estado(request, pk):
    turno = get_object_or_404(Turno, pk=pk)
    services.cambiar_estado_turno(request.user, turno, request.POST.get("estado", ""), request.POST.get("observaciones", ""))
    return redirect(reverse("turnos:agenda") + f"?agenda={turno.agenda_id}&fecha={turno.fecha:%Y-%m-%d}")


@require_POST
@permiso_requerido("turno.gestionar")
def reprogramar(request, pk):
    turno = get_object_or_404(Turno, pk=pk)
    form = ReprogramarForm(request.POST)
    if not form.is_valid():
        raise ErrorNegocio("Indicá fecha y hora válidas.")
    nuevo_turno = services.reprogramar(request.user, turno, form.cleaned_data["fecha"], form.cleaned_data["hora"])
    messages.success(request, f"Turno reprogramado para el {nuevo_turno.fecha:%d/%m/%Y} a las {nuevo_turno.hora:%H:%M}.")
    return redirect(reverse("turnos:agenda") + f"?agenda={nuevo_turno.agenda_id}&fecha={nuevo_turno.fecha:%Y-%m-%d}")


@require_POST
@permiso_requerido("turno.gestionar")
def ausentes_lote(request):
    fecha = http.fecha_param(request.POST.get("fecha"), timezone.localdate())
    agenda = Agenda.objects.filter(pk=request.POST.get("agenda") or 0).first()
    n = services.marcar_ausentes(request.user, fecha, agenda)
    messages.success(request, f"{n} turnos marcados como ausentes.")
    destino = reverse("turnos:agenda") + f"?fecha={fecha:%Y-%m-%d}" + (f"&agenda={agenda.pk}" if agenda else "")
    return redirect(destino)
