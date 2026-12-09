"""Ramas de error y casos borde de la capa de servicios (cobertura ≥ 90 %, §16.1)."""

import datetime as dt

import pytest
from django.contrib.sessions.models import Session
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.catalogos.models import Arancel
from apps.ciudadanos import services as ciu
from apps.core import parametros
from apps.core.excepciones import ErrorNegocio, EstadoInvalido
from apps.core.models import Parametro
from apps.core.permisos import ADMINISTRADOR, OPERADOR, SUPERVISOR
from apps.cuentas import services as cuentas
from apps.cuentas.models import Usuario
from apps.examenes import services as exa
from apps.licencias import services as lic
from apps.pagos import services as pag
from apps.tramites import services as s
from apps.tramites.models import Estado
from apps.turnos import services as tur
from apps.turnos.models import Agenda, Turno

from .conftest import (
    a_evaluacion,
    a_pendiente_autorizacion,
    archivo_pdf,
    categoria,
    cliente,
    crear_ciudadano,
    crear_usuario,
    documentacion_completa,
    iniciar,
    tipo,
)


def _hoy():
    return timezone.localdate()


def _png():
    import base64

    return SimpleUploadedFile(
        "f.png",
        base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="),
        content_type="image/png",
    )


# --- Ciudadanos -----------------------------------------------------------------------------


def test_ciudadanos_casos_borde(operador):
    assert ciu.normalizar_documento("PAS", " ab123456 ") == "AB123456"
    with pytest.raises(ValidationError):
        ciu.normalizar_documento("PAS", "!")
    assert ciu.buscar_por_documento("DNI", "x") is None
    with pytest.raises(ValidationError):
        ciu.validar_fecha_nacimiento(_hoy().replace(year=_hoy().year - 130))
    datos = {
        "tipo_documento": "DNI",
        "numero_documento": "40111222",
        "sexo": "F",
        "apellido": "A",
        "nombre": "B",
        "fecha_nacimiento": dt.date(1990, 1, 1),
    }
    c = ciu.crear_ciudadano(operador, datos, foto=_png())
    assert c.foto.mime_type == "image/png"
    with pytest.raises(ValidationError):
        ciu.actualizar_ciudadano(operador, c, {}, foto=archivo_pdf())
    otro = crear_ciudadano()
    with pytest.raises(ErrorNegocio):
        ciu.actualizar_ciudadano(operador, otro, {"numero_documento": "40.111.222"})
    ciu.actualizar_ciudadano(operador, otro, {"numero_documento": "40111223", "fecha_nacimiento": dt.date(1980, 1, 1)})
    with pytest.raises(PermissionDenied):
        ciu.crear_ciudadano(crear_usuario("Evaluador"), datos)
    r = cliente(operador).get(f"/ciudadanos/{c.uuid}/informe.pdf")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")


# --- Cuentas --------------------------------------------------------------------------------


def test_cuentas_ciclo_completo(db):
    admin = crear_usuario(ADMINISTRADOR)
    crear_usuario(ADMINISTRADOR)
    with pytest.raises(ErrorNegocio):
        cuentas.crear_usuario(admin, {"username": "x", "first_name": "a", "last_name": "b"}, {"Inexistente"})
    u, clave = cuentas.crear_usuario(admin, {"username": "nuevo", "first_name": "N", "last_name": "U", "email": ""}, {OPERADOR})
    assert u.email is None and u.debe_cambiar_password and u.check_password(clave) and len(clave) == 14
    cuentas.actualizar_usuario(admin, u, {"first_name": "Nora", "is_active": True}, {OPERADOR, SUPERVISOR})
    u.refresh_from_db()
    assert u.first_name == "Nora" and set(u.roles) == {OPERADOR, SUPERVISOR}
    c = cliente(u)
    assert Session.objects.count() == 1
    nueva = cuentas.restablecer_password(admin, u)
    assert Usuario.objects.get(pk=u.pk).check_password(nueva) and Session.objects.count() == 0
    with pytest.raises(ErrorNegocio):
        cuentas.restablecer_password(admin, admin)
    TOTPDevice.objects.create(user=u, confirmed=True)
    cuentas.restablecer_2fa(admin, u)
    assert not TOTPDevice.objects.filter(user=u).exists()
    cuentas.actualizar_usuario(admin, u, {"is_active": False}, {OPERADOR})
    assert not Usuario.objects.get(pk=u.pk).is_active
    with pytest.raises(ErrorNegocio):
        cuentas.actualizar_usuario(admin, admin, {"is_active": False}, set(admin.roles))
    assert c.get("/").status_code == 302


def test_cuentas_vistas(db):
    admin = crear_usuario(ADMINISTRADOR)
    crear_usuario(ADMINISTRADOR)
    c = cliente(admin)
    r = c.post("/admin-sistema/usuarios/nuevo/", {"username": "pepe", "first_name": "Pepe", "last_name": "P", "roles": [OPERADOR]})
    assert r.status_code == 200 and "No se vuelve a mostrar" in r.content.decode()
    pepe = Usuario.objects.get(username="pepe")
    r = c.post(
        f"/admin-sistema/usuarios/{pepe.pk}/editar/",
        {"username": "pepe", "first_name": "Pepe", "last_name": "Q", "is_active": "on", "roles": [OPERADOR]},
    )
    assert r.status_code == 302
    assert c.post(f"/admin-sistema/usuarios/{pepe.pk}/reset-password/").status_code == 200
    assert c.post(f"/admin-sistema/usuarios/{pepe.pk}/reset-2fa/").status_code == 302
    assert c.post(f"/admin-sistema/usuarios/{admin.pk}/reset-2fa/").status_code == 403
    assert c.post(f"/admin-sistema/usuarios/{pepe.pk}/desactivar/").status_code == 302
    r = c.post("/cuenta/password/", {"actual": "Clave-Segura-123", "nueva": "OtraClave-Muy-Larga-77", "repetir": "OtraClave-Muy-Larga-77"})
    assert r.status_code == 302
    r = c.post("/cuenta/password/", {"actual": "mal", "nueva": "1234567890", "repetir": "x"})
    assert r.status_code == 200
    assert c.post("/logout/").status_code == 302


def test_configurar_2fa(db):
    from django_otp.oath import totp

    op = crear_usuario(OPERADOR, con_2fa=False)
    c = cliente(op, verificado=False)
    assert c.get("/cuenta/2fa/configurar/").status_code == 200
    d = TOTPDevice.objects.get(user=op, confirmed=False)
    assert c.post("/cuenta/2fa/configurar/", {"codigo": "000000"}).status_code == 200
    d.refresh_from_db()
    d.throttle_reset()  # django-otp demora los reintentos tras un código incorrecto
    assert c.post("/cuenta/2fa/configurar/", {"codigo": f"{totp(d.bin_key):06d}"}).status_code == 302
    assert TOTPDevice.objects.get(user=op).confirmed and c.get("/tramites/").status_code == 200


# --- Trámites -------------------------------------------------------------------------------


@pytest.mark.usefixtures("catalogos")
def test_tramites_guardas_y_errores(operador, supervisor, evaluador):
    tipo_otro = tipo("OTRO")
    tipo_otro.activo = False
    tipo_otro.save()
    with pytest.raises(ErrorNegocio):
        s.crear_tramite(operador, crear_ciudadano(), tipo_otro, [])
    with pytest.raises(ErrorNegocio):
        s.crear_tramite(operador, crear_ciudadano(), tipo("PRIMERA"), [])
    b2 = categoria("B.2")
    b2.activo = False
    b2.save()
    with pytest.raises(ErrorNegocio):
        iniciar(operador, categorias=("B.2",))
    with pytest.raises(ErrorNegocio):
        s.crear_tramite(operador, crear_ciudadano(), tipo("RENOVACION"), [categoria("B.1")])
    c1, c2 = crear_ciudadano(), crear_ciudadano()
    ajena = lic.registrar_licencia_historica(
        operador,
        c2,
        numero_oficial="AJ-1",
        fecha_emision=_hoy() - dt.timedelta(days=10),
        fecha_vencimiento=_hoy() + dt.timedelta(days=100),
        categorias=[categoria("B.1")],
    )
    with pytest.raises(ErrorNegocio):
        s.crear_tramite(operador, c1, tipo("RENOVACION"), [categoria("B.1")], licencia_previa=ajena)
    # Renovación con licencia externa y antigüedad declarada (RN-TRA-05)
    t = s.crear_tramite(
        operador,
        c1,
        tipo("AMPLIACION"),
        [categoria("C.1")],
        licencia_previa_numero_externo="EXT-9",
        antiguedad_declarada_desde=_hoy() - dt.timedelta(days=800),
    )
    assert t.licencia_previa_numero_externo == "EXT-9"
    t = s.editar_tramite(
        operador, t, t.version, categorias=[categoria("D.1")], motivo="cambio", denuncia_numero="", licencia_previa_numero_externo="EXT-10"
    )
    assert list(t.categorias.values_list("categoria__codigo", flat=True)) == ["D.1"]
    d = t.documentos.first()
    with pytest.raises(ErrorNegocio):
        s.verificar_documento(operador, d)  # sin archivo
    with pytest.raises(ErrorNegocio):
        s.marcar_no_aplica(operador, d, "")
    s.marcar_no_aplica(operador, d, "Presentó original en mesa de entradas")
    s.subir_documento(operador, t.documentos.last(), archivo_pdf())
    s.verificar_documento(operador, t.documentos.last())
    with pytest.raises(EstadoInvalido):
        s.subir_documento(operador, t.documentos.last(), archivo_pdf())
    # T4b sobre trámite con exámenes, T3 sobre trámite sin exámenes
    t2 = documentacion_completa(iniciar(operador), operador)
    with pytest.raises(ErrorNegocio):
        s.cambiar_estado(t2, Estado.PENDIENTE_AUTORIZACION, operador)
    with pytest.raises(PermissionDenied):
        s.cambiar_estado(t2, Estado.ANULADO, operador, "x")
    t3 = a_evaluacion(iniciar(operador), operador)
    with pytest.raises(ErrorNegocio):
        s.cambiar_estado(t3, Estado.PENDIENTE_AUTORIZACION, operador)
    with pytest.raises(EstadoInvalido):
        s.cambiar_estado(t3, Estado.RECHAZADO, operador, "x")
    # T6 rechazo por supervisor con motivo, T8/T9 sin licencia/entrega
    t4 = a_pendiente_autorizacion(iniciar(operador), operador, evaluador)
    with pytest.raises(ErrorNegocio):
        s.rechazar(supervisor, t4, t4.version, "")
    t4 = s.rechazar(supervisor, t4, t4.version, "Documentación apócrifa")
    assert t4.estado == Estado.RECHAZADO and t4.motivo_rechazo == "Documentación apócrifa"
    t5 = s.autorizar(supervisor, a_pendiente_autorizacion(iniciar(operador), operador, evaluador), None)
    with pytest.raises(ErrorNegocio):
        s.cambiar_estado(t5, Estado.LISTO_PARA_ENTREGA, operador)
    assert s.acciones_disponibles(t5, operador) == []


@pytest.mark.usefixtures("catalogos")
def test_tramites_vistas(operador, supervisor):
    t = iniciar(operador)
    c = cliente(operador)
    r = c.post(f"/tramites/{t.numero}/editar/", {"version": t.version, "categorias": [categoria("B.1").pk], "motivo": "edit"})
    assert r.status_code == 302
    assert c.post(f"/tramites/{t.numero}/estado/", {"nuevo_estado": "NO_EXISTE"}).status_code == 303
    r = c.post(f"/tramites/{t.numero}/estado/", {"nuevo_estado": "OBSERVADO", "version": 1, "comentario": "x"})
    assert r.status_code == 303  # versión vieja: conflicto informado al usuario
    assert c.get("/tramites/?estado=INICIADO&q=TR").status_code == 200
    d = t.documentos.first()
    assert c.post(f"/tramites/{t.numero}/documentos/{d.pk}/subir/").status_code == 303
    assert c.post(f"/tramites/{t.numero}/documentos/{d.pk}/no-aplica/", {"motivo": "Exento"}).status_code == 302
    r = c.post(f"/tramites/{t.numero}/estado/", {"nuevo_estado": "OBSERVADO", "version": 1}, HTTP_ACCEPT="application/json")
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "CONFLICTO_VERSION"


# --- Exámenes -------------------------------------------------------------------------------


@pytest.mark.usefixtures("catalogos")
def test_examenes_validaciones(operador, evaluador, supervisor):
    t = a_evaluacion(iniciar(operador), operador)
    casos = [
        dict(tipo="PSICOFISICO", resultado="APROBADO"),
        dict(tipo="PSICOFISICO", resultado="APTO_CON_RESTRICCIONES", restricciones=""),
        dict(tipo="PRACTICO", resultado="APROBADO"),
        dict(tipo="PRACTICO", resultado="APROBADO", categoria=categoria("D.1")),
    ]
    for caso in casos:
        with pytest.raises(ErrorNegocio):
            exa.registrar_examen(evaluador, t, caso.pop("tipo"), caso.pop("resultado"), **caso)
    exa.registrar_examen(evaluador, t, "PSICOFISICO", "APTO")
    with pytest.raises(ErrorNegocio):
        exa.registrar_examen(evaluador, t, "PSICOFISICO", "APTO")  # ya aprobado
    with pytest.raises(ErrorNegocio):
        exa.registrar_examen(evaluador, t, "TEORICO", "APROBADO")  # sin puntaje
    renov = a_evaluacion(iniciar(operador, codigo="RENOVACION", licencia_previa_numero_externo="X-1"), operador)
    with pytest.raises(ErrorNegocio):
        exa.registrar_examen(evaluador, renov, "TEORICO", "APROBADO", puntaje=90)
    # anulación de práctico revierte DENEGADA
    ahora = timezone.now()
    b1 = categoria("B.1")
    exa.registrar_examen(evaluador, t, "TEORICO", "APROBADO", puntaje=70)
    ultimos = [
        exa.registrar_examen(evaluador, t, "PRACTICO", "AUSENTE", categoria=b1, fecha=ahora - dt.timedelta(days=d)) for d in (30, 20)
    ]
    Parametro.objects.create(clave="EXAMEN_MAX_INTENTOS", valor="2")
    t.refresh_from_db()
    assert parametros.entero("EXAMEN_MAX_INTENTOS") == 2
    with pytest.raises(ErrorNegocio):
        exa.registrar_examen(evaluador, t, "PRACTICO", "APROBADO", categoria=b1)
    exa.anular_examen(supervisor, ultimos[-1], "Ausente mal cargado")
    with pytest.raises(EstadoInvalido):
        exa.anular_examen(supervisor, ultimos[-1], "otra vez")
    with pytest.raises(ErrorNegocio):
        exa.anular_examen(supervisor, ultimos[0], "")
    exa.registrar_examen(evaluador, t, "PRACTICO", "APROBADO", categoria=b1)
    t.refresh_from_db()
    assert t.estado == Estado.PENDIENTE_AUTORIZACION
    with pytest.raises(EstadoInvalido):
        exa.anular_examen(supervisor, ultimos[0], "fuera de evaluación")
    assert list(exa.bandeja(_hoy())) == []


@pytest.mark.usefixtures("catalogos")
def test_examen_ausente_no_cuenta_si_parametro_falso(operador, evaluador):
    Parametro.objects.create(clave="EXAMEN_AUSENTE_CUENTA_INTENTO", valor="false")
    Parametro.objects.create(clave="EXAMEN_DIAS_ENTRE_INTENTOS", valor="0")
    t = a_evaluacion(iniciar(operador), operador)
    for _ in range(4):
        exa.registrar_examen(evaluador, t, "PSICOFISICO", "AUSENTE")
    assert exa.intentos_usados(t, "PSICOFISICO") == 0


# --- Pagos ----------------------------------------------------------------------------------


@pytest.mark.usefixtures("catalogos")
def test_pagos_errores(operador, supervisor):
    t = documentacion_completa(iniciar(operador), operador)
    a = Arancel.objects.get(tipo_tramite=tipo("PRIMERA"))
    with pytest.raises(ErrorNegocio):
        pag.registrar_pago(operador, t, a, fecha_pago=_hoy() + dt.timedelta(days=1), medio="OTRO", numero_comprobante="1")
    with pytest.raises(ErrorNegocio):
        pag.registrar_pago(operador, t, a, fecha_pago=_hoy(), medio="OTRO", numero_comprobante="  ")
    p = pag.registrar_pago(operador, t, a, fecha_pago=_hoy(), medio="OTRO", numero_comprobante="r-1", comprobante=archivo_pdf())
    assert p.numero_comprobante == "R-1" and p.comprobante_archivo.propietario_tipo == "pago"
    with pytest.raises(ErrorNegocio):
        pag.anular_pago(supervisor, p, "")
    pag.anular_pago(supervisor, p, "error")
    with pytest.raises(EstadoInvalido):
        pag.anular_pago(supervisor, p, "error")
    s.anular(supervisor, t, None, "fin")
    with pytest.raises(EstadoInvalido):
        pag.registrar_pago(operador, t, a, fecha_pago=_hoy(), medio="OTRO", numero_comprobante="2")
    r = cliente(operador).get(f"/api/aranceles/vigentes/?tramite={t.numero}").json()
    assert r["ok"] and r["data"][0]["concepto"] == a.concepto


# --- Licencias ------------------------------------------------------------------------------


@pytest.mark.usefixtures("catalogos")
def test_licencias_errores(operador, evaluador, supervisor):
    assert lic._sumar_anios(dt.date(2024, 2, 29), 1) == dt.date(2025, 2, 28)
    c = crear_ciudadano()
    with pytest.raises(ErrorNegocio):
        lic.registrar_licencia_historica(operador, c, numero_oficial=" ", fecha_emision=_hoy(), fecha_vencimiento=_hoy(), categorias=[])
    with pytest.raises(ErrorNegocio):
        lic.registrar_licencia_historica(operador, c, numero_oficial="Z", fecha_emision=_hoy(), fecha_vencimiento=_hoy(), categorias=[])
    with pytest.raises(ErrorNegocio):
        lic.registrar_licencia_historica(
            operador,
            c,
            numero_oficial="Z",
            fecha_emision=_hoy() - dt.timedelta(days=5),
            fecha_vencimiento=_hoy() + dt.timedelta(days=5),
            categorias=[],
        )
    lic.registrar_licencia_historica(
        operador,
        c,
        numero_oficial="Z",
        fecha_emision=_hoy() - dt.timedelta(days=5),
        fecha_vencimiento=_hoy() + dt.timedelta(days=5),
        categorias=[categoria("B.1")],
        respaldo=archivo_pdf(),
    )
    with pytest.raises(ErrorNegocio):
        lic.registrar_licencia_historica(
            operador,
            c,
            numero_oficial="Z2",
            fecha_emision=_hoy() - dt.timedelta(days=5),
            fecha_vencimiento=_hoy() + dt.timedelta(days=5),
            categorias=[categoria("B.1")],
        )
    assert [x.numero_oficial for x in lic.proximas_a_vencer(10)] == ["Z"]
    t = iniciar(operador)
    with pytest.raises(EstadoInvalido):
        lic.registrar_licencia(operador, t, numero_oficial="Q", fecha_emision=_hoy())
    t = s.autorizar(supervisor, a_pendiente_autorizacion(iniciar(operador), operador, evaluador), None)
    with pytest.raises(ErrorNegocio):
        lic.registrar_licencia(operador, t, numero_oficial="Q", fecha_emision=_hoy() + dt.timedelta(days=1))
    with pytest.raises(ErrorNegocio):
        lic.registrar_licencia(
            operador,
            t,
            numero_oficial="Q",
            fecha_emision=_hoy(),
            fecha_vencimiento=_hoy() - dt.timedelta(days=1),
            comentario_vencimiento="x",
        )
    from apps.core.excepciones import ConflictoConcurrencia

    with pytest.raises(ConflictoConcurrencia):
        lic.registrar_licencia(operador, t, numero_oficial="Q", fecha_emision=_hoy(), version=999)
    licencia = lic.registrar_licencia(operador, t, numero_oficial="Q", fecha_emision=_hoy())
    Parametro.objects.create(clave="ENTREGA_TERCEROS_PERMITIDA", valor="false")
    with pytest.raises(ErrorNegocio):
        lic.registrar_entrega(operador, licencia, receptor_es_titular=False, autorizacion=archivo_pdf())
    Parametro.objects.filter(clave="ENTREGA_TERCEROS_PERMITIDA").update(valor="true")
    with pytest.raises(ErrorNegocio):
        lic.registrar_entrega(operador, licencia, receptor_es_titular=False, autorizacion=archivo_pdf())
    with pytest.raises(ErrorNegocio):
        lic.registrar_entrega(
            operador,
            licencia,
            receptor_es_titular=False,
            autorizacion=archivo_pdf(),
            receptor_numero_documento="12",
            receptor_nombre_completo="X",
        )
    lic.registrar_entrega(operador, licencia, receptor_es_titular=True)
    with pytest.raises(EstadoInvalido):
        lic.registrar_entrega(operador, licencia, receptor_es_titular=True)
    oc = cliente(operador)
    assert oc.get(f"/licencias/{licencia.pk}/entrega/").status_code == 200
    assert oc.get("/licencias/?q=Q&estado=VIGENTE").status_code == 200


# --- Turnos ---------------------------------------------------------------------------------


@pytest.mark.usefixtures("catalogos")
def test_turnos_errores(operador):
    agenda = Agenda.objects.create(
        nombre="A",
        tipo="ATENCION",
        dias_semana=list(range(7)),
        hora_desde=dt.time(8, 0),
        hora_hasta=dt.time(9, 0),
        duracion_min=30,
        cupo_por_franja=5,
    )
    manana = _hoy() + dt.timedelta(days=1)
    c = crear_ciudadano()
    with pytest.raises(ErrorNegocio):
        tur.reservar(operador, agenda, _hoy() - dt.timedelta(days=1), dt.time(8, 0), c)
    t_otro = iniciar(operador)
    with pytest.raises(ErrorNegocio):
        tur.reservar(operador, agenda, manana, dt.time(8, 0), c, t_otro)
    turno = tur.reservar(operador, agenda, manana, dt.time(8, 0), c)
    with pytest.raises(ErrorNegocio):
        tur.reservar(operador, agenda, manana, dt.time(8, 30), c)
    with pytest.raises(EstadoInvalido):
        tur.cambiar_estado_turno(operador, turno, Turno.Estado.ATENDIDO)
    tur.cambiar_estado_turno(operador, turno, Turno.Estado.PRESENTE)
    tur.cambiar_estado_turno(operador, turno, Turno.Estado.ATENDIDO, "ok")
    with pytest.raises(EstadoInvalido):
        tur.reprogramar(operador, turno, manana, dt.time(8, 30))
    with pytest.raises(ErrorNegocio):
        tur.marcar_ausentes(operador, manana)
    agenda.activo = False
    agenda.save()
    assert tur.franjas(agenda, manana) == []
    oc = cliente(operador)
    agenda.activo = True
    agenda.save()
    r = oc.get(f"/api/turnos/disponibilidad/?agenda={agenda.pk}&fecha={manana.isoformat()}").json()
    assert r["ok"] and r["data"]["habilitado"] and r["data"]["franjas"][0]["disponibles"] == 4
    assert oc.get(f"/api/turnos/disponibilidad/?agenda={agenda.pk}&fecha=xx").status_code == 400
    r = oc.post(
        "/turnos/nuevo/",
        {"agenda": agenda.pk, "fecha": manana.isoformat(), "hora": "08:30", "documento": crear_ciudadano().numero_documento},
    )
    assert r.status_code == 302
    assert oc.get(f"/turnos/?agenda={agenda.pk}&fecha={manana.isoformat()}").status_code == 200


def test_sesion_expira_segun_parametro(db):
    Parametro.objects.create(clave="SESION_INACTIVIDAD_MIN", valor="5")
    c = cliente(crear_usuario(OPERADOR))
    c.get("/")
    assert c.session.get_expiry_age() == 300


def test_limite_de_peticiones(db, settings):
    from django.core.cache import cache

    cache.clear()
    c = cliente(crear_usuario(OPERADOR))
    codigos = [c.get("/api/ciudadanos/buscar/?documento=1").status_code for _ in range(125)]
    assert codigos[0] == 200 and codigos[-1] == 429
    cache.clear()


def test_politica_filtrar_cambios():
    from apps.core.policies import datos_sensibles as p

    assert p.filtrar_cambios("usuario", {"password": [1, 2], "first_name": ["a", "b"]}) == {"first_name": ["a", "b"]}
    assert p.filtrar_cambios("examen", {"restricciones": ["", "x"]}) == {"restricciones": ["[protegido]", "[protegido]"]}
    assert p.campos_para_reporte("ciudadano", ["apellido", "grupo_sanguineo"]) == ["apellido"]
    assert p.ocultar("x", False) == "[protegido]" and p.ocultar("x", True) == "x"


def test_comandos_programados(db, capsys):
    from django.core.management import call_command

    call_command("vencer_tramites")
    call_command("vencer_licencias")
    call_command("listar_retencion_vencida")
    Parametro.objects.create(clave="RETENCION_DOCUMENTOS_ANIOS", valor="5")
    call_command("listar_retencion_vencida")
    salida = capsys.readouterr().out
    assert "Trámites vencidos: 0" in salida and "Total: 0" in salida
