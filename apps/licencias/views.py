from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.auditoria.services import Accion
from apps.auditoria.services import registrar as auditar
from apps.ciudadanos.services import buscar_por_documento
from apps.core import parametros, pdf
from apps.core.excepciones import ErrorNegocio
from apps.core.permisos import permiso_requerido
from apps.core.policies import datos_sensibles
from apps.tramites.models import Estado, Tramite

from . import services
from .forms import EntregaForm, LicenciaForm, LicenciaHistoricaForm
from .models import Licencia


@permiso_requerido("licencia.registrar")
def registrar(request, numero):
    tramite = get_object_or_404(Tramite.objects.select_related("ciudadano", "tipo_tramite"), numero=numero)
    if tramite.estado != Estado.APROBADO:
        messages.warning(request, "La licencia se registra cuando el trámite está Aprobado.")
        return redirect("tramites:detalle", numero=numero)
    hoy = timezone.localdate()
    propuesta = services.propuesta_vencimiento(tramite, hoy)
    form = LicenciaForm(request.POST or None, initial={"version": tramite.version, "fecha_emision": hoy, "fecha_vencimiento": propuesta})
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            lic = services.registrar_licencia(
                request.user,
                tramite,
                numero_oficial=d["numero_oficial"],
                fecha_emision=d["fecha_emision"],
                fecha_vencimiento=d["fecha_vencimiento"],
                comentario_vencimiento=d["comentario_vencimiento"],
                version=d["version"],
            )
        except ErrorNegocio as e:
            form.add_error(None, e.mensaje)
        else:
            messages.success(request, f"Licencia {lic.numero_oficial} registrada. El trámite quedó listo para entrega.")
            return redirect("tramites:detalle", numero=numero)
    return render(
        request,
        "licencias/registrar.html",
        {"form": form, "t": tramite, "propuesta": propuesta, "categorias": tramite.categorias.select_related("categoria")},
    )


@permiso_requerido("licencia.registrar")
def historica(request):
    form = LicenciaHistoricaForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        ciudadano = buscar_por_documento("DNI", d["documento"])
        if ciudadano is None:
            form.add_error("documento", "No existe un ciudadano con ese DNI.")
        else:
            try:
                lic = services.registrar_licencia_historica(
                    request.user,
                    ciudadano,
                    numero_oficial=d["numero_oficial"],
                    fecha_emision=d["fecha_emision"],
                    fecha_vencimiento=d["fecha_vencimiento"],
                    categorias=list(d["categorias"]),
                    respaldo=d.get("respaldo"),
                )
            except ErrorNegocio as e:
                form.add_error(None, e.mensaje)
            else:
                messages.success(request, f"Licencia histórica {lic.numero_oficial} cargada.")
                return redirect("ciudadanos:detalle", uuid=ciudadano.uuid)
    return render(request, "licencias/historica.html", {"form": form})


@permiso_requerido("tramite.ver")
def lista(request):
    q = request.GET.get("q", "").strip()
    estado = request.GET.get("estado", "")
    qs = Licencia.objects.select_related("ciudadano").prefetch_related("categorias__categoria")
    if q:
        qs = qs.filter(
            Q(numero_oficial__icontains=q)
            | Q(ciudadano__numero_documento__startswith=q.replace(".", ""))
            | Q(ciudadano__apellido__istartswith=q)
        )
    if estado:
        qs = qs.filter(estado=estado)
    return render(
        request,
        "licencias/lista.html",
        {"pagina": Paginator(qs, 30).get_page(request.GET.get("pagina")), "q": q, "estado": estado, "estados": Licencia.Estado.choices},
    )


@permiso_requerido("reporte.ver")
def proximas(request):
    try:
        dias = int(request.GET.get("dias") or parametros.entero("DIAS_AVISO_VENCIMIENTO", 30))
    except ValueError:
        dias = 30
    dias = max(1, min(dias, 365))
    return render(request, "licencias/proximas.html", {"licencias": services.proximas_a_vencer(dias), "dias": dias})


@permiso_requerido("entrega.registrar")
def entrega(request, pk):
    licencia = get_object_or_404(Licencia.objects.select_related("ciudadano", "tramite"), pk=pk)
    if hasattr(licencia, "entrega"):
        return render(request, "licencias/entrega_hecha.html", {"lic": licencia, "e": licencia.entrega})
    form = EntregaForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            services.registrar_entrega(
                request.user,
                licencia,
                receptor_es_titular=d["receptor_es_titular"],
                receptor_tipo_documento=d["receptor_tipo_documento"],
                receptor_numero_documento=d["receptor_numero_documento"],
                receptor_nombre_completo=d["receptor_nombre_completo"],
                autorizacion=d.get("autorizacion"),
                observaciones=d["observaciones"],
            )
        except ErrorNegocio as e:
            form.add_error(None, e.mensaje)
        else:
            messages.success(request, "Entrega registrada. Podés imprimir la constancia.")
            return redirect("licencias:entrega", pk=licencia.pk)
    return render(
        request,
        "licencias/entrega.html",
        {
            "form": form,
            "lic": licencia,
            "terceros": parametros.booleano("ENTREGA_TERCEROS_PERMITIDA"),
            "ver_restricciones": datos_sensibles.puede_ver_restricciones_licencia(request.user),
        },
    )


@permiso_requerido("entrega.registrar")
def constancia(request, pk):
    licencia = get_object_or_404(Licencia.objects.select_related("ciudadano", "tramite"), pk=pk)
    e = getattr(licencia, "entrega", None) if hasattr(licencia, "entrega") else None
    if e is None:
        raise ErrorNegocio("La licencia todavía no fue entregada.")
    c = licencia.ciudadano
    receptor = (
        "El titular"
        if e.receptor_es_titular
        else f"{e.receptor_nombre_completo} ({e.receptor_tipo_documento} {e.receptor_numero_documento}), con autorización escrita"
    )
    contenido = pdf.documento(
        "Constancia de entrega de licencia de conducir",
        [
            (
                "pares",
                [
                    ("Trámite", licencia.tramite.numero if licencia.tramite else "—"),
                    ("Titular", c.nombre_completo),
                    ("Documento", f"{c.tipo_documento} {c.numero_documento}"),
                    ("Licencia N°", licencia.numero_oficial),
                    ("Categorías", licencia.codigos_categorias),
                    ("Vencimiento", f"{licencia.fecha_vencimiento:%d/%m/%Y}"),
                    ("Fecha de entrega", f"{timezone.localtime(e.fecha):%d/%m/%Y %H:%M}"),
                    ("Retiró", receptor),
                    ("Entregado por", str(e.entregado_por)),
                ],
            ),
            ("texto", "<br/><br/><br/>______________________________<br/>Firma de quien retira"),
        ],
    )
    auditar(Accion.EXPORTAR, "entrega", e.pk, f"Constancia de entrega {licencia.numero_oficial}", usuario=request.user)
    respuesta = HttpResponse(contenido, content_type="application/pdf")
    respuesta["Content-Disposition"] = f'inline; filename="entrega-{licencia.numero_oficial}.pdf"'
    return respuesta
