import datetime as dt
import re

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.auditoria.services import instantanea, registrar_creacion, registrar_modificacion
from apps.core import archivos, permisos
from apps.core.excepciones import ErrorNegocio

from .models import Ciudadano


def normalizar_documento(tipo: str, numero: str) -> str:
    """RN-CIU-02: DNI sin puntos ni espacios, solo dígitos, 7 u 8 dígitos."""
    numero = (numero or "").strip().upper()
    if tipo == Ciudadano.TipoDocumento.DNI:
        limpio = re.sub(r"[.\s-]", "", numero)
        if not re.fullmatch(r"\d{7,8}", limpio):
            raise ValidationError("El DNI debe tener 7 u 8 dígitos.")
        return limpio
    limpio = re.sub(r"\s", "", numero)
    if not re.fullmatch(r"[A-Z0-9.-]{3,20}", limpio):
        raise ValidationError("Número de documento inválido.")
    return limpio


def validar_fecha_nacimiento(fecha: dt.date) -> None:
    hoy = dt.date.today()
    if fecha > hoy:
        raise ValidationError("La fecha de nacimiento no puede ser futura.")
    if hoy.year - fecha.year > 120:
        raise ValidationError("La edad no puede superar los 120 años.")


def buscar_por_documento(tipo: str, numero: str) -> Ciudadano | None:
    try:
        numero = normalizar_documento(tipo, numero)
    except ValidationError:
        return None
    return Ciudadano.objects.filter(tipo_documento=tipo, numero_documento=numero).first()


@transaction.atomic
def crear_ciudadano(usuario, datos: dict, foto=None) -> Ciudadano:
    permisos.exigir(usuario, "ciudadano.editar")
    datos = dict(datos)
    datos["numero_documento"] = normalizar_documento(datos["tipo_documento"], datos["numero_documento"])
    validar_fecha_nacimiento(datos["fecha_nacimiento"])
    existente = Ciudadano.objects.filter(tipo_documento=datos["tipo_documento"], numero_documento=datos["numero_documento"]).first()
    if existente:
        raise ErrorNegocio(f"Ya existe un ciudadano con ese documento: {existente.nombre_completo}.", "CIUDADANO_DUPLICADO")
    ciudadano = Ciudadano(**datos, creado_por=usuario, modificado_por=usuario)
    try:
        with transaction.atomic():
            ciudadano.save()
    except IntegrityError as e:  # carrera entre dos altas simultáneas
        raise ErrorNegocio("Ya existe un ciudadano con ese documento.", "CIUDADANO_DUPLICADO") from e
    if foto:
        _guardar_foto(ciudadano, foto, usuario)
    registrar_creacion(ciudadano, "ciudadano", f"Alta de ciudadano {ciudadano}", usuario)
    return ciudadano


@transaction.atomic
def actualizar_ciudadano(usuario, ciudadano: Ciudadano, datos: dict, foto=None) -> Ciudadano:
    permisos.exigir(usuario, "ciudadano.editar")
    ciudadano = Ciudadano.objects.select_for_update().get(pk=ciudadano.pk)
    antes = instantanea(ciudadano)
    datos = dict(datos)
    if "numero_documento" in datos:
        datos["numero_documento"] = normalizar_documento(datos.get("tipo_documento", ciudadano.tipo_documento), datos["numero_documento"])
        dup = Ciudadano.objects.filter(
            tipo_documento=datos.get("tipo_documento", ciudadano.tipo_documento), numero_documento=datos["numero_documento"]
        ).exclude(pk=ciudadano.pk)
        if dup.exists():
            raise ErrorNegocio("Ya existe otro ciudadano con ese documento.", "CIUDADANO_DUPLICADO")
    if "fecha_nacimiento" in datos:
        validar_fecha_nacimiento(datos["fecha_nacimiento"])
    for campo, valor in datos.items():
        setattr(ciudadano, campo, valor)
    ciudadano.modificado_por = usuario
    ciudadano.save()
    if foto:
        _guardar_foto(ciudadano, foto, usuario)
    registrar_modificacion(ciudadano, "ciudadano", antes, f"Modificación de ciudadano {ciudadano}", usuario)
    return ciudadano


def _guardar_foto(ciudadano: Ciudadano, foto, usuario) -> None:
    mime, _ = archivos.validar(foto)
    if mime not in archivos.TIPOS_IMAGEN:
        raise ValidationError("La foto debe ser JPG o PNG.")
    ciudadano.foto = archivos.guardar(foto, propietario_tipo="foto", propietario_id=ciudadano.pk, usuario=usuario)
    ciudadano.save(update_fields=["foto"])
