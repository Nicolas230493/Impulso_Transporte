"""Licencias y entregas (§8.7)."""

import datetime as dt

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.auditoria.services import Accion, registrar, registrar_sistema
from apps.catalogos.services import regla_vigencia
from apps.ciudadanos.services import normalizar_documento
from apps.core import archivos, parametros, permisos
from apps.core.excepciones import ErrorNegocio, EstadoInvalido
from apps.tramites.models import Estado, Tramite, TramiteCategoria

from .models import Entrega, Licencia, LicenciaCategoria

L = Licencia.Estado


def _sumar_anios(fecha: dt.date, anios: int) -> dt.date:
    try:
        return fecha.replace(year=fecha.year + anios)
    except ValueError:  # 29/02
        return fecha.replace(year=fecha.year + anios, day=28)


def calcular_vencimiento(ciudadano, categorias, fecha_emision: dt.date, es_primera: bool) -> dt.date | None:
    """RN-LIC-03 / TU-16: la vigencia más restrictiva entre las categorías otorgadas. None = sin regla."""
    edad = ciudadano.edad(fecha_emision)
    anios = []
    for cat in categorias or [None]:
        regla = regla_vigencia(cat, edad, es_primera, fecha_emision)
        if regla is None:
            return None
        anios.append(regla.anios_vigencia)
    return _sumar_anios(fecha_emision, min(anios))


def propuesta_vencimiento(tramite: Tramite, fecha_emision: dt.date | None = None) -> dt.date | None:
    fecha_emision = fecha_emision or timezone.localdate()
    cats = [tc.categoria for tc in tramite.categorias.select_related("categoria").exclude(resultado=TramiteCategoria.Resultado.DENEGADA)]
    es_primera = not Licencia.objects.filter(ciudadano=tramite.ciudadano).exists()
    return calcular_vencimiento(tramite.ciudadano, cats, fecha_emision, es_primera)


def _restricciones_psicofisico(tramite: Tramite) -> str:
    from apps.examenes.models import Examen

    ultimo = (
        Examen.objects.filter(
            tramite=tramite, tipo=Examen.Tipo.PSICOFISICO, anulado=False, resultado=Examen.Resultado.APTO_CON_RESTRICCIONES
        )
        .order_by("-fecha")
        .first()
    )
    return ultimo.restricciones if ultimo else ""  # RN-EXA-07


def _reemplazar_vigente(ciudadano, usuario) -> Licencia | None:
    anterior = Licencia.objects.select_for_update().filter(ciudadano=ciudadano, estado=L.VIGENTE).first()
    if anterior:  # RN-LIC-02
        anterior.estado = L.REEMPLAZADA
        anterior.modificado_por = usuario
        anterior.save(update_fields=["estado", "modificado_por", "modificado_en"])
        registrar(
            Accion.MODIFICAR,
            "licencia",
            anterior.pk,
            f"Licencia {anterior.numero_oficial} reemplazada",
            {"estado": [L.VIGENTE, L.REEMPLAZADA]},
            usuario,
        )
    return anterior


def _validar_numero(numero: str) -> str:
    numero = (numero or "").strip().upper()
    if not numero:
        raise ErrorNegocio("El número oficial de la licencia es obligatorio.", "NUMERO_OBLIGATORIO")  # RN-LIC-01
    if Licencia.objects.filter(numero_oficial=numero).exists():
        raise ErrorNegocio("Ya existe una licencia con ese número oficial.", "NUMERO_DUPLICADO")
    return numero


@transaction.atomic
def registrar_licencia(
    usuario,
    tramite: Tramite,
    *,
    numero_oficial: str,
    fecha_emision: dt.date,
    fecha_vencimiento: dt.date | None = None,
    comentario_vencimiento: str = "",
    version=None,
) -> Licencia:
    permisos.exigir(usuario, "licencia.registrar")
    tramite = Tramite.objects.select_for_update(of=("self",)).select_related("ciudadano", "tipo_tramite").get(pk=tramite.pk)
    if tramite.estado != Estado.APROBADO:
        raise EstadoInvalido("La licencia se registra cuando el trámite está Aprobado.")
    if version is not None and tramite.version != int(version):
        from apps.core.excepciones import ConflictoConcurrencia

        raise ConflictoConcurrencia()
    if fecha_emision > timezone.localdate():
        raise ErrorNegocio("La fecha de emisión no puede ser futura.")
    numero = _validar_numero(numero_oficial)
    propuesta = propuesta_vencimiento(tramite, fecha_emision)
    if fecha_vencimiento is None:
        if propuesta is None:  # TU-16
            raise ErrorNegocio("No hay regla de vigencia aplicable: ingresá el vencimiento que figura en el carnet.", "VENCIMIENTO_MANUAL")
        fecha_vencimiento = propuesta
    manual = propuesta is None or fecha_vencimiento != propuesta
    if manual and not comentario_vencimiento.strip():
        raise ErrorNegocio("Indicá por qué el vencimiento difiere del propuesto.", "COMENTARIO_VENCIMIENTO")
    if fecha_vencimiento <= fecha_emision:
        raise ErrorNegocio("El vencimiento debe ser posterior a la emisión.")

    anterior = _reemplazar_vigente(tramite.ciudadano, usuario)
    try:
        with transaction.atomic():
            licencia = Licencia.objects.create(
                ciudadano=tramite.ciudadano,
                tramite=tramite,
                numero_oficial=numero,
                fecha_emision=fecha_emision,
                fecha_vencimiento=fecha_vencimiento,
                restricciones=_restricciones_psicofisico(tramite),
                estado=L.VIGENTE,
                reemplaza_a=anterior or tramite.licencia_previa,
                registrada_por=usuario,
                creado_por=usuario,
                modificado_por=usuario,
            )
    except IntegrityError as e:
        raise ErrorNegocio("No se pudo registrar la licencia (número duplicado o licencia vigente existente).") from e

    previas = {}
    if anterior or tramite.licencia_previa:
        base = anterior or tramite.licencia_previa
        previas = {lc.categoria_id: lc.fecha_otorgamiento_original for lc in base.categorias.all()}
    otorgadas = [
        tc.categoria for tc in tramite.categorias.filter(resultado=TramiteCategoria.Resultado.OTORGADA).select_related("categoria")
    ]
    ids_otorgadas = {c.pk for c in otorgadas}
    filas = [
        LicenciaCategoria(licencia=licencia, categoria=c, fecha_otorgamiento_original=previas.get(c.pk, fecha_emision)) for c in otorgadas
    ]
    # Ampliación / renovación: la nueva licencia conserva las categorías previas.
    filas += [
        LicenciaCategoria(licencia=licencia, categoria_id=cid, fecha_otorgamiento_original=f)
        for cid, f in previas.items()
        if cid not in ids_otorgadas
    ]
    LicenciaCategoria.objects.bulk_create(filas)

    registrar(
        Accion.CREAR,
        "licencia",
        licencia.pk,
        f"{tramite.numero}: licencia {numero} registrada",
        {
            "numero_oficial": [None, numero],
            "fecha_emision": [None, str(fecha_emision)],
            "fecha_vencimiento": [None, str(fecha_vencimiento)],
            "restricciones": [None, licencia.restricciones],
        },
        usuario,
    )
    if manual:
        registrar(
            Accion.MODIFICAR,
            "licencia",
            licencia.pk,
            f"Vencimiento ingresado manualmente: {comentario_vencimiento.strip()[:150]}",
            {"fecha_vencimiento": [str(propuesta) if propuesta else None, str(fecha_vencimiento)]},
            usuario,
        )

    from apps.tramites.services import cambiar_estado

    cambiar_estado(tramite, Estado.LISTO_PARA_ENTREGA, usuario, f"Licencia {numero} registrada")
    return licencia


@transaction.atomic
def registrar_licencia_historica(
    usuario,
    ciudadano,
    *,
    numero_oficial: str,
    fecha_emision: dt.date,
    fecha_vencimiento: dt.date,
    categorias: list,
    fechas_otorgamiento: dict | None = None,
    respaldo=None,
) -> Licencia:
    """RN-LIC-07: licencias previas al sistema, para habilitar renovaciones."""
    permisos.exigir(usuario, "licencia.registrar")
    numero = _validar_numero(numero_oficial)
    if fecha_vencimiento <= fecha_emision:
        raise ErrorNegocio("El vencimiento debe ser posterior a la emisión.")
    if not categorias:
        raise ErrorNegocio("Indicá al menos una categoría.")
    hoy = timezone.localdate()
    estado = L.VIGENTE if fecha_vencimiento >= hoy else L.VENCIDA
    if estado == L.VIGENTE and Licencia.objects.filter(ciudadano=ciudadano, estado=L.VIGENTE).exists():
        raise ErrorNegocio("El ciudadano ya tiene una licencia vigente en el sistema.")
    licencia = Licencia.objects.create(
        ciudadano=ciudadano,
        numero_oficial=numero,
        fecha_emision=fecha_emision,
        fecha_vencimiento=fecha_vencimiento,
        estado=estado,
        registrada_por=usuario,
        carga_historica=True,
        creado_por=usuario,
        modificado_por=usuario,
    )
    fechas = fechas_otorgamiento or {}
    LicenciaCategoria.objects.bulk_create(
        [LicenciaCategoria(licencia=licencia, categoria=c, fecha_otorgamiento_original=fechas.get(c.pk, fecha_emision)) for c in categorias]
    )
    if respaldo:
        licencia.respaldo = archivos.guardar(respaldo, propietario_tipo="licencia", propietario_id=licencia.pk, usuario=usuario)
        licencia.save(update_fields=["respaldo"])
    registrar(
        Accion.CREAR,
        "licencia",
        licencia.pk,
        f"Carga histórica de licencia {numero}",
        {"numero_oficial": [None, numero], "estado": [None, estado], "carga_historica": [None, True]},
        usuario,
    )
    return licencia


@transaction.atomic
def registrar_entrega(
    usuario,
    licencia: Licencia,
    *,
    receptor_es_titular: bool,
    receptor_tipo_documento: str = "",
    receptor_numero_documento: str = "",
    receptor_nombre_completo: str = "",
    autorizacion=None,
    observaciones: str = "",
) -> Entrega:
    permisos.exigir(usuario, "entrega.registrar")
    licencia = Licencia.objects.select_for_update(of=("self",)).select_related("ciudadano", "tramite").get(pk=licencia.pk)
    tramite = licencia.tramite
    if licencia.estado != L.VIGENTE or tramite is None or tramite.estado != Estado.LISTO_PARA_ENTREGA:  # RN-LIC-05
        raise EstadoInvalido("Solo se entrega una licencia vigente de un trámite listo para entrega.")
    if hasattr(licencia, "entrega"):
        raise EstadoInvalido("La licencia ya fue entregada.")
    titular = licencia.ciudadano
    if receptor_es_titular:
        receptor_tipo_documento = titular.tipo_documento
        receptor_numero_documento = titular.numero_documento
        receptor_nombre_completo = f"{titular.nombre} {titular.apellido}"
        autorizacion_archivo = None
    else:  # RN-LIC-06
        if not parametros.booleano("ENTREGA_TERCEROS_PERMITIDA"):
            raise ErrorNegocio("La entrega a terceros no está habilitada.", "ENTREGA_TERCEROS")
        if not autorizacion:
            raise ErrorNegocio("La entrega a un tercero exige adjuntar la autorización escrita.", "AUTORIZACION_OBLIGATORIA")
        if not receptor_nombre_completo.strip() or not receptor_numero_documento.strip():
            raise ErrorNegocio("Completá nombre y documento de quien retira.")
        try:
            receptor_numero_documento = normalizar_documento(receptor_tipo_documento or "DNI", receptor_numero_documento)
        except ValidationError as e:
            raise ErrorNegocio(" ".join(e.messages)) from e
        autorizacion_archivo = archivos.guardar(autorizacion, propietario_tipo="entrega", propietario_id=licencia.pk, usuario=usuario)
    entrega = Entrega.objects.create(
        licencia=licencia,
        fecha=timezone.now(),
        receptor_es_titular=receptor_es_titular,
        receptor_tipo_documento=receptor_tipo_documento or "DNI",
        receptor_numero_documento=receptor_numero_documento,
        receptor_nombre_completo=receptor_nombre_completo.strip(),
        autorizacion_archivo=autorizacion_archivo,
        entregado_por=usuario,
        observaciones=observaciones,
        creado_por=usuario,
        modificado_por=usuario,
    )
    registrar(
        Accion.CREAR,
        "entrega",
        entrega.pk,
        f"{tramite.numero}: entrega de licencia {licencia.numero_oficial}",
        {"receptor_es_titular": [None, receptor_es_titular], "receptor_numero_documento": [None, receptor_numero_documento]},
        usuario,
    )
    from apps.tramites.services import cambiar_estado

    cambiar_estado(tramite, Estado.ENTREGADO, usuario, "Carnet entregado")
    return entrega


@transaction.atomic
def vencer_licencias(hoy: dt.date | None = None) -> int:
    """RN-LIC-04."""
    hoy = hoy or timezone.localdate()
    ids = list(Licencia.objects.filter(estado=L.VIGENTE, fecha_vencimiento__lt=hoy).values_list("id", flat=True))
    Licencia.objects.filter(id__in=ids).update(estado=L.VENCIDA, modificado_en=timezone.now())
    if ids:
        registrar_sistema(Accion.MODIFICAR, "licencia", "", f"{len(ids)} licencias marcadas como vencidas", {"licencias": [None, ids]})
    return len(ids)


def proximas_a_vencer(dias: int | None = None):
    dias = dias if dias is not None else parametros.entero("DIAS_AVISO_VENCIMIENTO", 30)
    hoy = timezone.localdate()
    return (
        Licencia.objects.filter(estado=L.VIGENTE, fecha_vencimiento__gte=hoy, fecha_vencimiento__lte=hoy + dt.timedelta(days=dias))
        .select_related("ciudadano")
        .order_by("fecha_vencimiento")
    )
