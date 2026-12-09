from django import forms
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.catalogos.models import Arancel
from apps.core import http
from apps.core.excepciones import ErrorNegocio
from apps.core.forms import BootstrapMixin, FechaInput
from apps.core.permisos import permiso_requerido
from apps.tramites.models import Tramite

from . import services
from .models import Pago


class PagoForm(BootstrapMixin, forms.Form):
    arancel = forms.ModelChoiceField(Arancel.objects.none(), label="Concepto (arancel vigente)")
    fecha_pago = forms.DateField(widget=FechaInput(), label="Fecha de pago")
    medio = forms.ChoiceField(choices=Pago.Medio.choices)
    numero_comprobante = forms.CharField(max_length=50, label="Número de comprobante")
    comprobante = forms.FileField(required=False, label="Comprobante (PDF/JPG/PNG, opcional)")

    def __init__(self, *args, tramite=None, **kwargs):
        super().__init__(*args, **kwargs)
        if tramite is not None:
            self.fields["arancel"].queryset = services.aranceles_del_tramite(tramite)
            self.fields["arancel"].label_from_instance = lambda a: (
                f"{a.concepto} — $ {a.monto:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
            )


@permiso_requerido("pago.registrar")
def nuevo(request, numero):
    tramite = get_object_or_404(Tramite.objects.select_related("ciudadano", "tipo_tramite"), numero=numero)
    form = PagoForm(request.POST or None, request.FILES or None, tramite=tramite, initial={"fecha_pago": timezone.localdate()})
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            pago = services.registrar_pago(
                request.user,
                tramite,
                d["arancel"],
                fecha_pago=d["fecha_pago"],
                medio=d["medio"],
                numero_comprobante=d["numero_comprobante"],
                comprobante=d.get("comprobante"),
            )
        except ErrorNegocio as e:
            form.add_error(None, e.mensaje)
        else:
            messages.success(request, f"Pago registrado: {pago.concepto}.")
            return redirect("tramites:detalle", numero=numero)
    return render(request, "pagos/nuevo.html", {"form": form, "t": tramite, "pendientes": services.conceptos_pendientes(tramite)})


@require_POST
@permiso_requerido("pago.anular")
def anular(request, pk):
    pago = get_object_or_404(Pago.objects.select_related("tramite"), pk=pk)
    services.anular_pago(request.user, pago, request.POST.get("motivo", ""))
    messages.success(request, "Pago anulado.")
    return redirect("tramites:detalle", numero=pago.tramite.numero)


@permiso_requerido("reporte.ver")
def lista(request):
    hoy = timezone.localdate()
    desde = http.fecha_param(request.GET.get("desde"), hoy.replace(day=1))
    hasta = http.fecha_param(request.GET.get("hasta"), hoy)
    qs = Pago.objects.filter(fecha_pago__range=(desde, hasta)).select_related("tramite", "registrado_por")
    total = qs.filter(estado=Pago.Estado.REGISTRADO).aggregate(t=Sum("monto"))["t"] or 0
    pagina = Paginator(qs, 50).get_page(request.GET.get("pagina"))
    return render(request, "pagos/lista.html", {"pagina": pagina, "desde": desde, "hasta": hasta, "total": total})


@permiso_requerido("pago.registrar")
def api_aranceles(request):
    tramite = get_object_or_404(Tramite, numero=request.GET.get("tramite", ""))
    return http.ok([{"id": a.pk, "concepto": a.concepto, "monto": str(a.monto)} for a in services.aranceles_del_tramite(tramite)])
