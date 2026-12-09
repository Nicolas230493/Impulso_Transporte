from django import forms

from apps.core.forms import BootstrapMixin, FechaInput

from .models import Ciudadano


class CiudadanoForm(BootstrapMixin, forms.ModelForm):
    foto_archivo = forms.FileField(label="Foto (JPG o PNG, opcional)", required=False)

    class Meta:
        model = Ciudadano
        fields = [
            "tipo_documento",
            "numero_documento",
            "sexo",
            "apellido",
            "nombre",
            "fecha_nacimiento",
            "nacionalidad",
            "telefono",
            "email",
            "domicilio_calle",
            "domicilio_numero",
            "domicilio_piso_depto",
            "localidad",
            "provincia",
            "codigo_postal",
            "grupo_sanguineo",
            "donante_organos",
            "observaciones",
        ]
        widgets = {"fecha_nacimiento": FechaInput(), "observaciones": forms.Textarea(attrs={"rows": 2})}
        labels = {
            "tipo_documento": "Tipo de documento",
            "numero_documento": "Número de documento",
            "fecha_nacimiento": "Fecha de nacimiento",
            "domicilio_calle": "Calle",
            "domicilio_numero": "Número",
            "domicilio_piso_depto": "Piso / depto.",
            "codigo_postal": "Código postal",
            "grupo_sanguineo": "Grupo sanguíneo",
            "donante_organos": "Donante de órganos",
        }

    def __init__(self, *args, mostrar_salud: bool = True, **kwargs):
        super().__init__(*args, **kwargs)
        if not mostrar_salud:
            self.fields.pop("grupo_sanguineo")
            self.fields.pop("donante_organos")
