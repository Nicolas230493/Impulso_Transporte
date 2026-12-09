"""Casos de uso de trámites y máquina de estados (§7).

`cambiar_estado()` es la ÚNICA función que asigna `tramite.estado`.
"""

from collections.abc import Callable
from dataclasses import dataclass

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.auditoria.services import Accion, instantanea, registrar
from apps.core import archivos, permisos
from apps.core.excepciones import ConflictoConcurrencia, ErrorNegocio, EstadoInvalido
from apps.core.services import siguiente_numero

from .models import ESTADOS_FINALES, DocumentoTramite, Estado, HistorialEstado, Tramite, TramiteCategoria

E = Estado
Doc = DocumentoTramite.EstadoDoc
SISTEMA = "sistema"

# --------------------------------------------------------------------------------------
# Guardas
# --------------------------------------------------------------------------------------


def _exigir_comentario(tramite, usuario, comentario):
    if not (comentario or "").strip():
        raise ErrorNegocio("El comentario o motivo es obligatorio.", "COMENTARIO_OBLIGATORIO")


def contador_documentacion(tramite: Tramite) -> tuple[int, int]:
    """RN-DOC-03: X/Y sobre requisitos obligatorios."""
    obligatorios = [d for d in tramite.documentos.all() if d.obligatorio]
    return sum(1 for d in obligatorios if d.resuelto), len(obligatorios)


def guarda_documentacion(tramite, usuario, comentario):
    hechos, total = contador_documentacion(tramite)
    if hechos < total:
        raise ErrorNegocio(f"Faltan requisitos obligatorios por verificar ({hechos}/{total}).", "DOCUMENTACION_INCOMPLETA")


def guarda_pagos(tramite, usuario, comentario):
    from apps.pagos.services import conceptos_pendientes

    pendientes = conceptos_pendientes(tramite)
    if pendientes:
        raise ErrorNegocio("Faltan pagos obligatorios: " + ", ".join(a.concepto for a in pendientes), "PAGO_PENDIENTE")


def guarda_inicio_evaluacion(tramite, usuario, comentario):
    if not tramite.tipo_tramite.requiere_examenes:
        raise ErrorNegocio("Este tipo de trámite no requiere exámenes: pasa directo a autorización.")
    guarda_pagos(tramite, usuario, comentario)


def guarda_examenes(tramite, usuario, comentario):
    from apps.examenes.services import situacion_examenes

    situacion = situacion_examenes(tramite)
    if not situacion.completos:
        raise ErrorNegocio("Faltan exámenes requeridos: " + ", ".join(situacion.faltantes), "EXAMENES_PENDIENTES")


def guarda_sin_examenes(tramite, usuario, comentario):
    if tramite.tipo_tramite.requiere_examenes:
        raise ErrorNegocio("Este tipo de trámite requiere exámenes.")
    guarda_pagos(tramite, usuario, comentario)


def impedimentos_autorizacion(tramite: Tramite, usuario) -> list[str]:
    """RN-AUT-01..04, P-02, P-03. Lista vacía = puede autorizar."""
    motivos = []
    if tramite.estado != E.PENDIENTE_AUTORIZACION:
        motivos.append("El trámite no está pendiente de autorización.")
    if not permisos.tiene(usuario, "tramite.autorizar"):
        motivos.append("No tenés permiso para autorizar trámites.")
    intervinientes = {tramite.atendido_por_id, tramite.documentacion_verificada_por_id}
    intervinientes |= set(tramite.documentos.exclude(verificado_por=None).values_list("verificado_por_id", flat=True))
    if usuario.pk in intervinientes:
        motivos.append("Separación de funciones: iniciaste o verificaste la documentación de este trámite.")
    c = tramite.ciudadano
    if (
        usuario.numero_documento
        and usuario.numero_documento == c.numero_documento
        and (not usuario.tipo_documento or usuario.tipo_documento == c.tipo_documento)
    ):
        motivos.append("No podés autorizar un trámite propio.")
    if tramite.tipo_tramite.requiere_categorias and not tramite.categorias.exclude(resultado=TramiteCategoria.Resultado.DENEGADA).exists():
        motivos.append("No queda ninguna categoría para otorgar.")
    return motivos


def guarda_autorizacion(tramite, usuario, comentario):
    motivos = impedimentos_autorizacion(tramite, usuario)
    if motivos:
        from django.core.exceptions import PermissionDenied

        if any("Separación" in m or "propio" in m for m in motivos):
            raise PermissionDenied(motivos[0])
        raise ErrorNegocio(" ".join(motivos), "AUTORIZACION_INVALIDA")


def guarda_rechazo_supervisor(tramite, usuario, comentario):
    _exigir_comentario(tramite, usuario, comentario)
    guarda_separacion(tramite, usuario)


def guarda_separacion(tramite, usuario):
    motivos = [m for m in impedimentos_autorizacion(tramite, usuario) if "Separación" in m or "propio" in m]
    if motivos:
        from django.core.exceptions import PermissionDenied

        raise PermissionDenied(motivos[0])


def guarda_licencia(tramite, usuario, comentario):
    if not hasattr(tramite, "licencia_emitida") or tramite.licencia_emitida is None:
        raise ErrorNegocio("Primero registrá la licencia emitida con su número oficial.", "LICENCIA_PENDIENTE")


def guarda_entrega(tramite, usuario, comentario):
    lic = getattr(tramite, "licencia_emitida", None)
    if lic is None or not hasattr(lic, "entrega"):
        raise ErrorNegocio("Primero registrá la entrega.", "ENTREGA_PENDIENTE")


def guarda_retomar(tramite, usuario, comentario):
    _exigir_comentario(tramite, usuario, comentario)


def _nada(tramite, usuario, comentario):
    return None


# --------------------------------------------------------------------------------------
# Tabla de transiciones (§7.2)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Transicion:
    codigo: str
    permiso: str | None  # None = solo el sistema
    guarda: Callable
    permite_sistema: bool = False
    etiqueta: str = ""


NO_OBSERVABLES = {E.APROBADO, E.LISTO_PARA_ENTREGA, E.OBSERVADO}
ABIERTOS = [e for e in E if e not in ESTADOS_FINALES]

TRANSICIONES: dict[tuple[str, str], Transicion] = {
    (E.INICIADO, E.DOCUMENTACION_COMPLETA): Transicion("T2", "tramite.editar", guarda_documentacion, etiqueta="Documentación completa"),
    (E.DOCUMENTACION_COMPLETA, E.EN_EVALUACION): Transicion(
        "T3", "tramite.editar", guarda_inicio_evaluacion, etiqueta="Pasar a evaluación"
    ),
    (E.EN_EVALUACION, E.PENDIENTE_AUTORIZACION): Transicion(
        "T4", "tramite.editar", guarda_examenes, permite_sistema=True, etiqueta="Enviar a autorización"
    ),
    (E.DOCUMENTACION_COMPLETA, E.PENDIENTE_AUTORIZACION): Transicion(
        "T4b", "tramite.editar", guarda_sin_examenes, etiqueta="Enviar a autorización"
    ),
    (E.PENDIENTE_AUTORIZACION, E.APROBADO): Transicion("T5", "tramite.autorizar", guarda_autorizacion, etiqueta="Autorizar"),
    (E.PENDIENTE_AUTORIZACION, E.RECHAZADO): Transicion("T6", "tramite.autorizar", guarda_rechazo_supervisor, etiqueta="Rechazar"),
    (E.EN_EVALUACION, E.RECHAZADO): Transicion("T7", None, _exigir_comentario, permite_sistema=True),
    (E.APROBADO, E.LISTO_PARA_ENTREGA): Transicion("T8", "licencia.registrar", guarda_licencia),
    (E.LISTO_PARA_ENTREGA, E.ENTREGADO): Transicion("T9", "entrega.registrar", guarda_entrega),
}
for _e in ABIERTOS:
    if _e not in NO_OBSERVABLES:
        TRANSICIONES[(_e, E.OBSERVADO)] = Transicion("T10", "tramite.observar", _exigir_comentario, etiqueta="Observar")
        TRANSICIONES[(E.OBSERVADO, _e)] = Transicion("T11", "tramite.observar", guarda_retomar, etiqueta="Retomar")
    TRANSICIONES[(_e, E.ANULADO)] = Transicion("T12", "tramite.anular", _exigir_comentario, etiqueta="Anular")
    if _e not in (E.APROBADO, E.LISTO_PARA_ENTREGA):
        TRANSICIONES[(_e, E.VENCIDO)] = Transicion("T13", None, _nada, permite_sistema=True)


def obtener_transicion(tramite: Tramite, nuevo: str) -> Transicion:
    transicion = TRANSICIONES.get((tramite.estado, nuevo))
    if transicion is None:
        raise EstadoInvalido(f"No se puede pasar de {Estado(tramite.estado).label} a {Estado(nuevo).label}.")
    if transicion.codigo == "T11" and nuevo != tramite.estado_previo_observacion:
        raise EstadoInvalido("Un trámite observado solo vuelve al estado previo a la observación.")
    return transicion


def acciones_disponibles(tramite: Tramite, usuario) -> list[tuple[str, Transicion]]:
    """Transiciones manuales que el usuario puede intentar (para mostrar botones)."""
    resultado = []
    for (desde, hacia), t in TRANSICIONES.items():
        if desde != tramite.estado or t.permiso is None or t.codigo in ("T5", "T6", "T8", "T9", "T12"):
            continue
        if t.codigo == "T11" and hacia != tramite.estado_previo_observacion:
            continue
        if permisos.tiene(usuario, t.permiso):
            resultado.append((hacia, t))
    return resultado


# --------------------------------------------------------------------------------------
# cambiar_estado: único punto que modifica el estado
# --------------------------------------------------------------------------------------


@transaction.atomic
def cambiar_estado(tramite: Tramite, nuevo_estado: str, usuario, comentario: str = "", version_esperada: int | None = None) -> Tramite:
    tramite = Tramite.objects.select_for_update(of=("self",)).select_related("tipo_tramite", "ciudadano").get(pk=tramite.pk)
    if version_esperada is not None and tramite.version != int(version_esperada):
        raise ConflictoConcurrencia()
    transicion = obtener_transicion(tramite, nuevo_estado)
    if usuario is None:
        if not transicion.permite_sistema:
            raise EstadoInvalido("Transición no permitida para el sistema.")
    else:
        if transicion.permiso is None:
            raise EstadoInvalido("Esta transición la realiza solo el sistema.")
        permisos.exigir(usuario, transicion.permiso)
    transicion.guarda(tramite, usuario, comentario)

    ahora = timezone.now()
    anterior = tramite.estado
    codigo = transicion.codigo
    if codigo == "T2":
        tramite.documentacion_verificada_por = usuario
        tramite.documentacion_verificada_en = ahora
    elif codigo == "T5":
        tramite.autorizado_por = usuario
        tramite.autorizado_en = ahora
        tramite.categorias.filter(resultado=TramiteCategoria.Resultado.PENDIENTE).update(resultado=TramiteCategoria.Resultado.OTORGADA)
    elif codigo in ("T6", "T7"):
        tramite.motivo_rechazo = comentario
    elif codigo == "T10":
        tramite.estado_previo_observacion = anterior
        tramite.observacion_actual = comentario
    elif codigo == "T11":
        tramite.estado_previo_observacion = ""
        tramite.observacion_actual = ""
    elif codigo == "T12":
        tramite.motivo_anulacion = comentario
    if nuevo_estado in ESTADOS_FINALES:
        tramite.fecha_cierre = ahora

    tramite.estado = nuevo_estado
    tramite.version += 1
    tramite.ultima_actividad = ahora
    tramite.modificado_por = usuario
    tramite.save()

    HistorialEstado.objects.create(
        tramite=tramite,
        estado_anterior=anterior,
        estado_nuevo=nuevo_estado,
        usuario=usuario,
        comentario=comentario or "",
    )
    registrar(
        Accion.CAMBIAR_ESTADO,
        "tramite",
        tramite.pk,
        f"{tramite.numero}: {Estado(anterior).label} → {Estado(nuevo_estado).label} ({codigo})",
        {"estado": [anterior, nuevo_estado]},
        usuario,
    )
    return tramite


# --------------------------------------------------------------------------------------
# Alta y edición
# --------------------------------------------------------------------------------------


def _licencias_ciudadano(ciudadano):
    from apps.licencias.models import Licencia

    return Licencia.objects.filter(ciudadano=ciudadano)


def _validar_categorias(ciudadano, tipo, categorias, fecha, licencia_ref, antiguedad_declarada_desde):
    from apps.licencias.models import LicenciaCategoria

    if tipo.requiere_categorias and not categorias:
        raise ErrorNegocio("Seleccioná al menos una categoría.", "CATEGORIA_OBLIGATORIA")
    edad = ciudadano.edad(fecha)
    for cat in categorias:
        if not cat.activo:
            raise ErrorNegocio(f"La categoría {cat.codigo} no está activa.")
        if edad < cat.edad_minima:  # RN-TRA-04
            raise ErrorNegocio(f"La categoría {cat.codigo} exige {cat.edad_minima} años; el ciudadano tiene {edad}.", "EDAD_INSUFICIENTE")
        previa = cat.requiere_categoria_previa
        if previa is None:
            continue
        # RN-TRA-05
        otorgada = None
        if licencia_ref is not None:
            otorgada = LicenciaCategoria.objects.filter(licencia=licencia_ref, categoria=previa).first()
        if otorgada is None:
            otorgada = (
                LicenciaCategoria.objects.filter(licencia__ciudadano=ciudadano, categoria=previa)
                .order_by("fecha_otorgamiento_original")
                .first()
            )
        desde = otorgada.fecha_otorgamiento_original if otorgada else antiguedad_declarada_desde
        if desde is None:
            raise ErrorNegocio(
                f"La categoría {cat.codigo} exige tener {previa.codigo}. Indicá la antigüedad declarada y adjuntá respaldo.",
                "CATEGORIA_PREVIA",
            )
        anios = (fecha - desde).days // 365
        if anios < cat.anios_antiguedad_previa:
            raise ErrorNegocio(
                f"La categoría {cat.codigo} exige {cat.anios_antiguedad_previa} años de antigüedad en {previa.codigo}.",
                "ANTIGUEDAD_INSUFICIENTE",
            )
    if tipo.es_ampliacion and licencia_ref is not None:  # RN-TRA-06
        ya = set(licencia_ref.categorias.values_list("categoria_id", flat=True))
        repetidas = [c.codigo for c in categorias if c.pk in ya]
        if repetidas:
            raise ErrorNegocio(f"Las categorías {', '.join(repetidas)} ya están otorgadas en la licencia vigente.", "CATEGORIA_YA_OTORGADA")


def generar_documentos(tramite: Tramite) -> None:
    """RN-DOC-04: requisitos según tipo y edad a la fecha de inicio."""
    edad = tramite.ciudadano.edad(tramite.fecha_inicio)
    existentes = set(tramite.documentos.values_list("requisito_id", flat=True))
    for ttr in tramite.tipo_tramite.requisitos.select_related("requisito").filter(requisito__activo=True):
        if ttr.requisito_id in existentes or not ttr.aplica_a_edad(edad):
            continue
        DocumentoTramite.objects.create(
            tramite=tramite,
            requisito=ttr.requisito,
            obligatorio=ttr.obligatorio,
            es_sensible=ttr.requisito.es_sensible,
            orden=ttr.orden,
            creado_por=tramite.atendido_por,
        )


@transaction.atomic
def crear_tramite(
    usuario,
    ciudadano,
    tipo_tramite,
    categorias=(),
    *,
    licencia_previa=None,
    licencia_previa_numero_externo: str = "",
    motivo: str = "",
    denuncia_numero: str = "",
    antiguedad_declarada_desde=None,
) -> Tramite:
    from apps.licencias.models import Licencia

    permisos.exigir(usuario, "tramite.crear")
    if not tipo_tramite.activo:
        raise ErrorNegocio("El tipo de trámite no está activo.")
    hoy = timezone.localdate()
    categorias = list(categorias)

    abierto = Tramite.objects.filter(ciudadano=ciudadano, tipo_tramite=tipo_tramite).exclude(estado__in=ESTADOS_FINALES).first()
    if abierto:  # RN-TRA-02
        raise ErrorNegocio(f"El ciudadano ya tiene un trámite abierto de este tipo: {abierto.numero}.", "TRAMITE_ABIERTO")

    # RN-TRA-03
    if licencia_previa is not None and licencia_previa.ciudadano_id != ciudadano.pk:
        raise ErrorNegocio("La licencia previa no pertenece al ciudadano.")
    if tipo_tramite.requiere_licencia_previa and licencia_previa is None:
        licencia_previa = (
            _licencias_ciudadano(ciudadano)
            .filter(estado__in=[Licencia.Estado.VIGENTE, Licencia.Estado.VENCIDA])
            .order_by("-estado", "-fecha_emision")
            .first()
        )
        if licencia_previa is None and not licencia_previa_numero_externo.strip():
            raise ErrorNegocio("Este trámite exige indicar la licencia previa (del sistema o su número).", "LICENCIA_PREVIA")
    if licencia_previa is not None and licencia_previa.estado not in (Licencia.Estado.VIGENTE, Licencia.Estado.VENCIDA):
        raise ErrorNegocio("La licencia previa debe estar vigente o vencida.")
    licencia_ref = licencia_previa or _licencias_ciudadano(ciudadano).filter(estado=Licencia.Estado.VIGENTE).first()

    _validar_categorias(ciudadano, tipo_tramite, categorias, hoy, licencia_ref, antiguedad_declarada_desde)

    # RN-TRA-07
    exige_denuncia = tipo_tramite.requisitos.filter(requisito__codigo="DENUNCIA", obligatorio=True).exists()
    if exige_denuncia and not denuncia_numero.strip():
        raise ErrorNegocio("Este trámite exige el número de denuncia.", "DENUNCIA_OBLIGATORIA")

    tramite = Tramite(
        numero=siguiente_numero("TR", hoy.year),
        ciudadano=ciudadano,
        tipo_tramite=tipo_tramite,
        estado=E.INICIADO,
        fecha_inicio=hoy,
        licencia_previa=licencia_previa,
        licencia_previa_numero_externo=licencia_previa_numero_externo.strip(),
        antiguedad_declarada_desde=antiguedad_declarada_desde,
        motivo=motivo,
        denuncia_numero=denuncia_numero.strip(),
        atendido_por=usuario,
        creado_por=usuario,
        modificado_por=usuario,
    )
    try:
        with transaction.atomic():
            tramite.save()
    except IntegrityError as e:
        raise ErrorNegocio("El ciudadano ya tiene un trámite abierto de este tipo.", "TRAMITE_ABIERTO") from e
    TramiteCategoria.objects.bulk_create([TramiteCategoria(tramite=tramite, categoria=c) for c in categorias])
    generar_documentos(tramite)
    HistorialEstado.objects.create(
        tramite=tramite, estado_anterior="", estado_nuevo=E.INICIADO, usuario=usuario, comentario="Inicio del trámite"
    )
    datos = instantanea(tramite)
    datos["categorias"] = [c.codigo for c in categorias]
    registrar(
        Accion.CREAR,
        "tramite",
        tramite.pk,
        f"Inicio de trámite {tramite.numero} ({tipo_tramite.nombre})",
        {k: [None, v] for k, v in datos.items() if v not in (None, "")},
        usuario,
    )
    if antiguedad_declarada_desde:
        registrar(
            Accion.MODIFICAR,
            "tramite",
            tramite.pk,
            f"{tramite.numero}: antigüedad declarada por el operador",
            {"antiguedad_declarada_desde": [None, str(antiguedad_declarada_desde)]},
            usuario,
        )
    return tramite


@transaction.atomic
def editar_tramite(
    usuario, tramite: Tramite, version: int, *, categorias=None, motivo=None, denuncia_numero=None, licencia_previa_numero_externo=None
) -> Tramite:
    permisos.exigir(usuario, "tramite.editar")
    tramite = Tramite.objects.select_for_update().get(pk=tramite.pk)
    if tramite.version != int(version):
        raise ConflictoConcurrencia()
    if not tramite.editable:  # RN-TRA-09
        raise EstadoInvalido("Los datos del trámite solo se editan en estado Iniciado u Observado.")
    antes = instantanea(tramite)
    cats_antes = sorted(tramite.categorias.values_list("categoria__codigo", flat=True))
    if motivo is not None:
        tramite.motivo = motivo
    if denuncia_numero is not None:
        tramite.denuncia_numero = denuncia_numero.strip()
    if licencia_previa_numero_externo is not None:
        tramite.licencia_previa_numero_externo = licencia_previa_numero_externo.strip()
    if categorias is not None:
        categorias = list(categorias)
        _validar_categorias(
            tramite.ciudadano,
            tramite.tipo_tramite,
            categorias,
            tramite.fecha_inicio,
            tramite.licencia_previa,
            tramite.antiguedad_declarada_desde,
        )
        tramite.categorias.exclude(categoria__in=categorias).delete()
        for c in categorias:
            TramiteCategoria.objects.get_or_create(tramite=tramite, categoria=c)
    tramite.version += 1
    tramite.ultima_actividad = timezone.now()
    tramite.modificado_por = usuario
    tramite.save()
    cambios = {
        k: [antes[k], v]
        for k, v in instantanea(tramite).items()
        if antes.get(k) != v and k not in ("version", "ultima_actividad", "modificado_en")
    }
    cats_despues = sorted(tramite.categorias.values_list("categoria__codigo", flat=True))
    if cats_antes != cats_despues:
        cambios["categorias"] = [cats_antes, cats_despues]
    if cambios:
        registrar(Accion.MODIFICAR, "tramite", tramite.pk, f"Modificación de {tramite.numero}", cambios, usuario)
    return tramite


# --------------------------------------------------------------------------------------
# Documentación
# --------------------------------------------------------------------------------------


def _documento_bloqueado(documento: DocumentoTramite) -> DocumentoTramite:
    documento = DocumentoTramite.objects.select_for_update(of=("self",)).select_related("tramite", "requisito").get(pk=documento.pk)
    if documento.tramite.estado not in (E.INICIADO, E.OBSERVADO):
        raise EstadoInvalido("La documentación solo se modifica con el trámite Iniciado u Observado.")
    return documento


def _actividad(tramite: Tramite, usuario) -> None:
    from django.db.models import F

    Tramite.objects.filter(pk=tramite.pk).update(ultima_actividad=timezone.now(), version=F("version") + 1, modificado_por=usuario)


@transaction.atomic
def subir_documento(usuario, documento: DocumentoTramite, subido) -> DocumentoTramite:
    permisos.exigir(usuario, "tramite.editar")
    documento = _documento_bloqueado(documento)
    if documento.estado == Doc.VERIFICADO:
        raise EstadoInvalido("El documento ya está verificado.")
    anterior = documento.archivo
    archivo = archivos.guardar(
        subido, propietario_tipo="documento", propietario_id=documento.pk, usuario=usuario, es_sensible=documento.es_sensible
    )
    documento.archivo = archivo
    documento.estado = Doc.PRESENTADO
    documento.modificado_por = usuario
    documento.save()
    _actividad(documento.tramite, usuario)
    registrar(
        Accion.MODIFICAR,
        "documento",
        documento.pk,
        f"{documento.tramite.numero}: archivo {'reemplazado' if anterior else 'cargado'} para {documento.requisito.codigo}",
        {"archivo": [anterior.sha256 if anterior else None, archivo.sha256], "nombre": [None, archivo.nombre_original]},
        usuario,
    )
    return documento


@transaction.atomic
def verificar_documento(usuario, documento: DocumentoTramite, comentario: str = "") -> DocumentoTramite:
    permisos.exigir(usuario, "documento.verificar")
    documento = _documento_bloqueado(documento)
    if documento.requisito.requiere_archivo and documento.archivo_id is None:
        raise ErrorNegocio("Este requisito exige adjuntar el archivo antes de verificarlo.")
    anterior = documento.estado
    documento.estado = Doc.VERIFICADO
    documento.verificado_por = usuario
    documento.verificado_en = timezone.now()
    documento.motivo_rechazo = ""
    documento.comentario = comentario
    documento.save()
    _actividad(documento.tramite, usuario)
    registrar(
        Accion.MODIFICAR,
        "documento",
        documento.pk,
        f"{documento.tramite.numero}: {documento.requisito.codigo} verificado",
        {"estado": [anterior, Doc.VERIFICADO]},
        usuario,
    )
    return documento


@transaction.atomic
def rechazar_documento(usuario, documento: DocumentoTramite, motivo: str) -> DocumentoTramite:
    permisos.exigir(usuario, "documento.verificar")
    if not (motivo or "").strip():  # RN-DOC-02
        raise ErrorNegocio("El motivo de rechazo es obligatorio.", "MOTIVO_OBLIGATORIO")
    documento = _documento_bloqueado(documento)
    anterior = documento.estado
    documento.estado = Doc.RECHAZADO
    documento.motivo_rechazo = motivo.strip()
    documento.verificado_por = usuario
    documento.verificado_en = timezone.now()
    documento.save()
    _actividad(documento.tramite, usuario)
    registrar(
        Accion.MODIFICAR,
        "documento",
        documento.pk,
        f"{documento.tramite.numero}: {documento.requisito.codigo} rechazado",
        {"estado": [anterior, Doc.RECHAZADO], "motivo_rechazo": [None, motivo.strip()]},
        usuario,
    )
    return documento


@transaction.atomic
def marcar_no_aplica(usuario, documento: DocumentoTramite, motivo: str) -> DocumentoTramite:
    permisos.exigir(usuario, "documento.verificar")
    if not (motivo or "").strip():
        raise ErrorNegocio("Indicá por qué el requisito no aplica.", "MOTIVO_OBLIGATORIO")
    documento = _documento_bloqueado(documento)
    anterior = documento.estado
    documento.estado = Doc.NO_APLICA
    documento.comentario = motivo.strip()
    documento.verificado_por = usuario
    documento.verificado_en = timezone.now()
    documento.save()
    _actividad(documento.tramite, usuario)
    registrar(
        Accion.MODIFICAR,
        "documento",
        documento.pk,
        f"{documento.tramite.numero}: {documento.requisito.codigo} no aplica",
        {"estado": [anterior, Doc.NO_APLICA], "comentario": [None, motivo.strip()]},
        usuario,
    )
    return documento


# --------------------------------------------------------------------------------------
# Atajos de dominio
# --------------------------------------------------------------------------------------


def autorizar(usuario, tramite, version, comentario: str = "") -> Tramite:
    return cambiar_estado(tramite, E.APROBADO, usuario, comentario or "Autorizado", version)


def rechazar(usuario, tramite, version, motivo: str) -> Tramite:
    return cambiar_estado(tramite, E.RECHAZADO, usuario, motivo, version)


def anular(usuario, tramite, version, motivo: str) -> Tramite:
    return cambiar_estado(tramite, E.ANULADO, usuario, motivo, version)


def evaluar_avance_examenes(tramite: Tramite) -> Tramite:
    """Tras cada examen: T7 (rechazo automático) o T4 (todo aprobado). Lo ejecuta el sistema."""
    from apps.examenes.services import situacion_examenes

    tramite.refresh_from_db()
    if tramite.estado != E.EN_EVALUACION:
        return tramite
    situacion = situacion_examenes(tramite)
    if situacion.motivo_rechazo:
        return cambiar_estado(tramite, E.RECHAZADO, None, situacion.motivo_rechazo)
    if situacion.completos:
        return cambiar_estado(tramite, E.PENDIENTE_AUTORIZACION, None, "Exámenes requeridos completos.")
    return tramite


def vencer_tramites(hoy=None) -> list[str]:
    """T13: trámites sin movimientos dentro de dias_vencimiento_tramite."""
    import datetime as dt

    ahora = timezone.now() if hoy is None else timezone.make_aware(dt.datetime.combine(hoy, dt.time.max))
    vencidos = []
    candidatos = (
        Tramite.objects.exclude(estado__in=list(ESTADOS_FINALES) + [E.APROBADO, E.LISTO_PARA_ENTREGA])
        .filter(tipo_tramite__dias_vencimiento_tramite__isnull=False)
        .select_related("tipo_tramite")
    )
    for t in candidatos:
        limite = t.ultima_actividad + dt.timedelta(days=t.tipo_tramite.dias_vencimiento_tramite)
        if limite < ahora:
            cambiar_estado(t, E.VENCIDO, None, f"Sin movimientos en {t.tipo_tramite.dias_vencimiento_tramite} días.")
            vencidos.append(t.numero)
    return vencidos
