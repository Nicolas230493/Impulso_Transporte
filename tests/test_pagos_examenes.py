import datetime as dt
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.catalogos.models import Arancel
from apps.core.excepciones import ErrorNegocio, EstadoInvalido
from apps.examenes import services as e
from apps.examenes.models import Examen
from apps.pagos import services as p
from apps.pagos.models import Pago
from apps.tramites import services as s
from apps.tramites.models import Estado

from .conftest import a_evaluacion, cliente, documentacion_completa, iniciar, tipo

pytestmark = pytest.mark.usefixtures("catalogos")
HOY = None


def _hoy():
    return timezone.localdate()


def test_tu10_arancel_vigente_y_monto_congelado(operador):
    t = documentacion_completa(iniciar(operador), operador)
    viejo = Arancel.objects.get(tipo_tramite=tipo("PRIMERA"))
    viejo.vigente_hasta = _hoy() - dt.timedelta(days=1)
    viejo.save()
    nuevo = Arancel.objects.create(tipo_tramite=tipo("PRIMERA"), concepto=viejo.concepto, monto=Decimal("15000"), vigente_desde=_hoy())
    with pytest.raises(ErrorNegocio) as err:
        p.registrar_pago(operador, t, viejo, fecha_pago=_hoy(), medio="CAJA_MUNICIPAL", numero_comprobante="A1")
    assert err.value.codigo == "ARANCEL_NO_VIGENTE"
    pago = p.registrar_pago(operador, t, nuevo, fecha_pago=_hoy(), medio="CAJA_MUNICIPAL", numero_comprobante="A1")
    assert pago.monto == Decimal("15000")
    nuevo.monto = Decimal("99999")
    nuevo.save()
    pago.refresh_from_db()
    assert pago.monto == Decimal("15000")


def test_superposicion_de_aranceles_invalida():
    from django.core.exceptions import ValidationError

    a = Arancel(tipo_tramite=tipo("PRIMERA"), concepto="Tasa PRIMERA", monto=1, vigente_desde=_hoy())
    with pytest.raises(ValidationError):
        a.full_clean()


def test_tu11_comprobante_duplicado(operador):
    t1 = documentacion_completa(iniciar(operador), operador)
    t2 = documentacion_completa(iniciar(operador), operador)
    a = Arancel.objects.get(tipo_tramite=tipo("PRIMERA"))
    pago = p.registrar_pago(operador, t1, a, fecha_pago=_hoy(), medio="CAJA_MUNICIPAL", numero_comprobante="X-1")
    with pytest.raises(ErrorNegocio) as err:
        p.registrar_pago(operador, t2, a, fecha_pago=_hoy(), medio="CAJA_MUNICIPAL", numero_comprobante="x-1")
    assert err.value.codigo == "COMPROBANTE_DUPLICADO"
    p.registrar_pago(operador, t2, a, fecha_pago=_hoy(), medio="TRANSFERENCIA", numero_comprobante="X-1")  # otro medio: válido
    from .conftest import crear_usuario

    sup = crear_usuario("Supervisor")
    p.anular_pago(sup, pago, "Error de carga")
    pago.refresh_from_db()
    assert pago.estado == Pago.Estado.ANULADO


def test_rn_pag_04_t3_exige_pagos(operador):
    t = documentacion_completa(iniciar(operador), operador)
    with pytest.raises(ErrorNegocio) as err:
        s.cambiar_estado(t, Estado.EN_EVALUACION, operador)
    assert err.value.codigo == "PAGO_PENDIENTE"


def test_ca04_monto_no_editable(operador):
    t = documentacion_completa(iniciar(operador), operador)
    a = Arancel.objects.get(tipo_tramite=tipo("PRIMERA"))
    c = cliente(operador)
    r = c.post(
        f"/tramites/{t.numero}/pagos/nuevo/",
        {"arancel": a.pk, "fecha_pago": _hoy().isoformat(), "medio": "CAJA_MUNICIPAL", "numero_comprobante": "Z-9", "monto": "1"},
    )
    assert r.status_code == 302
    assert Pago.objects.get(numero_comprobante="Z-9").monto == a.monto


def test_rn_exa_01_solo_en_evaluacion(operador, evaluador):
    t = iniciar(operador)
    with pytest.raises(EstadoInvalido):
        e.registrar_examen(evaluador, t, "PSICOFISICO", "APTO")


def test_tu12_intentos_y_dias_entre_intentos(operador, evaluador):
    t = a_evaluacion(iniciar(operador), operador)
    e.registrar_examen(evaluador, t, "PSICOFISICO", "APTO")
    ahora = timezone.now()
    e.registrar_examen(evaluador, t, "TEORICO", "DESAPROBADO", puntaje=40, fecha=ahora - dt.timedelta(days=20))
    with pytest.raises(ErrorNegocio) as err:
        e.registrar_examen(evaluador, t, "TEORICO", "DESAPROBADO", puntaje=40, fecha=ahora - dt.timedelta(days=18))
    assert err.value.codigo == "PLAZO_ENTRE_INTENTOS"
    e.registrar_examen(evaluador, t, "TEORICO", "DESAPROBADO", puntaje=40, fecha=ahora - dt.timedelta(days=10))
    e.registrar_examen(evaluador, t, "TEORICO", "DESAPROBADO", puntaje=40, fecha=ahora)  # 3er intento agota
    t.refresh_from_db()
    assert t.estado == Estado.RECHAZADO  # T7 / TI-06
    assert "intentos" in t.motivo_rechazo


def test_tu13_no_apto_rechaza(operador, evaluador):
    t = a_evaluacion(iniciar(operador), operador)
    e.registrar_examen(evaluador, t, "PSICOFISICO", "NO_APTO")
    t.refresh_from_db()
    assert t.estado == Estado.RECHAZADO
    h = t.historial.last()
    assert h.estado_nuevo == Estado.RECHAZADO and h.usuario is None


def test_rn_exa_02_psicofisico_primero(operador, evaluador):
    t = a_evaluacion(iniciar(operador), operador)
    with pytest.raises(ErrorNegocio) as err:
        e.registrar_examen(evaluador, t, "TEORICO", "APROBADO", puntaje=90)
    assert err.value.codigo == "PSICOFISICO_PENDIENTE"


def test_ca05_todo_aprobado_pasa_a_autorizacion(operador, evaluador):
    from .conftest import aprobar_examenes

    t = aprobar_examenes(a_evaluacion(iniciar(operador), operador), evaluador, restricciones="Uso de lentes")
    assert t.estado == Estado.PENDIENTE_AUTORIZACION


def test_rn_exa_06_anulacion(operador, evaluador):
    from .conftest import crear_usuario

    t = a_evaluacion(iniciar(operador), operador)
    ex = e.registrar_examen(evaluador, t, "PSICOFISICO", "APTO")
    otro = crear_usuario("Evaluador")
    from django.core.exceptions import PermissionDenied

    with pytest.raises(PermissionDenied):
        e.anular_examen(otro, ex, "error")
    Examen.objects.filter(pk=ex.pk).update(creado_en=timezone.now() - dt.timedelta(hours=25))
    with pytest.raises(PermissionDenied):
        e.anular_examen(evaluador, ex, "error")
    sup = crear_usuario("Supervisor")
    e.anular_examen(sup, ex, "Se cargó en el trámite equivocado")
    ex.refresh_from_db()
    assert ex.anulado and ex.anulado_por == sup


def test_rn_exa_08_practico_por_categoria(operador, evaluador, supervisor):
    t = a_evaluacion(iniciar(operador, categorias=("B.1", "A.1.2")), operador)
    e.registrar_examen(evaluador, t, "PSICOFISICO", "APTO")
    e.registrar_examen(evaluador, t, "TEORICO", "APROBADO", puntaje=90)
    ahora = timezone.now()
    for d in (30, 20, 10):
        e.registrar_examen(
            evaluador,
            t,
            "PRACTICO",
            "DESAPROBADO",
            categoria=t.categorias.get(categoria__codigo="A.1.2").categoria,
            fecha=ahora - dt.timedelta(days=d),
        )
    assert t.categorias.get(categoria__codigo="A.1.2").resultado == "DENEGADA"
    t.refresh_from_db()
    assert t.estado == Estado.EN_EVALUACION
    e.registrar_examen(evaluador, t, "PRACTICO", "APROBADO", categoria=t.categorias.get(categoria__codigo="B.1").categoria)
    t.refresh_from_db()
    assert t.estado == Estado.PENDIENTE_AUTORIZACION  # TI-04
    t = s.autorizar(supervisor, t, t.version)
    assert dict(t.categorias.values_list("categoria__codigo", "resultado")) == {"A.1.2": "DENEGADA", "B.1": "OTORGADA"}


def test_ca05_bandeja_datos_minimos(operador, evaluador):
    from apps.turnos import services as turnos
    from apps.turnos.models import Agenda

    t = a_evaluacion(iniciar(operador), operador)
    agenda = Agenda.objects.create(
        nombre="Psico",
        tipo="PSICOFISICO",
        dias_semana=list(range(7)),
        hora_desde=dt.time(0, 0),
        hora_hasta=dt.time(23, 59),
        duracion_min=60,
        cupo_por_franja=5,
    )
    turnos.reservar(operador, agenda, _hoy(), dt.time(0, 0), t.ciudadano, t)
    html = cliente(evaluador).get("/examenes/bandeja/").content.decode()
    assert t.ciudadano.nombre_completo in html and t.numero in html
    assert t.ciudadano.telefono not in html and "385 4000000" not in html
