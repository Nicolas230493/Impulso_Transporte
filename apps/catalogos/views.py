"""Administración de catálogos y parámetros (§9). Sin borrado: se desactiva con `activo`."""

from django import forms
from django.contrib import messages
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from apps.auditoria.services import Accion, instantanea, registrar
from apps.core.forms import BootstrapMixin, FechaInput
from apps.core.models import Parametro
from apps.core.permisos import permiso_requerido
from apps.turnos.models import Agenda, FeriadoOCierre

from .models import Arancel, Categoria, ReglaVigencia, Requisito, TipoTramite, TipoTramiteRequisito


class DiasSemanaField(forms.TypedMultipleChoiceField):
    def __init__(self, **kwargs):
        dias = [(0, "Lunes"), (1, "Martes"), (2, "Miércoles"), (3, "Jueves"), (4, "Viernes"), (5, "Sábado"), (6, "Domingo")]
        super().__init__(choices=dias, coerce=int, widget=forms.CheckboxSelectMultiple, **kwargs)


def _form(modelo, campos, widgets=None, overrides=None):
    attrs = {"Meta": type("Meta", (), {"model": modelo, "fields": campos, "widgets": widgets or {}})}
    attrs.update(overrides or {})
    return type(f"{modelo.__name__}Form", (BootstrapMixin, forms.ModelForm), attrs)


CATALOGOS = {
    "tipos-tramite": (
        "Tipos de trámite",
        TipoTramite,
        _form(
            TipoTramite,
            [
                "codigo",
                "nombre",
                "descripcion",
                "requiere_psicofisico",
                "requiere_teorico",
                "requiere_practico",
                "requiere_licencia_previa",
                "requiere_categorias",
                "genera_licencia",
                "es_ampliacion",
                "dias_vencimiento_tramite",
                "activo",
                "orden",
            ],
            {"descripcion": forms.Textarea(attrs={"rows": 2})},
        ),
        ["codigo", "nombre", "activo"],
    ),
    "requisitos": (
        "Requisitos",
        Requisito,
        _form(
            Requisito,
            ["codigo", "nombre", "descripcion", "requiere_archivo", "es_sensible", "activo"],
            {"descripcion": forms.Textarea(attrs={"rows": 2})},
        ),
        ["codigo", "nombre", "es_sensible", "activo"],
    ),
    "requisitos-por-tipo": (
        "Requisitos por tipo de trámite",
        TipoTramiteRequisito,
        _form(TipoTramiteRequisito, ["tipo_tramite", "requisito", "obligatorio", "condicion_edad_min", "condicion_edad_max", "orden"]),
        ["tipo_tramite", "requisito", "obligatorio", "condicion_edad_min", "condicion_edad_max"],
    ),
    "categorias": (
        "Categorías",
        Categoria,
        _form(
            Categoria,
            [
                "codigo",
                "nombre",
                "descripcion",
                "edad_minima",
                "requiere_categoria_previa",
                "anios_antiguedad_previa",
                "es_profesional",
                "activo",
            ],
            {"descripcion": forms.Textarea(attrs={"rows": 2})},
        ),
        ["codigo", "nombre", "edad_minima", "activo"],
    ),
    "aranceles": (
        "Aranceles",
        Arancel,
        _form(
            Arancel,
            ["tipo_tramite", "categoria", "concepto", "monto", "vigente_desde", "vigente_hasta", "norma"],
            {"vigente_desde": FechaInput(), "vigente_hasta": FechaInput()},
        ),
        ["tipo_tramite", "categoria", "concepto", "monto", "vigente_desde", "vigente_hasta"],
    ),
    "reglas-vigencia": (
        "Reglas de vigencia",
        ReglaVigencia,
        _form(
            ReglaVigencia,
            ["categoria", "edad_desde", "edad_hasta", "es_primera_licencia", "anios_vigencia", "vigente_desde", "vigente_hasta"],
            {"vigente_desde": FechaInput(), "vigente_hasta": FechaInput()},
        ),
        ["categoria", "edad_desde", "edad_hasta", "es_primera_licencia", "anios_vigencia"],
    ),
    "agendas": (
        "Agendas",
        Agenda,
        _form(
            Agenda,
            ["nombre", "tipo", "dias_semana", "hora_desde", "hora_hasta", "duracion_min", "cupo_por_franja", "activo"],
            {"hora_desde": forms.TimeInput(attrs={"type": "time"}), "hora_hasta": forms.TimeInput(attrs={"type": "time"})},
            {"dias_semana": DiasSemanaField(label="Días de atención")},
        ),
        ["nombre", "tipo", "hora_desde", "hora_hasta", "cupo_por_franja", "activo"],
    ),
    "feriados": (
        "Feriados y cierres",
        FeriadoOCierre,
        _form(FeriadoOCierre, ["fecha", "descripcion", "agenda"], {"fecha": FechaInput()}),
        ["fecha", "descripcion", "agenda"],
    ),
    "parametros": ("Parámetros", Parametro, _form(Parametro, ["clave", "valor", "descripcion"]), ["clave", "valor", "descripcion"]),
}


def _catalogo(clave):
    if clave not in CATALOGOS:
        raise Http404
    return CATALOGOS[clave]


@permiso_requerido("catalogo.gestionar")
def indice(request):
    return render(request, "catalogos/indice.html", {"catalogos": [(k, v[0]) for k, v in CATALOGOS.items()]})


@permiso_requerido("catalogo.gestionar")
def lista(request, modelo):
    titulo, Modelo, _, columnas = _catalogo(modelo)
    objetos = Modelo.objects.all()
    filas = [(o, [getattr(o, c) for c in columnas]) for o in objetos]
    encabezados = [Modelo._meta.get_field(c).verbose_name.capitalize() for c in columnas]
    return render(request, "catalogos/lista.html", {"titulo": titulo, "clave": modelo, "filas": filas, "encabezados": encabezados})


@permiso_requerido("catalogo.gestionar")
def editar(request, modelo, pk=None):
    titulo, Modelo, Form, _ = _catalogo(modelo)
    instancia = get_object_or_404(Modelo, pk=pk) if pk else None
    antes = instantanea(instancia) if instancia else {}
    form = Form(request.POST or None, instance=instancia)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            obj = form.save(commit=False)
            if hasattr(obj, "modificado_por"):
                obj.modificado_por = request.user
                if not pk:
                    obj.creado_por = request.user
            obj.save()
            form.save_m2m()
            despues = instantanea(obj)
            cambios = {k: [antes.get(k), v] for k, v in despues.items() if antes.get(k) != v and k not in ("modificado_en", "creado_en")}
            registrar(Accion.CONFIG, modelo, obj.pk, f"{'Modificación' if pk else 'Alta'} en {titulo}: {obj}", cambios, request.user)
        messages.success(request, "Cambios guardados.")
        return redirect("catalogos:lista", modelo=modelo)
    return render(request, "catalogos/form.html", {"form": form, "titulo": titulo, "clave": modelo, "obj": instancia})
