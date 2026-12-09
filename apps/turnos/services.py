"""Turnos y agendas (§8.8)."""

import datetime as dt
from dataclasses import dataclass

from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone

from apps.auditoria.services import Accion, registrar
from apps.core import permisos
from apps.core.excepciones import ErrorNegocio, EstadoInvalido

from .models import Agenda, FeriadoOCierre, Turno

T = Turno.Estado


@dataclass
class Franja:
    hora: dt.time
    ocupados: int
    cupo: int

    @property
    def disponibles(self) -> int:
        return max(self.cupo - self.ocupados, 0)


def dia_habilitado(agenda: Agenda, fecha: dt.date) -> bool:
    if not agenda.activo or fecha.weekday() not in (agenda.dias_semana or []):
        return False
    return not FeriadoOCierre.objects.filter(fecha=fecha).filter(Q(agenda__isnull=True) | Q(agenda=agenda)).exists()


def horas_de(agenda: Agenda) -> list[dt.time]:
    horas = []
    actual = dt.datetime.combine(dt.date.min, agenda.hora_desde)
    fin = dt.datetime.combine(dt.date.min, agenda.hora_hasta)
    paso = dt.timedelta(minutes=agenda.duracion_min)
    while actual + paso <= fin:
        horas.append(actual.time())
        actual += paso
    return horas


def franjas(agenda: Agenda, fecha: dt.date) -> list[Franja]:
    if not dia_habilitado(agenda, fecha):
        return []
    ocupados = dict(
        Turno.objects.filter(agenda=agenda, fecha=fecha, estado__in=Turno.OCUPAN_CUPO)
        .values_list("hora")
        .annotate(n=Count("id"))
        .values_list("hora", "n")
    )
    return [Franja(h, ocupados.get(h, 0), agenda.cupo_por_franja) for h in horas_de(agenda)]


def disponibilidad(agenda: Agenda, fecha: dt.date) -> list[Franja]:
    """CA-08: una franja con el cupo completo no se ofrece."""
    return [f for f in franjas(agenda, fecha) if f.disponibles > 0]


@transaction.atomic
def reservar(
    usuario,
    agenda: Agenda,
    fecha: dt.date,
    hora: dt.time,
    ciudadano,
    tramite=None,
    observaciones: str = "",
    reprogramado_desde: Turno | None = None,
) -> Turno:
    permisos.exigir(usuario, "turno.gestionar")
    # Bloqueo de la agenda: serializa las reservas concurrentes sobre el cupo (RN-TUR-02).
    agenda = Agenda.objects.select_for_update().get(pk=agenda.pk)
    if fecha < timezone.localdate():
        raise ErrorNegocio("No se asignan turnos en fechas pasadas.")
    if not dia_habilitado(agenda, fecha):  # RN-TUR-01
        raise ErrorNegocio("El día no está habilitado para esta agenda (día no laborable, feriado o cierre).", "DIA_NO_HABILITADO")
    if hora not in horas_de(agenda):
        raise ErrorNegocio("La hora no corresponde a una franja de la agenda.", "HORA_INVALIDA")
    ocupados = Turno.objects.filter(agenda=agenda, fecha=fecha, hora=hora, estado__in=Turno.OCUPAN_CUPO).count()
    if ocupados >= agenda.cupo_por_franja:
        raise ErrorNegocio("La franja no tiene cupo disponible.", "SIN_CUPO")
    if tramite is not None and tramite.ciudadano_id != ciudadano.pk:
        raise ErrorNegocio("El trámite no pertenece al ciudadano.")
    try:
        with transaction.atomic():
            turno = Turno.objects.create(
                agenda=agenda,
                fecha=fecha,
                hora=hora,
                ciudadano=ciudadano,
                tramite=tramite,
                observaciones=observaciones,
                reprogramado_desde=reprogramado_desde,
                creado_por=usuario,
                modificado_por=usuario,
            )
    except IntegrityError as e:
        raise ErrorNegocio("El ciudadano ya tiene un turno reservado en esa agenda y fecha.", "TURNO_DUPLICADO") from e
    registrar(
        Accion.CREAR,
        "turno",
        turno.pk,
        f"Turno {agenda} {fecha:%d/%m/%Y} {hora:%H:%M} para {ciudadano.nombre_completo}",
        {"fecha": [None, str(fecha)], "hora": [None, str(hora)], "agenda": [None, agenda.pk]},
        usuario,
    )
    return turno


TRANSICIONES_TURNO = {
    T.RESERVADO: {T.PRESENTE, T.AUSENTE, T.CANCELADO},
    T.PRESENTE: {T.ATENDIDO, T.AUSENTE},
}


@transaction.atomic
def cambiar_estado_turno(usuario, turno: Turno, nuevo: str, observaciones: str = "") -> Turno:
    permisos.exigir(usuario, "turno.gestionar")
    turno = Turno.objects.select_for_update().get(pk=turno.pk)
    if nuevo not in TRANSICIONES_TURNO.get(turno.estado, set()):
        raise EstadoInvalido(f"No se puede pasar el turno de {turno.get_estado_display()} a {T(nuevo).label}.")
    anterior = turno.estado
    turno.estado = nuevo
    if nuevo == T.ATENDIDO:
        turno.asignado_a = usuario
    if observaciones:
        turno.observaciones = observaciones
    turno.modificado_por = usuario
    turno.save()
    registrar(Accion.MODIFICAR, "turno", turno.pk, f"Turno {turno.pk}: {anterior} → {nuevo}", {"estado": [anterior, nuevo]}, usuario)
    return turno


@transaction.atomic
def reprogramar(usuario, turno: Turno, fecha: dt.date, hora: dt.time, agenda: Agenda | None = None) -> Turno:
    """RN-TUR-03: el original queda REPROGRAMADO y se crea uno nuevo vinculado."""
    permisos.exigir(usuario, "turno.gestionar")
    turno = Turno.objects.select_for_update().get(pk=turno.pk)
    if turno.estado != T.RESERVADO:
        raise EstadoInvalido("Solo se reprograman turnos reservados.")
    turno.estado = T.REPROGRAMADO
    turno.modificado_por = usuario
    turno.save()
    nuevo = reservar(
        usuario, agenda or turno.agenda, fecha, hora, turno.ciudadano, turno.tramite, turno.observaciones, reprogramado_desde=turno
    )
    registrar(
        Accion.MODIFICAR,
        "turno",
        turno.pk,
        f"Turno {turno.pk} reprogramado como {nuevo.pk}",
        {"estado": [T.RESERVADO, T.REPROGRAMADO]},
        usuario,
    )
    return nuevo


@transaction.atomic
def marcar_ausentes(usuario, fecha: dt.date, agenda: Agenda | None = None) -> int:
    """RN-TUR-04: al final del día, los RESERVADO sin atender pasan a AUSENTE en lote."""
    permisos.exigir(usuario, "turno.gestionar")
    if fecha > timezone.localdate():
        raise ErrorNegocio("No se pueden marcar ausentes turnos futuros.")
    qs = Turno.objects.select_for_update().filter(fecha=fecha, estado=T.RESERVADO)
    if agenda is not None:
        qs = qs.filter(agenda=agenda)
    ids = list(qs.values_list("id", flat=True))
    Turno.objects.filter(id__in=ids).update(estado=T.AUSENTE, modificado_por=usuario, modificado_en=timezone.now())
    if ids:
        registrar(
            Accion.MODIFICAR, "turno", "", f"{len(ids)} turnos marcados ausentes el {fecha:%d/%m/%Y}", {"turnos": [None, ids]}, usuario
        )
    return len(ids)
