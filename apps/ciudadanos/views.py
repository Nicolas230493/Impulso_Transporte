from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.auditoria.services import Accion, registrar
from apps.core import http, pdf
from apps.core.excepciones import ErrorNegocio
from apps.core.permisos import permiso_requerido, tiene
from apps.core.policies import datos_sensibles

from . import selectors, services
from .forms import CiudadanoForm
from .models import Ciudadano


@permiso_requerido("ciudadano.ver")
def lista(request):
    q = request.GET.get("q", "").strip()
    resultados = selectors.buscar(q) if q else Ciudadano.objects.order_by("-creado_en")[:20]
    return render(request, "ciudadanos/lista.html", {"q": q, "resultados": resultados, "buscando": bool(q)})


@permiso_requerido("ciudadano.editar")
def nuevo(request):
    inicial = {"tipo_documento": request.GET.get("tipo", "DNI"), "numero_documento": request.GET.get("documento", "")}
    form = CiudadanoForm(request.POST or None, request.FILES or None, initial=inicial)
    if request.method == "POST" and form.is_valid():
        datos = {k: v for k, v in form.cleaned_data.items() if k != "foto_archivo"}
        existente = services.buscar_por_documento(datos["tipo_documento"], datos["numero_documento"])
        if existente:  # RN-CIU-03 / CA-01
            messages.info(request, "El ciudadano ya estaba registrado. Se muestra su ficha.")
            return redirect("ciudadanos:detalle", uuid=existente.uuid)
        try:
            ciudadano = services.crear_ciudadano(request.user, datos, form.cleaned_data.get("foto_archivo"))
        except ErrorNegocio as e:
            form.add_error(None, e.mensaje)
        except services.ValidationError as e:
            form.add_error(None, e)
        else:
            messages.success(request, "Ciudadano registrado.")
            siguiente = request.GET.get("siguiente")
            if siguiente == "tramite":
                return redirect(reverse("tramites:nuevo") + f"?ciudadano={ciudadano.uuid}")
            return redirect("ciudadanos:detalle", uuid=ciudadano.uuid)
    return render(request, "ciudadanos/form.html", {"form": form, "titulo": "Registrar ciudadano"})


@permiso_requerido("ciudadano.ver")
def detalle(request, uuid):
    ciudadano = get_object_or_404(Ciudadano, uuid=uuid)
    ver_salud = datos_sensibles.puede_ver_salud_ciudadano(request.user)
    return render(
        request,
        "ciudadanos/detalle.html",
        {
            "c": ciudadano,
            "ver_salud": ver_salud,
            "tramites": ciudadano.tramites.select_related("tipo_tramite").order_by("-fecha_inicio")[:50]
            if tiene(request.user, "tramite.ver")
            else [],
            "licencias": ciudadano.licencias.prefetch_related("categorias__categoria").order_by("-fecha_emision"),
            "turnos": ciudadano.turnos.select_related("agenda").order_by("-fecha", "-hora")[:20],
            "edad": ciudadano.edad(),
        },
    )


@permiso_requerido("ciudadano.editar")
def editar(request, uuid):
    ciudadano = get_object_or_404(Ciudadano, uuid=uuid)
    form = CiudadanoForm(request.POST or None, request.FILES or None, instance=Ciudadano.objects.get(pk=ciudadano.pk))
    if request.method == "POST" and form.is_valid():
        datos = {k: v for k, v in form.cleaned_data.items() if k != "foto_archivo"}
        try:
            services.actualizar_ciudadano(request.user, ciudadano, datos, form.cleaned_data.get("foto_archivo"))
        except ErrorNegocio as e:
            form.add_error(None, e.mensaje)
        except services.ValidationError as e:
            form.add_error(None, e)
        else:
            messages.success(request, "Datos actualizados.")
            return redirect("ciudadanos:detalle", uuid=ciudadano.uuid)
    return render(request, "ciudadanos/form.html", {"form": form, "titulo": f"Editar {ciudadano.nombre_completo}", "c": ciudadano})


@permiso_requerido("ciudadano.editar")
def informe_acceso(request, uuid):
    """LEG-03: informe PDF de los datos personales del titular (pedido de acceso)."""
    c = get_object_or_404(Ciudadano, uuid=uuid)
    pares = [
        ("Documento", f"{c.tipo_documento} {c.numero_documento}"),
        ("Apellido y nombre", c.nombre_completo),
        ("Sexo", c.get_sexo_display()),
        ("Fecha de nacimiento", f"{c.fecha_nacimiento:%d/%m/%Y}"),
        ("Nacionalidad", c.nacionalidad),
        ("Domicilio", c.domicilio),
        ("Provincia", c.provincia),
        ("Teléfono", c.telefono),
        ("Correo", c.email),
        ("Grupo sanguíneo", c.grupo_sanguineo or "No informado"),
        ("Donante de órganos", c.get_donante_organos_display()),
    ]
    tramites = [
        [t.numero, t.tipo_tramite.nombre, t.get_estado_display(), f"{t.fecha_inicio:%d/%m/%Y}"]
        for t in c.tramites.select_related("tipo_tramite")
    ]
    licencias = [
        [
            lic.numero_oficial,
            lic.codigos_categorias,
            f"{lic.fecha_emision:%d/%m/%Y}",
            f"{lic.fecha_vencimiento:%d/%m/%Y}",
            lic.get_estado_display(),
        ]
        for lic in c.licencias.all()
    ]
    contenido = pdf.documento(
        "Informe de datos personales (Ley 25.326)",
        [
            ("texto", "Datos personales registrados en el Sistema de Gestión de Licencias de Conducir."),
            ("pares", pares),
            ("subtitulo", "Trámites"),
            ("tabla", ["Número", "Tipo", "Estado", "Inicio"], tramites),
            ("subtitulo", "Licencias"),
            ("tabla", ["Número", "Categorías", "Emisión", "Vencimiento", "Estado"], licencias),
            ("texto", "Los resultados de exámenes psicofísicos se informan por la vía que determine la Dirección de Transporte."),
        ],
    )
    registrar(Accion.EXPORTAR, "ciudadano", c.pk, "Informe de acceso del titular (LEG-03)", usuario=request.user)
    respuesta = HttpResponse(contenido, content_type="application/pdf")
    respuesta["Content-Disposition"] = f'attachment; filename="informe-{c.numero_documento}.pdf"'
    return respuesta


@permiso_requerido("ciudadano.ver")
@http.limite_peticiones(120, 60, "buscar_ciudadano")
def api_buscar(request):
    documento = request.GET.get("documento", "")
    tipo = request.GET.get("tipo", "DNI")
    c = services.buscar_por_documento(tipo, documento)
    if c is None:
        return http.ok({"existe": False})
    return http.ok({"existe": True, "uuid": str(c.uuid), "nombre_completo": c.nombre_completo, "edad": c.edad()})
