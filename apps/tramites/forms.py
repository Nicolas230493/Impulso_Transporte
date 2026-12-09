from django import forms

from apps.catalogos.models import Categoria, TipoTramite
from apps.core.forms import BootstrapMixin, FechaInput
from apps.licencias.models import Licencia

from .models import Estado


class NuevoTramiteForm(BootstrapMixin, forms.Form):
    tipo_tramite = forms.ModelChoiceField(TipoTramite.objects.filter(activo=True), label="Tipo de trámite")
    categorias = forms.ModelMultipleChoiceField(
        Categoria.objects.filter(activo=True), required=False, widget=forms.CheckboxSelectMultiple, label="Categorías solicitadas"
    )
    licencia_previa = forms.ModelChoiceField(Licencia.objects.none(), required=False, label="Licencia previa (registrada en el sistema)")
    licencia_previa_numero_externo = forms.CharField(
        max_length=50, required=False, label="Número de licencia previa (si no está en el sistema)"
    )
    antiguedad_declarada_desde = forms.DateField(
        required=False,
        widget=FechaInput(),
        label="Antigüedad declarada desde",
        help_text="Solo si la licencia previa no está en el sistema y la categoría exige antigüedad.",
    )
    motivo = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}), label="Motivo / observaciones")
    denuncia_numero = forms.CharField(max_length=50, required=False, label="Número de denuncia (robo o extravío)")

    def __init__(self, *args, ciudadano=None, **kwargs):
        super().__init__(*args, **kwargs)
        if ciudadano is not None:
            self.fields["licencia_previa"].queryset = Licencia.objects.filter(
                ciudadano=ciudadano, estado__in=[Licencia.Estado.VIGENTE, Licencia.Estado.VENCIDA]
            )


class EditarTramiteForm(BootstrapMixin, forms.Form):
    version = forms.IntegerField(widget=forms.HiddenInput)
    categorias = forms.ModelMultipleChoiceField(Categoria.objects.filter(activo=True), required=False, widget=forms.CheckboxSelectMultiple)
    licencia_previa_numero_externo = forms.CharField(max_length=50, required=False, label="Número de licencia previa externa")
    motivo = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}))
    denuncia_numero = forms.CharField(max_length=50, required=False, label="Número de denuncia")


class FiltroTramitesForm(BootstrapMixin, forms.Form):
    estado = forms.ChoiceField(choices=[("", "Todos los estados")] + list(Estado.choices), required=False)
    tipo = forms.ModelChoiceField(TipoTramite.objects.all(), required=False, empty_label="Todos los tipos", to_field_name="codigo")
    desde = forms.DateField(required=False, widget=FechaInput())
    hasta = forms.DateField(required=False, widget=FechaInput())
    operador = forms.IntegerField(required=False, widget=forms.HiddenInput)
    q = forms.CharField(required=False, label="Número, DNI o apellido")
