from django.contrib import messages
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.auditoria.services import Accion, registrar
from apps.ciudadanos.models import Ciudadano
from apps.core import pdf
from apps.core.excepciones import ErrorNegocio
from apps.core.permisos import permiso_requerido, tiene
from apps.core.policies import datos_sensibles

from . import selectors, services
from .forms import EditarTramiteForm, FiltroTramitesForm, NuevoTramiteForm
from .models import DocumentoTramite, Estado, Tramite


def _tramite(numero) -> Tramite:
    return get_object_or_404(Tramite.objects.select_related("ciudadano", "tipo_tramite", "atendido_por"), numero=numero)


@permiso_requerido("tramite.ver")
def lista(request):
    form = FiltroTramitesForm(request.GET or None)
    filtros = form.cleaned_data if form.is_valid() else {}
    pagina = Paginator(selectors.listado(filtros), 25).get_page(request.GET.get("pagina"))
    params = request.GET.copy()
    params.pop("pagina", None)
    return render(request, "tramites/lista.html", {"form": form, "pagina": pagina, "params": params.urlencode()})


@permiso_requerido("tramite.crear")
def nuevo(request):
    uuid = request.GET.get("ciudadano") or request.POST.get("ciudadano")
    ciudadano = Ciudadano.objects.filter(uuid=uuid).first() if uuid else None
    if ciudadano is None:
        return render(request, "tramites/nuevo_paso1.html", {})
    form = NuevoTramiteForm(request.POST or None, ciudadano=ciudadano)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            tramite = services.crear_tramite(
                request.user,
                ciudadano,
                d["tipo_tramite"],
                d["categorias"],
                licencia_previa=d["licencia_previa"],
                licencia_previa_numero_externo=d["licencia_previa_numero_externo"],
                motivo=d["motivo"],
                denuncia_numero=d["denuncia_numero"],
                antiguedad_declarada_desde=d["antiguedad_declarada_desde"],
            )
        except ErrorNegocio as e:
            form.add_error(None, e.mensaje)
        else:
            messages.success(request, f"Trámite {tramite.numero} iniciado. Se generaron los requisitos.")
            return redirect("tramites:detalle", numero=tramite.numero)
    return render(request, "tramites/nuevo.html", {"form": form, "c": ciudadano, "edad": ciudadano.edad()})


@permiso_requerido("tramite.ver")
def detalle(request, numero):
    from apps.examenes.models import Examen
    from apps.pagos.services import aranceles_del_tramite, conceptos_pendientes

    tramite = _tramite(numero)
    u = request.user
    documentos = list(tramite.documentos.select_related("requisito", "archivo", "verificado_por"))
    hechos, total = services.contador_documentacion(tramite)
    ver_restricciones = datos_sensibles.puede_ver_restricciones_examen(u)
    if ver_restricciones and tramite.examenes.filter(tipo=Examen.Tipo.PSICOFISICO).exclude(restricciones="", observaciones="").exists():
        registrar(Accion.VER_SENSIBLE, "tramite", tramite.pk, f"{tramite.numero}: vista de restricciones médicas", usuario=u)
    licencia = getattr(tramite, "licencia_emitida", None) if hasattr(tramite, "licencia_emitida") else None
    contexto = {
        "t": tramite,
        "documentos": [(d, datos_sensibles.puede_ver_documento(u, d)) for d in documentos],
        "doc_hechos": hechos,
        "doc_total": total,
        "categorias": tramite.categorias.select_related("categoria"),
        "pagos": tramite.pagos.select_related("registrado_por", "comprobante_archivo"),
        "conceptos_pendientes": conceptos_pendientes(tramite) if not tramite.es_final else [],
        "aranceles": aranceles_del_tramite(tramite),
        "examenes": tramite.examenes.select_related("evaluador", "categoria").order_by("fecha"),
        "ver_restricciones": ver_restricciones,
        "turnos": tramite.turnos.select_related("agenda").order_by("-fecha", "-hora"),
        "historial": tramite.historial.select_related("usuario"),
        "licencia": licencia,
        "ver_restricciones_licencia": datos_sensibles.puede_ver_restricciones_licencia(u),
        "acciones": services.acciones_disponibles(tramite, u),
        "impedimentos": services.impedimentos_autorizacion(tramite, u) if tramite.estado == Estado.PENDIENTE_AUTORIZACION else None,
        "puede_autorizar": tramite.estado == Estado.PENDIENTE_AUTORIZACION and not services.impedimentos_autorizacion(tramite, u),
        "puede_anular": not tramite.es_final and tiene(u, "tramite.anular"),
        "documentos_editables": tramite.estado in (Estado.INICIADO, Estado.OBSERVADO),
        "estados": Estado,
    }
    return render(request, "tramites/detalle.html", contexto)


@permiso_requerido("tramite.editar")
def editar(request, numero):
    tramite = _tramite(numero)
    inicial = {
        "version": tramite.version,
        "categorias": [tc.categoria for tc in tramite.categorias.all()],
        "motivo": tramite.motivo,
        "denuncia_numero": tramite.denuncia_numero,
        "licencia_previa_numero_externo": tramite.licencia_previa_numero_externo,
    }
    form = EditarTramiteForm(request.POST or None, initial=inicial)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            services.editar_tramite(
                request.user,
                tramite,
                d["version"],
                categorias=d["categorias"],
                motivo=d["motivo"],
                denuncia_numero=d["denuncia_numero"],
                licencia_previa_numero_externo=d["licencia_previa_numero_externo"],
            )
        except ErrorNegocio as e:
            form.add_error(None, e.mensaje)
        else:
            messages.success(request, "Trámite actualizado.")
            return redirect("tramites:detalle", numero=numero)
    return render(request, "tramites/editar.html", {"form": form, "t": tramite})


@require_POST
@permiso_requerido("tramite.ver")
def cambiar_estado(request, numero):
    """Transiciones manuales (§7.2). El permiso exacto lo valida el servicio según la transición."""
    tramite = _tramite(numero)
    nuevo = request.POST.get("nuevo_estado", "")
    if nuevo not in Estado.values:
        raise ErrorNegocio("Estado inexistente.")
    services.cambiar_estado(tramite, nuevo, request.user, request.POST.get("comentario", "").strip(), request.POST.get("version"))
    messages.success(request, f"El trámite pasó a {Estado(nuevo).label}.")
    return redirect("tramites:detalle", numero=numero)


@permiso_requerido("tramite.autorizar")
def autorizar(request, numero):
    """RN-AUT-03: resumen completo y confirmación explícita."""
    tramite = _tramite(numero)
    impedimentos = services.impedimentos_autorizacion(tramite, request.user)
    if any("Separación" in m or "propio" in m for m in impedimentos):
        from django.core.exceptions import PermissionDenied

        raise PermissionDenied(impedimentos[0])
    if request.method == "POST":
        if request.POST.get("confirmo") != "si":
            raise ErrorNegocio("Confirmá explícitamente la autorización.")
        services.autorizar(request.user, tramite, request.POST.get("version"), request.POST.get("comentario", "").strip())
        messages.success(request, f"Trámite {numero} autorizado.")
        return redirect("tramites:detalle", numero=numero)
    return render(
        request,
        "tramites/autorizar.html",
        {
            "t": tramite,
            "impedimentos": impedimentos,
            "documentos": tramite.documentos.select_related("requisito"),
            "pagos": tramite.pagos.all(),
            "examenes": tramite.examenes.filter(anulado=False).select_related("categoria"),
            "categorias": tramite.categorias.select_related("categoria"),
        },
    )


@require_POST
@permiso_requerido("tramite.autorizar")
def rechazar(request, numero):
    tramite = _tramite(numero)
    services.rechazar(request.user, tramite, request.POST.get("version"), request.POST.get("comentario", "").strip())
    messages.success(request, f"Trámite {numero} rechazado.")
    return redirect("tramites:detalle", numero=numero)


@require_POST
@permiso_requerido("tramite.anular")
def anular(request, numero):
    tramite = _tramite(numero)
    services.anular(request.user, tramite, request.POST.get("version"), request.POST.get("comentario", "").strip())
    messages.success(request, f"Trámite {numero} anulado.")
    return redirect("tramites:detalle", numero=numero)


@permiso_requerido("tramite.ver")
def historial(request, numero):
    tramite = _tramite(numero)
    return render(request, "tramites/historial.html", {"t": tramite, "historial": tramite.historial.select_related("usuario")})


@permiso_requerido("tramite.ver")
def comprobante(request, numero):
    t = _tramite(numero)
    docs = [
        [d.requisito.nombre, "Obligatorio" if d.obligatorio else "Opcional", d.get_estado_display()]
        for d in t.documentos.select_related("requisito")
    ]
    contenido = pdf.documento(
        f"Constancia de inicio de trámite {t.numero}",
        [
            (
                "pares",
                [
                    ("Número de trámite", t.numero),
                    ("Tipo", t.tipo_tramite.nombre),
                    ("Fecha de inicio", f"{t.fecha_inicio:%d/%m/%Y}"),
                    ("Titular", t.ciudadano.nombre_completo),
                    ("Documento", f"{t.ciudadano.tipo_documento} {t.ciudadano.numero_documento}"),
                    ("Categorías", ", ".join(t.categorias.values_list("categoria__codigo", flat=True)) or "—"),
                    ("Estado", t.get_estado_display()),
                    ("Atendido por", str(t.atendido_por)),
                ],
            ),
            ("subtitulo", "Requisitos"),
            ("tabla", ["Requisito", "Condición", "Estado"], docs),
            ("texto", "Conserve esta constancia. Para consultas indique el número de trámite."),
        ],
    )
    respuesta = HttpResponse(contenido, content_type="application/pdf")
    respuesta["Content-Disposition"] = f'inline; filename="{t.numero}.pdf"'
    return respuesta


# --- Documentación ----------------------------------------------------------------------


def _documento(numero, pk) -> DocumentoTramite:
    return get_object_or_404(DocumentoTramite.objects.select_related("tramite", "requisito"), pk=pk, tramite__numero=numero)


@require_POST
@permiso_requerido("tramite.editar")
def documento_subir(request, numero, pk):
    documento = _documento(numero, pk)
    subido = request.FILES.get("archivo")
    if not subido:
        raise ErrorNegocio("Seleccioná un archivo.")
    services.subir_documento(request.user, documento, subido)
    messages.success(request, f"Archivo cargado para «{documento.requisito.nombre}».")
    return redirect("tramites:detalle", numero=numero)


@require_POST
@permiso_requerido("documento.verificar")
def documento_verificar(request, numero, pk):
    documento = _documento(numero, pk)
    services.verificar_documento(request.user, documento, request.POST.get("comentario", ""))
    messages.success(request, f"«{documento.requisito.nombre}» verificado.")
    return redirect("tramites:detalle", numero=numero)


@require_POST
@permiso_requerido("documento.verificar")
def documento_rechazar(request, numero, pk):
    documento = _documento(numero, pk)
    services.rechazar_documento(request.user, documento, request.POST.get("motivo", ""))
    messages.warning(request, f"«{documento.requisito.nombre}» rechazado.")
    return redirect("tramites:detalle", numero=numero)


@require_POST
@permiso_requerido("documento.verificar")
def documento_no_aplica(request, numero, pk):
    documento = _documento(numero, pk)
    services.marcar_no_aplica(request.user, documento, request.POST.get("motivo", ""))
    messages.success(request, f"«{documento.requisito.nombre}» marcado como no aplica.")
    return redirect("tramites:detalle", numero=numero)
