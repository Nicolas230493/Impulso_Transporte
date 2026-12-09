from django import forms

from apps.catalogos.models import Categoria
from apps.ciudadanos.models import Ciudadano
from apps.core.forms import BootstrapMixin, FechaInput


class LicenciaForm(BootstrapMixin, forms.Form):
    version = forms.IntegerField(widget=forms.HiddenInput)
    numero_oficial = forms.CharField(max_length=50, label="Número oficial (sistema nacional)")
    fecha_emision = forms.DateField(widget=FechaInput(), label="Fecha de emisión")
    fecha_vencimiento = forms.DateField(
        widget=FechaInput(),
        required=False,
        label="Fecha de vencimiento",
        help_text="Se propone según las reglas de vigencia. Si la modificás, explicá el motivo.",
    )
    comentario_vencimiento = forms.CharField(required=False, label="Motivo del cambio de vencimiento")


class LicenciaHistoricaForm(BootstrapMixin, forms.Form):
    documento = forms.CharField(max_length=20, label="DNI del titular")
    numero_oficial = forms.CharField(max_length=50, label="Número oficial")
    fecha_emision = forms.DateField(widget=FechaInput())
    fecha_vencimiento = forms.DateField(widget=FechaInput())
    categorias = forms.ModelMultipleChoiceField(Categoria.objects.filter(activo=True), widget=forms.CheckboxSelectMultiple)
    respaldo = forms.FileField(required=False, label="Respaldo (copia de la licencia)")


class EntregaForm(BootstrapMixin, forms.Form):
    receptor_es_titular = forms.TypedChoiceField(
        choices=[("1", "El titular"), ("0", "Un tercero autorizado")],
        coerce=lambda v: v == "1",
        widget=forms.RadioSelect,
        initial="1",
        label="Retira",
    )
    receptor_tipo_documento = forms.ChoiceField(
        choices=Ciudadano.TipoDocumento.choices, required=False, label="Tipo de documento del tercero"
    )
    receptor_numero_documento = forms.CharField(max_length=20, required=False, label="Documento del tercero")
    receptor_nombre_completo = forms.CharField(max_length=200, required=False, label="Nombre completo del tercero")
    autorizacion = forms.FileField(required=False, label="Autorización escrita firmada")
    observaciones = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}))
