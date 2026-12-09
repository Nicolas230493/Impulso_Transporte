from django import forms
from django.contrib.auth import password_validation

from apps.core.forms import BootstrapMixin
from apps.core.permisos import ROLES

from .models import Usuario


class LoginForm(BootstrapMixin, forms.Form):
    username = forms.CharField(
        label="Usuario", max_length=150, widget=forms.TextInput(attrs={"autofocus": True, "autocomplete": "username"})
    )
    password = forms.CharField(label="Contraseña", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))


class CodigoOTPForm(BootstrapMixin, forms.Form):
    codigo = forms.RegexField(
        label="Código de 6 dígitos",
        regex=r"^\d{6}$",
        widget=forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "one-time-code", "autofocus": True}),
        error_messages={"invalid": "Ingresá los 6 dígitos de la aplicación."},
    )


class CambioPasswordForm(BootstrapMixin, forms.Form):
    actual = forms.CharField(label="Contraseña actual", strip=False, widget=forms.PasswordInput)
    nueva = forms.CharField(
        label="Nueva contraseña",
        strip=False,
        widget=forms.PasswordInput,
        help_text="Mínimo 10 caracteres; no puede ser común, solo numérica ni parecida a tus datos.",
    )
    repetir = forms.CharField(label="Repetir nueva contraseña", strip=False, widget=forms.PasswordInput)

    def __init__(self, usuario, *args, **kwargs):
        self.usuario = usuario
        super().__init__(*args, **kwargs)

    def clean_actual(self):
        if not self.usuario.check_password(self.cleaned_data["actual"]):
            raise forms.ValidationError("La contraseña actual no es correcta.")
        return self.cleaned_data["actual"]

    def clean(self):
        datos = super().clean()
        nueva, repetir = datos.get("nueva"), datos.get("repetir")
        if nueva and repetir and nueva != repetir:
            self.add_error("repetir", "Las contraseñas no coinciden.")
        if nueva:
            if datos.get("actual") == nueva:
                self.add_error("nueva", "La nueva contraseña debe ser distinta de la actual.")
            try:
                password_validation.validate_password(nueva, self.usuario)
            except forms.ValidationError as e:
                self.add_error("nueva", e)
        return datos


class UsuarioForm(BootstrapMixin, forms.ModelForm):
    roles = forms.MultipleChoiceField(choices=[(r, r) for r in ROLES], widget=forms.CheckboxSelectMultiple, required=False)

    class Meta:
        model = Usuario
        fields = ["username", "first_name", "last_name", "email", "tipo_documento", "numero_documento", "is_active"]
        labels = {
            "username": "Usuario",
            "is_active": "Activo",
            "tipo_documento": "Tipo de documento",
            "numero_documento": "Número de documento",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["roles"].initial = self.instance.roles
        else:
            self.fields.pop("is_active")
