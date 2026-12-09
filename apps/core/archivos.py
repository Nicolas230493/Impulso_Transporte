"""Almacenamiento privado de archivos (RN-DOC-01, SEC-11 a SEC-15)."""

import hashlib
import re
import unicodedata
import uuid
from pathlib import Path

import magic
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.utils import timezone

from .models import Archivo

TIPOS_PERMITIDOS = {
    "application/pdf": {".pdf"},
    "image/jpeg": {".jpg", ".jpeg"},
    "image/png": {".png"},
}
TIPOS_IMAGEN = {"image/jpeg", "image/png"}


def almacenamiento() -> FileSystemStorage:
    return FileSystemStorage(
        location=str(settings.DOCUMENTOS_ROOT),
        base_url=None,
        file_permissions_mode=0o640,
        directory_permissions_mode=0o750,
    )


def sanitizar_nombre(nombre: str) -> str:
    nombre = unicodedata.normalize("NFKD", Path(nombre or "archivo").name)
    nombre = nombre.encode("ascii", "ignore").decode()
    nombre = re.sub(r"[^A-Za-z0-9._-]+", "_", nombre).strip("._") or "archivo"
    return nombre[:120]


def validar(subido, tipos: dict[str, set[str]] | None = None) -> tuple[str, str]:
    """Valida tamaño, extensión y tipo real por contenido. Devuelve (mime, sha256)."""
    tipos = tipos or TIPOS_PERMITIDOS
    if subido.size > settings.DOCUMENTOS_MAX_BYTES:
        raise ValidationError("El archivo supera el máximo de 10 MB.")
    if subido.size == 0:
        raise ValidationError("El archivo está vacío.")
    extension = Path(subido.name or "").suffix.lower()
    extensiones = set().union(*tipos.values())
    if extension not in extensiones:
        raise ValidationError("Formato no permitido. Solo se aceptan PDF, JPG o PNG.")
    subido.seek(0)
    cabecera = subido.read(4096)
    mime = magic.from_buffer(cabecera, mime=True)
    if mime not in tipos or extension not in tipos[mime]:
        raise ValidationError("El contenido del archivo no corresponde a un PDF, JPG o PNG válido.")
    subido.seek(0)
    h = hashlib.sha256()
    for bloque in subido.chunks():
        h.update(bloque)
    subido.seek(0)
    return mime, h.hexdigest()


def guardar(subido, *, propietario_tipo: str, propietario_id: int | None, usuario, es_sensible: bool = False) -> Archivo:
    mime, sha = validar(subido)
    identificador = uuid.uuid4()
    extension = sorted(TIPOS_PERMITIDOS[mime])[0] if mime != "image/jpeg" else ".jpg"
    ruta = f"{timezone.now():%Y/%m}/{uuid.uuid4().hex}{extension}"
    nombre_guardado = almacenamiento().save(ruta, subido)
    return Archivo.objects.create(
        uuid=identificador,
        archivo=nombre_guardado,
        nombre_original=sanitizar_nombre(subido.name),
        mime_type=mime,
        tamanio_bytes=subido.size,
        sha256=sha,
        es_sensible=es_sensible,
        propietario_tipo=propietario_tipo,
        propietario_id=propietario_id,
        subido_por=usuario,
    )


def ruta_absoluta(archivo: Archivo) -> Path:
    return Path(almacenamiento().path(archivo.archivo.name))
