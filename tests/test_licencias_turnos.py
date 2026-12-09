import datetime as dt
import threading

import pytest
from django.db import connection
from django.utils import timezone

from apps.catalogos.models import ReglaVigencia
from apps.core.excepciones import ErrorNegocio
from apps.licencias import services as lic
from apps.licencias.models import Licencia
from apps.tramites import services as s
from apps.tramites.models import Estado
from apps.turnos import services as turnos
from apps.turnos.models import Agenda, FeriadoOCierre, Turno

from .conftest import a_pendiente_autorizacion, archivo_pdf, categoria, cliente, crear_ciudadano, iniciar


def _aprobado(operador, evaluador, supervisor, ciudadano=None, **kw):
    t = a_pendiente_autorizacion(iniciar(operador, ciudadano, **kw), operador, evaluador)
    return s.autorizar(supervisor, t, t.version)


@pytest.mark.usefixtures("catalogos")
def test_tu16_vencimiento_por_regla_y_manual(operador, evaluador, supervisor):
    c = crear_ciudadano(edad=30)
    hoy = timezone.localdate()
    assert lic.calcular_vencimiento(c, [categoria("B.1")], hoy, es_primera=False) == hoy.replace(year=hoy.year + 5)
    assert lic.calcular_vencimiento(c, [categoria("D.1")], hoy, es_primera=False) == hoy.replace(year=hoy.year + 2)
    ReglaVigencia.objects.all().delete()
    t = _aprobado(operador, evaluador, supervisor, c)
    with pytest.raises(ErrorNegocio) as e:
        lic.registrar_licencia(operador, t, numero_oficial="N1", fecha_emision=hoy)
    assert e.value.codigo == "VENCIMIENTO_MANUAL"
    with pytest.raises(ErrorNegocio):
        lic.registrar_licencia(operador, t, numero_oficial="N1", fecha_emision=hoy, fecha_vencimiento=hoy + dt.timedelta(days=900))
    licencia = lic.registrar_licencia(
        operador,
        t,
        numero_oficial="N1",
        fecha_emision=hoy,
        fecha_vencimiento=hoy + dt.timedelta(days=900),
        comentario_vencimiento="Según carnet oficial",
    )
    assert licencia.fecha_vencimiento == hoy + dt.timedelta(days=900)


@pytest.mark.usefixtures("catalogos")
def test_tu15_y_ca07_licencia_reemplaza_anterior(operador, evaluador, supervisor):
    c = crear_ciudadano(edad=40)
    hoy = timezone.localdate()
    anterior = lic.registrar_licencia_historica(
        operador,
        c,
        numero_oficial="H-9",
        fecha_emision=hoy - dt.timedelta(days=2000),
        fecha_vencimiento=hoy + dt.timedelta(days=10),
        categorias=[categoria("B.1")],
    )
    t = _aprobado(operador, evaluador, supervisor, c, codigo="AMPLIACION", categorias=("A.1.2",))
    nueva = lic.registrar_licencia(operador, t, numero_oficial="LN-100", fecha_emision=hoy)
    anterior.refresh_from_db()
    t.refresh_from_db()
    assert anterior.estado == Licencia.Estado.REEMPLAZADA and nueva.estado == Licencia.Estado.VIGENTE
    assert t.estado == Estado.LISTO_PARA_ENTREGA
    assert set(nueva.categorias.values_list("categoria__codigo", flat=True)) == {"A.1.2", "B.1"}
    b1 = nueva.categorias.get(categoria__codigo="B.1")
    assert b1.fecha_otorgamiento_original == hoy - dt.timedelta(days=2000)  # antigüedad conservada
    with pytest.raises(ErrorNegocio):
        lic.registrar_licencia_historica(
            operador,
            c,
            numero_oficial="LN-100",
            fecha_emision=hoy,
            fecha_vencimiento=hoy + dt.timedelta(days=5),
            categorias=[categoria("B.1")],
        )


@pytest.mark.usefixtures("catalogos")
def test_rn_exa_07_restricciones_copiadas(operador, evaluador, supervisor):
    from .conftest import a_evaluacion, aprobar_examenes

    t = aprobar_examenes(a_evaluacion(iniciar(operador), operador), evaluador, restricciones="Uso de lentes")
    t = s.autorizar(supervisor, t, t.version)
    licencia = lic.registrar_licencia(operador, t, numero_oficial="LN-7", fecha_emision=timezone.localdate())
    assert licencia.restricciones == "Uso de lentes"


@pytest.mark.usefixtures("catalogos")
def test_tu17_entrega_a_tercero_sin_autorizacion(operador, evaluador, supervisor):
    t = _aprobado(operador, evaluador, supervisor)
    licencia = lic.registrar_licencia(operador, t, numero_oficial="LN-8", fecha_emision=timezone.localdate())
    with pytest.raises(ErrorNegocio) as e:
        lic.registrar_entrega(
            operador,
            licencia,
            receptor_es_titular=False,
            receptor_tipo_documento="DNI",
            receptor_numero_documento="20111222",
            receptor_nombre_completo="Tercero",
        )
    assert e.value.codigo == "AUTORIZACION_OBLIGATORIA"
    lic.registrar_entrega(
        operador,
        licencia,
        receptor_es_titular=False,
        receptor_tipo_documento="DNI",
        receptor_numero_documento="20.111.222",
        receptor_nombre_completo="Tercero",
        autorizacion=archivo_pdf(),
    )
    t.refresh_from_db()
    assert t.estado == Estado.ENTREGADO and licencia.entrega.receptor_numero_documento == "20111222"
    # CA-07: constancia PDF
    r = cliente(operador).get(f"/licencias/{licencia.pk}/entrega/constancia.pdf")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")


@pytest.mark.usefixtures("catalogos")
def test_tu19_vencer_licencias(operador):
    c = crear_ciudadano()
    hoy = timezone.localdate()
    licencia = lic.registrar_licencia_historica(
        operador,
        c,
        numero_oficial="H-77",
        fecha_emision=hoy - dt.timedelta(days=100),
        fecha_vencimiento=hoy + dt.timedelta(days=1),
        categorias=[categoria("B.1")],
    )
    assert lic.vencer_licencias(hoy + dt.timedelta(days=2)) == 1
    licencia.refresh_from_db()
    assert licencia.estado == Licencia.Estado.VENCIDA


# --- Turnos ------------------------------------------------------------------------------


def _agenda(cupo=1):
    return Agenda.objects.create(
        nombre="Atención",
        tipo="ATENCION",
        dias_semana=list(range(7)),
        hora_desde=dt.time(8, 0),
        hora_hasta=dt.time(10, 0),
        duracion_min=30,
        cupo_por_franja=cupo,
    )


def _manana():
    return timezone.localdate() + dt.timedelta(days=1)


def test_ca08_cupo_y_feriado(operador):
    agenda = _agenda(cupo=1)
    turnos.reservar(operador, agenda, _manana(), dt.time(8, 0), crear_ciudadano())
    horas = [f.hora for f in turnos.disponibilidad(agenda, _manana())]
    assert dt.time(8, 0) not in horas and dt.time(8, 30) in horas
    with pytest.raises(ErrorNegocio) as e:
        turnos.reservar(operador, agenda, _manana(), dt.time(8, 0), crear_ciudadano())
    assert e.value.codigo == "SIN_CUPO"
    FeriadoOCierre.objects.create(fecha=_manana() + dt.timedelta(days=1), descripcion="Feriado")
    with pytest.raises(ErrorNegocio) as e:
        turnos.reservar(operador, agenda, _manana() + dt.timedelta(days=1), dt.time(8, 0), crear_ciudadano())
    assert e.value.codigo == "DIA_NO_HABILITADO"
    with pytest.raises(ErrorNegocio):
        turnos.reservar(operador, agenda, _manana(), dt.time(8, 10), crear_ciudadano())  # fuera de franja


def test_rn_tur_03_y_04_reprogramar_y_ausentes(operador):
    agenda = _agenda(cupo=2)
    c = crear_ciudadano()
    t = turnos.reservar(operador, agenda, _manana(), dt.time(8, 0), c)
    nuevo = turnos.reprogramar(operador, t, _manana(), dt.time(9, 0))
    t.refresh_from_db()
    assert t.estado == Turno.Estado.REPROGRAMADO and nuevo.reprogramado_desde == t
    Turno.objects.filter(pk=nuevo.pk).update(fecha=timezone.localdate() - dt.timedelta(days=1))
    assert turnos.marcar_ausentes(operador, timezone.localdate() - dt.timedelta(days=1)) == 1


@pytest.mark.django_db(transaction=True)
def test_tu18_cupo_con_reservas_concurrentes():
    from apps.core.permisos import OPERADOR

    from .conftest import crear_usuario

    operador = crear_usuario(OPERADOR)
    agenda = _agenda(cupo=3)
    ciudadanos = [crear_ciudadano() for _ in range(12)]
    errores, barrera = [], threading.Barrier(12)

    def reservar(c):
        try:
            barrera.wait()
            turnos.reservar(operador, agenda, _manana(), dt.time(8, 0), c)
        except ErrorNegocio as e:
            errores.append(e.codigo)
        finally:
            connection.close()

    hilos = [threading.Thread(target=reservar, args=(c,)) for c in ciudadanos]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    assert Turno.objects.filter(agenda=agenda, fecha=_manana(), hora=dt.time(8, 0)).count() == 3
    assert errores.count("SIN_CUPO") == 9


@pytest.mark.django_db(transaction=True)
def test_tu03_numerador_concurrente():
    from django.db import transaction

    from apps.core.services import siguiente_numero

    numeros, barrera = [], threading.Barrier(20)

    def tomar():
        try:
            barrera.wait()
            with transaction.atomic():
                numeros.append(siguiente_numero("TR", 2099))
        finally:
            connection.close()

    hilos = [threading.Thread(target=tomar) for _ in range(20)]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    assert sorted(numeros) == [f"TR-2099-{i:06d}" for i in range(1, 21)]
