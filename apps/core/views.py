import mimetypes

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render

from apps.auditoria.services import Accion, registrar

from . import archivos, permisos
from .models import Archivo
from .policies import datos_sensibles


def salud(request):
    try:
        with connection.cursor() as c:
            c.execute("SELECT 1")
    except Exception:  # noqa: BLE001
        return JsonResponse({"estado": "error"}, status=503)
    return JsonResponse({"estado": "ok"})


def puede_descargar(usuario, archivo: Archivo) -> bool:
    """Política de objeto para /archivos/<uuid>/ (SEC-10)."""
    tipo = archivo.propietario_tipo
    if tipo == Archivo.Propietario.DOCUMENTO:
        from apps.tramites.models import DocumentoTramite

        doc = DocumentoTramite.objects.filter(pk=archivo.propietario_id).first()
        return doc is not None and datos_sensibles.puede_ver_documento(usuario, doc)
    if tipo == Archivo.Propietario.PAGO:
        return permisos.tiene(usuario, "pago.registrar") or permisos.tiene(usuario, "reporte.ver")
    if tipo == Archivo.Propietario.ENTREGA:
        return permisos.tiene(usuario, "entrega.registrar")
    if tipo == Archivo.Propietario.LICENCIA:
        return permisos.tiene(usuario, "licencia.registrar")
    if tipo == Archivo.Propietario.FOTO:
        return permisos.tiene(usuario, "ciudadano.ver") or permisos.tiene(usuario, "examen.registrar")
    return False


@login_required
def descargar_archivo(request, uuid):
    archivo = get_object_or_404(Archivo, uuid=uuid)
    if not puede_descargar(request.user, archivo):
        raise PermissionDenied
    registrar(
        Accion.DESCARGAR,
        "archivo",
        archivo.uuid,
        f"Descarga de {archivo.propietario_tipo} #{archivo.propietario_id}",
        {"sha256": [None, archivo.sha256]},
        request.user,
    )
    if archivo.es_sensible:
        registrar(Accion.VER_SENSIBLE, "archivo", archivo.uuid, "Acceso a documento sensible", usuario=request.user)
    vista_previa = request.GET.get("vista") == "1" and archivo.mime_type in archivos.TIPOS_IMAGEN
    disposicion = "inline" if vista_previa else "attachment"
    extension = mimetypes.guess_extension(archivo.mime_type) or ""
    nombre = archivo.nombre_original if archivo.nombre_original.endswith(extension) else archivo.nombre_original + extension
    if settings.ARCHIVOS_X_ACCEL:
        respuesta = HttpResponse(content_type=archivo.mime_type)
        respuesta["X-Accel-Redirect"] = settings.ARCHIVOS_X_ACCEL_PREFIJO + archivo.archivo.name
    else:
        ruta = archivos.ruta_absoluta(archivo)
        if not ruta.exists():
            raise Http404
        respuesta = FileResponse(open(ruta, "rb"), content_type=archivo.mime_type)  # noqa: SIM115
    respuesta["Content-Disposition"] = f'{disposicion}; filename="{nombre}"'
    respuesta["X-Content-Type-Options"] = "nosniff"
    respuesta["Cache-Control"] = "private, no-store"
    return respuesta


def error_403(request, exception=None):
    if request.path.startswith("/api/"):
        return JsonResponse({"ok": False, "error": {"codigo": "PERMISO", "mensaje": "No tenés permiso para esta acción."}}, status=403)
    return render(request, "errores/403.html", status=403)


def error_404(request, exception=None):
    if request.path.startswith("/api/"):
        return JsonResponse({"ok": False, "error": {"codigo": "NO_ENCONTRADO", "mensaje": "Recurso inexistente."}}, status=404)
    return render(request, "errores/404.html", status=404)


def error_500(request):
    if request.path.startswith("/api/"):
        return JsonResponse({"ok": False, "error": {"codigo": "ERROR_INTERNO", "mensaje": "Error interno."}}, status=500)
    return render(request, "errores/500.html", status=500)
