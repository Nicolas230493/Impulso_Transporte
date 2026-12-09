"""Pagos (§8.4). El cobro lo hace la caja municipal; aquí se registra el comprobante."""

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.auditoria.services import Accion, registrar
from apps.catalogos.services import aranceles_vigentes
from apps.core import archivos, permisos
from apps.core.excepciones import ErrorNegocio, EstadoInvalido

from .models import Pago


def aranceles_del_tramite(tramite, fecha=None):
    fecha = fecha or timezone.localdate()
    cats = list(tramite.categorias.values_list("categoria_id", flat=True))
    return aranceles_vigentes(tramite.tipo_tramite, cats, fecha)


def conceptos_pendientes(tramite) -> list:
    """RN-PAG-04: conceptos vigentes del tipo de trámite sin pago registrado."""
    pagados = {c.lower() for c in tramite.pagos.filter(estado=Pago.Estado.REGISTRADO).values_list("concepto", flat=True)}
    pagados_ids = set(tramite.pagos.filter(estado=Pago.Estado.REGISTRADO).values_list("arancel_id", flat=True))
    return [a for a in aranceles_del_tramite(tramite) if a.pk not in pagados_ids and a.concepto.lower() not in pagados]


@transaction.atomic
def registrar_pago(usuario, tramite, arancel, *, fecha_pago, medio: str, numero_comprobante: str, comprobante=None) -> Pago:
    permisos.exigir(usuario, "pago.registrar")
    from apps.tramites.models import Tramite

    tramite = Tramite.objects.select_for_update().get(pk=tramite.pk)
    if tramite.es_final:
        raise EstadoInvalido("El trámite está cerrado.")
    if fecha_pago > timezone.localdate():
        raise ErrorNegocio("La fecha de pago no puede ser futura.")
    vigentes = {a.pk: a for a in aranceles_del_tramite(tramite, fecha_pago)}
    if arancel.pk not in vigentes:  # RN-PAG-01
        raise ErrorNegocio("El arancel no está vigente para este trámite a la fecha de pago.", "ARANCEL_NO_VIGENTE")
    numero = (numero_comprobante or "").strip().upper()
    if not numero:
        raise ErrorNegocio("El número de comprobante es obligatorio.")
    if Pago.objects.filter(medio=medio, numero_comprobante=numero, estado=Pago.Estado.REGISTRADO).exists():
        raise ErrorNegocio("Ese número de comprobante ya fue registrado.", "COMPROBANTE_DUPLICADO")  # RN-PAG-02
    try:
        with transaction.atomic():
            pago = Pago.objects.create(
                tramite=tramite,
                arancel=arancel,
                concepto=arancel.concepto,
                monto=arancel.monto,
                fecha_pago=fecha_pago,
                medio=medio,
                numero_comprobante=numero,
                registrado_por=usuario,
                creado_por=usuario,
                modificado_por=usuario,
            )
    except IntegrityError as e:
        raise ErrorNegocio("Ese número de comprobante ya fue registrado.", "COMPROBANTE_DUPLICADO") from e
    if comprobante:
        pago.comprobante_archivo = archivos.guardar(comprobante, propietario_tipo="pago", propietario_id=pago.pk, usuario=usuario)
        pago.save(update_fields=["comprobante_archivo"])
    from django.db.models import F

    Tramite.objects.filter(pk=tramite.pk).update(ultima_actividad=timezone.now(), version=F("version") + 1)
    registrar(
        Accion.CREAR,
        "pago",
        pago.pk,
        f"{tramite.numero}: pago {pago.concepto} $ {pago.monto}",
        {"concepto": [None, pago.concepto], "monto": [None, str(pago.monto)], "medio": [None, medio], "numero_comprobante": [None, numero]},
        usuario,
    )
    return pago


@transaction.atomic
def anular_pago(usuario, pago: Pago, motivo: str) -> Pago:
    """RN-PAG-03: no se edita; se anula con motivo."""
    permisos.exigir(usuario, "pago.anular")
    pago = Pago.objects.select_for_update(of=("self",)).select_related("tramite").get(pk=pago.pk)
    if pago.estado == Pago.Estado.ANULADO:
        raise EstadoInvalido("El pago ya está anulado.")
    if not (motivo or "").strip():
        raise ErrorNegocio("El motivo de anulación es obligatorio.")
    pago.estado = Pago.Estado.ANULADO
    pago.motivo_anulacion = motivo.strip()
    pago.anulado_por = usuario
    pago.anulado_en = timezone.now()
    pago.modificado_por = usuario
    pago.save()
    registrar(
        Accion.ANULAR,
        "pago",
        pago.pk,
        f"{pago.tramite.numero}: pago anulado",
        {"estado": [Pago.Estado.REGISTRADO, Pago.Estado.ANULADO], "motivo_anulacion": [None, motivo.strip()]},
        usuario,
    )
    return pago
