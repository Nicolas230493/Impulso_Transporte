"""Exámenes (§8.5)."""

import datetime as dt
from dataclasses import dataclass, field

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from apps.auditoria.services import Accion, registrar
from apps.core import parametros, permisos
from apps.core.excepciones import ErrorNegocio, EstadoInvalido
from apps.tramites.models import Estado, Tramite, TramiteCategoria

from .models import Examen

X = Examen.Tipo
R = Examen.Resultado


def tipos_requeridos(tramite: Tramite) -> list[str]:
    t = tramite.tipo_tramite
    return [
        tipo
        for tipo, req in ((X.PSICOFISICO, t.requiere_psicofisico), (X.TEORICO, t.requiere_teorico), (X.PRACTICO, t.requiere_practico))
        if req
    ]


def _validos(tramite, tipo, categoria=None):
    qs = Examen.objects.filter(tramite=tramite, tipo=tipo, anulado=False)
    if tipo == X.PRACTICO:
        qs = qs.filter(categoria=categoria)
    return qs.order_by("fecha", "id")


def _cuenta_como_intento(examen: Examen) -> bool:
    return examen.resultado != R.AUSENTE or parametros.booleano("EXAMEN_AUSENTE_CUENTA_INTENTO")


def intentos_usados(tramite, tipo, categoria=None) -> int:
    return sum(1 for e in _validos(tramite, tipo, categoria) if _cuenta_como_intento(e))


@dataclass
class Situacion:
    completos: bool
    faltantes: list[str] = field(default_factory=list)
    motivo_rechazo: str = ""


def situacion_examenes(tramite: Tramite) -> Situacion:
    maximo = parametros.entero("EXAMEN_MAX_INTENTOS", 3) or 3
    faltantes: list[str] = []
    for tipo in tipos_requeridos(tramite):
        if tipo == X.PRACTICO:
            pendientes_cat = tramite.categorias.exclude(resultado=TramiteCategoria.Resultado.DENEGADA).select_related("categoria")
            if not pendientes_cat.exists():
                return Situacion(False, [], "Práctico desaprobado en todas las categorías solicitadas.")
            for tc in pendientes_cat:
                if not any(e.aprobado for e in _validos(tramite, tipo, tc.categoria)):
                    faltantes.append(f"Práctico {tc.categoria.codigo}")
            continue
        examenes = list(_validos(tramite, tipo))
        if any(e.resultado == R.NO_APTO for e in examenes):
            return Situacion(False, [], "Resultado NO APTO en el examen psicofísico.")  # RN-EXA-05
        if any(e.aprobado for e in examenes):
            continue
        if sum(1 for e in examenes if _cuenta_como_intento(e)) >= maximo:
            return Situacion(False, [], f"Se agotaron los {maximo} intentos del examen {X(tipo).label.lower()}.")
        faltantes.append(X(tipo).label)
    return Situacion(not faltantes, faltantes)


@transaction.atomic
def registrar_examen(
    usuario,
    tramite: Tramite,
    tipo: str,
    resultado: str,
    *,
    categoria=None,
    puntaje=None,
    restricciones: str = "",
    observaciones: str = "",
    turno=None,
    fecha=None,
) -> Examen:
    permisos.exigir(usuario, "examen.registrar")
    tramite = Tramite.objects.select_for_update(of=("self",)).select_related("tipo_tramite").get(pk=tramite.pk)
    if tramite.estado != Estado.EN_EVALUACION:  # RN-EXA-01
        raise EstadoInvalido("Solo se registran exámenes de trámites en evaluación.")
    if tipo not in tipos_requeridos(tramite):
        raise ErrorNegocio("Este trámite no requiere ese examen.", "EXAMEN_NO_REQUERIDO")
    if resultado not in Examen.RESULTADOS_POR_TIPO[tipo]:
        raise ErrorNegocio("Resultado no válido para el tipo de examen.", "RESULTADO_INVALIDO")
    if tipo == X.PRACTICO:
        if categoria is None:
            raise ErrorNegocio("El práctico se registra por categoría.", "CATEGORIA_OBLIGATORIA")
        tc = tramite.categorias.filter(categoria=categoria).first()
        if tc is None:
            raise ErrorNegocio("La categoría no fue solicitada en el trámite.")
        if tc.resultado == TramiteCategoria.Resultado.DENEGADA:
            raise ErrorNegocio("La categoría ya fue denegada por agotar intentos.")
    else:
        categoria = None
    if tipo != X.PSICOFISICO:
        restricciones = ""
    if resultado != R.APTO_CON_RESTRICCIONES:
        restricciones = ""
    elif not restricciones.strip():
        raise ErrorNegocio("Indicá las restricciones que deben constar en la licencia.")
    if tipo == X.TEORICO and resultado in (R.APROBADO, R.DESAPROBADO) and puntaje is None:
        raise ErrorNegocio("El examen teórico requiere puntaje.")
    if tipo != X.TEORICO:
        puntaje = None

    # RN-EXA-02
    psicofisico_primero = X.PSICOFISICO in tipos_requeridos(tramite) and parametros.booleano("EXAMEN_PSICOFISICO_PRIMERO")
    if tipo != X.PSICOFISICO and psicofisico_primero and not any(e.aprobado for e in _validos(tramite, X.PSICOFISICO)):
        raise ErrorNegocio("Primero debe registrarse el psicofísico APTO.", "PSICOFISICO_PENDIENTE")

    previos = list(_validos(tramite, tipo, categoria))
    if any(e.aprobado for e in previos):
        raise ErrorNegocio("Este examen ya está aprobado.", "EXAMEN_YA_APROBADO")
    maximo = parametros.entero("EXAMEN_MAX_INTENTOS", 3) or 3
    usados = sum(1 for e in previos if _cuenta_como_intento(e))
    if usados >= maximo:  # RN-EXA-03
        raise ErrorNegocio(f"Se agotaron los {maximo} intentos.", "INTENTOS_AGOTADOS")
    fecha = fecha or timezone.now()
    dias = parametros.entero("EXAMEN_DIAS_ENTRE_INTENTOS", 7) or 0
    if previos and dias:  # RN-EXA-04
        proximo = timezone.localdate(previos[-1].fecha) + dt.timedelta(days=dias)
        if timezone.localdate(fecha) < proximo:
            raise ErrorNegocio(f"El próximo intento puede registrarse desde el {proximo:%d/%m/%Y}.", "PLAZO_ENTRE_INTENTOS")

    examen = Examen.objects.create(
        tramite=tramite,
        tipo=tipo,
        categoria=categoria,
        intento=len(previos) + 1,
        fecha=fecha,
        evaluador=usuario,
        resultado=resultado,
        puntaje=puntaje,
        restricciones=restricciones.strip(),
        observaciones=observaciones.strip(),
        turno=turno,
        creado_por=usuario,
        modificado_por=usuario,
    )
    registrar(
        Accion.CREAR,
        "examen",
        examen.pk,
        f"{tramite.numero}: {examen}",
        {
            "tipo": [None, tipo],
            "resultado": [None, resultado],
            "restricciones": [None, restricciones],
            "observaciones": [None, observaciones],
            "categoria": [None, categoria.codigo if categoria else None],
        },
        usuario,
    )

    # RN-EXA-08: categoría del práctico con intentos agotados → DENEGADA.
    if tipo == X.PRACTICO and not examen.aprobado and usados + (1 if _cuenta_como_intento(examen) else 0) >= maximo:
        TramiteCategoria.objects.filter(tramite=tramite, categoria=categoria).update(resultado=TramiteCategoria.Resultado.DENEGADA)
    if turno is not None and turno.estado in ("RESERVADO", "PRESENTE"):
        from apps.turnos.models import Turno

        Turno.objects.filter(pk=turno.pk).update(
            estado=Turno.Estado.AUSENTE if resultado == R.AUSENTE else Turno.Estado.ATENDIDO, asignado_a=usuario
        )

    from apps.tramites.services import evaluar_avance_examenes

    evaluar_avance_examenes(tramite)
    return examen


@transaction.atomic
def anular_examen(usuario, examen: Examen, motivo: str) -> Examen:
    """RN-EXA-06: solo el mismo evaluador dentro de 24 h, o un Supervisor."""
    examen = Examen.objects.select_for_update(of=("self",)).select_related("tramite").get(pk=examen.pk)
    if not motivo.strip():
        raise ErrorNegocio("El motivo de anulación es obligatorio.")
    if examen.anulado:
        raise EstadoInvalido("El examen ya está anulado.")
    es_supervisor = permisos.tiene(usuario, "tramite.autorizar")
    propio_reciente = (
        permisos.tiene(usuario, "examen.registrar")
        and examen.evaluador_id == usuario.pk
        and timezone.now() - examen.creado_en <= dt.timedelta(hours=24)
    )
    if not (es_supervisor or propio_reciente):
        raise PermissionDenied("Solo el evaluador dentro de las 24 h o un Supervisor pueden anular el examen.")
    if examen.tramite.estado != Estado.EN_EVALUACION:
        raise EstadoInvalido("Solo se anulan exámenes de trámites en evaluación.")
    examen.anulado = True
    examen.motivo_anulacion = motivo.strip()
    examen.anulado_por = usuario
    examen.modificado_por = usuario
    examen.save()
    if examen.tipo == X.PRACTICO and examen.categoria_id:
        maximo = parametros.entero("EXAMEN_MAX_INTENTOS", 3) or 3
        if intentos_usados(examen.tramite, X.PRACTICO, examen.categoria) < maximo:
            TramiteCategoria.objects.filter(
                tramite=examen.tramite, categoria=examen.categoria, resultado=TramiteCategoria.Resultado.DENEGADA
            ).update(resultado=TramiteCategoria.Resultado.PENDIENTE)
    registrar(
        Accion.ANULAR,
        "examen",
        examen.pk,
        f"{examen.tramite.numero}: examen anulado",
        {"anulado": [False, True], "motivo_anulacion": [None, motivo.strip()]},
        usuario,
    )
    return examen


def bandeja(fecha: dt.date):
    """Turnos de examen del día con datos mínimos del examinado (P-06, CA-05)."""
    from apps.turnos.models import Agenda, Turno

    return (
        Turno.objects.filter(fecha=fecha, agenda__tipo__in=[Agenda.Tipo.PSICOFISICO, Agenda.Tipo.TEORICO, Agenda.Tipo.PRACTICO])
        .exclude(estado__in=[Turno.Estado.CANCELADO, Turno.Estado.REPROGRAMADO])
        .select_related("agenda", "ciudadano", "tramite", "tramite__tipo_tramite")
        .only(
            "id",
            "hora",
            "estado",
            "agenda__nombre",
            "agenda__tipo",
            "ciudadano__apellido",
            "ciudadano__nombre",
            "ciudadano__tipo_documento",
            "ciudadano__numero_documento",
            "ciudadano__fecha_nacimiento",
            "tramite__numero",
            "tramite__estado",
            "tramite__tipo_tramite__nombre",
        )
        .order_by("hora")
    )
