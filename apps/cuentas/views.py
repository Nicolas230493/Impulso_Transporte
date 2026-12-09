import base64
from io import BytesIO

import qrcode
import qrcode.image.svg
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from django_otp import login as otp_login
from django_otp import user_has_device
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.auditoria.services import Accion, registrar
from apps.core.excepciones import ErrorNegocio
from apps.core.permisos import permiso_requerido

from . import services
from .forms import CambioPasswordForm, CodigoOTPForm, LoginForm, UsuarioForm
from .models import Usuario

MENSAJE_GENERICO = "Usuario o contraseña incorrectos."


def _render_login(request, form=None, error=None, status=200):
    return render(request, "cuentas/login.html", {"form": form or LoginForm(), "error": error}, status=status)


def respuesta_bloqueo(request, credentials=None, *args, **kwargs):
    """SEC-04: un usuario bloqueado ve exactamente el mismo mensaje que una credencial inválida."""
    return _render_login(request, LoginForm(request.POST or None), MENSAJE_GENERICO)


def login_view(request):
    if request.user.is_authenticated and request.user.is_verified():
        return redirect("/")
    form = LoginForm(request.POST or None)
    if request.method == "POST":
        if form.is_valid():
            usuario = authenticate(request, username=form.cleaned_data["username"], password=form.cleaned_data["password"])
            if usuario is not None:
                login(request, usuario)  # rota la clave de sesión
                if user_has_device(usuario, confirmed=True):
                    return redirect("cuentas:login_2fa")
                return redirect("/")
        return _render_login(request, form, MENSAJE_GENERICO)
    return _render_login(request, form)


@login_required
def login_2fa(request):
    if request.user.is_verified():
        return redirect("/")
    if not user_has_device(request.user, confirmed=True):
        return redirect("cuentas:configurar_2fa")
    form = CodigoOTPForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        for dispositivo in TOTPDevice.objects.filter(user=request.user, confirmed=True):
            if dispositivo.verify_token(form.cleaned_data["codigo"]):
                otp_login(request, dispositivo)
                return redirect(request.GET.get("next") if _seguro(request.GET.get("next")) else "/")
        registrar(Accion.LOGIN_FALLIDO, "usuario", request.user.pk, "Código 2FA incorrecto", usuario=request.user)
        form.add_error("codigo", "Código incorrecto o vencido.")
    return render(request, "cuentas/login_2fa.html", {"form": form})


def _seguro(url: str | None) -> bool:
    return bool(url) and url.startswith("/") and not url.startswith("//")


def _qr_data_uri(texto: str) -> str:
    img = qrcode.make(texto, image_factory=qrcode.image.svg.SvgPathImage, box_size=8)
    salida = BytesIO()
    img.save(salida)
    return "data:image/svg+xml;base64," + base64.b64encode(salida.getvalue()).decode()


@login_required
def configurar_2fa(request):
    usuario = request.user
    if user_has_device(usuario, confirmed=True) and not usuario.is_verified():
        return redirect("cuentas:login_2fa")
    dispositivo = TOTPDevice.objects.filter(user=usuario, confirmed=False).first()
    if dispositivo is None:
        dispositivo = TOTPDevice.objects.create(user=usuario, name="Aplicación autenticadora", confirmed=False)
    form = CodigoOTPForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if dispositivo.verify_token(form.cleaned_data["codigo"]):
            TOTPDevice.objects.filter(user=usuario, confirmed=True).delete()
            dispositivo.confirmed = True
            dispositivo.save()
            otp_login(request, dispositivo)
            registrar(Accion.CONFIG, "usuario", usuario.pk, "Alta de 2FA", usuario=usuario)
            messages.success(request, "Verificación en dos pasos activada.")
            return redirect("/")
        form.add_error("codigo", "Código incorrecto. Verificá la hora del teléfono e intentá de nuevo.")
    return render(
        request,
        "cuentas/configurar_2fa.html",
        {
            "form": form,
            "qr": _qr_data_uri(dispositivo.config_url),
            "clave": base64.b32encode(dispositivo.bin_key).decode(),
        },
    )


@require_POST
def logout_view(request):
    logout(request)
    return redirect("cuentas:login")


@login_required
def cambiar_password(request):
    form = CambioPasswordForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        services.cambiar_password_propia(request.user, form.cleaned_data["nueva"])
        update_session_auth_hash(request, request.user)
        services.cerrar_sesiones(request.user, excepto=request.session.session_key)
        messages.success(request, "Contraseña actualizada.")
        return redirect("/")
    return render(request, "cuentas/cambiar_password.html", {"form": form})


# --- Administración de usuarios ---------------------------------------------------------


@permiso_requerido("usuario.gestionar")
def usuarios_lista(request):
    usuarios = Usuario.objects.prefetch_related("groups").order_by("-is_active", "last_name")
    return render(request, "cuentas/usuarios_lista.html", {"usuarios": usuarios})


@permiso_requerido("usuario.gestionar")
def usuario_nuevo(request):
    form = UsuarioForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        datos = {k: v for k, v in form.cleaned_data.items() if k != "roles"}
        try:
            usuario, clave = services.crear_usuario(request.user, datos, set(form.cleaned_data["roles"]))
        except ErrorNegocio as e:
            form.add_error(None, e.mensaje)
        else:
            return render(request, "cuentas/clave_temporal.html", {"usuario": usuario, "clave": clave})
    return render(request, "cuentas/usuario_form.html", {"form": form, "titulo": "Nuevo usuario"})


@permiso_requerido("usuario.gestionar")
def usuario_editar(request, pk: int):
    usuario = get_object_or_404(Usuario, pk=pk)
    form = UsuarioForm(request.POST or None, instance=Usuario.objects.get(pk=pk))
    if request.method == "POST" and form.is_valid():
        datos = {k: v for k, v in form.cleaned_data.items() if k != "roles"}
        try:
            services.actualizar_usuario(request.user, usuario, datos, set(form.cleaned_data["roles"]))
        except ErrorNegocio as e:
            form.add_error(None, e.mensaje)
        else:
            messages.success(request, "Usuario actualizado.")
            return redirect("cuentas:usuarios")
    return render(request, "cuentas/usuario_form.html", {"form": form, "titulo": f"Editar {usuario}", "objetivo": usuario})


@require_POST
@permiso_requerido("usuario.gestionar")
def usuario_reset_password(request, pk: int):
    usuario = get_object_or_404(Usuario, pk=pk)
    try:
        clave = services.restablecer_password(request.user, usuario)
    except ErrorNegocio as e:
        messages.error(request, e.mensaje)
        return redirect("cuentas:usuarios")
    return render(request, "cuentas/clave_temporal.html", {"usuario": usuario, "clave": clave})


@require_POST
@permiso_requerido("usuario.gestionar")
def usuario_reset_2fa(request, pk: int):
    usuario = get_object_or_404(Usuario, pk=pk)
    if usuario.pk == request.user.pk:
        raise PermissionDenied
    services.restablecer_2fa(request.user, usuario)
    messages.success(request, f"Se restableció el 2FA de {usuario}. Deberá configurarlo al ingresar.")
    return redirect("cuentas:usuarios")


@require_POST
@permiso_requerido("usuario.gestionar")
def usuario_desactivar(request, pk: int):
    usuario = get_object_or_404(Usuario, pk=pk)
    try:
        services.desactivar(request.user, usuario)
        messages.success(request, f"{usuario} fue desactivado.")
    except ErrorNegocio as e:
        messages.error(request, e.mensaje)
    return redirect("cuentas:usuarios")
