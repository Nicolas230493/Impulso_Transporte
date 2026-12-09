from django import forms

from apps.catalogos.models import Categoria
from apps.core.forms import BootstrapMixin

from .models import Examen


class ExamenForm(BootstrapMixin, forms.Form):
    tipo = forms.ChoiceField(choices=Examen.Tipo.choices)
    categoria = forms.ModelChoiceField(Categoria.objects.none(), required=False, label="Categoría (solo práctico)")
    resultado = forms.ChoiceField(choices=Examen.Resultado.choices)
    puntaje = forms.DecimalField(required=False, min_value=0, max_value=100, decimal_places=2, label="Puntaje (teórico)")
    restricciones = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
        label="Restricciones para la licencia (solo psicofísico apto con restricciones)",
        help_text="No registrar diagnósticos (V-12).",
    )
    observaciones = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}))
    turno = forms.IntegerField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, tramite=None, tipos=None, **kwargs):
        super().__init__(*args, **kwargs)
        if tramite is not None:
            self.fields["categoria"].queryset = Categoria.objects.filter(tramitecategoria__tramite=tramite)
        if tipos:
            self.fields["tipo"].choices = [(t, Examen.Tipo(t).label) for t in tipos]


class AnularExamenForm(BootstrapMixin, forms.Form):
    motivo = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}))
