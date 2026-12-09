from django import forms

from apps.core.forms import BootstrapMixin, FechaInput

from .models import Agenda


class NuevoTurnoForm(BootstrapMixin, forms.Form):
    agenda = forms.ModelChoiceField(Agenda.objects.filter(activo=True))
    fecha = forms.DateField(widget=FechaInput())
    hora = forms.TimeField(widget=forms.TimeInput(format="%H:%M", attrs={"type": "time"}))
    documento = forms.CharField(label="DNI del ciudadano", max_length=20)
    tramite = forms.CharField(label="Número de trámite (opcional)", max_length=20, required=False)
    observaciones = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}))


class ReprogramarForm(BootstrapMixin, forms.Form):
    fecha = forms.DateField(widget=FechaInput())
    hora = forms.TimeField(widget=forms.TimeInput(format="%H:%M", attrs={"type": "time"}))
