import io
import os
import subprocess
import sys
import uuid

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, connection, transaction
from django.test import Client
from django.utils import timezone
from openpyxl import load_workbook

from apps.auditoria.models import RegistroAuditoria
from apps.core import permisos
from apps.core.excepciones import ErrorNegocio
from apps.core.permisos import ADMINISTRADOR, EVALUADOR, OPERADOR, ROLES, SUPERVISOR
from apps.cuentas import services as cuentas
from apps.cuentas.models import Usuario

from .conftest import a_evaluacion, archivo_pdf, cliente, crear_usuario, iniciar

N = "TR-2026-000001"
U = uuid.uuid4()

# (método, ruta, permisos requeridos, "alguno")
RUTAS = [
    ("get", "/ciudadanos/", ["ciudadano.ver"]),
    ("get", "/ciudadanos/nuevo/", ["ciudadano.editar"]),
    ("get", f"/ciudadanos/{U}/", ["ciudadano.ver"]),
    ("get", f"/ciudadanos/{U}/editar/", ["ciudadano.editar"]),
    ("get", f"/ciudadanos/{U}/informe.pdf", ["ciudadano.editar"]),
    ("get", "/api/ciudadanos/buscar/?documento=1", ["ciudadano.ver"]),
    ("get", "/tramites/", ["tramite.ver"]),
    ("get", "/tramites/nuevo/", ["tramite.crear"]),
    ("get", f"/tramites/{N}/", ["tramite.ver"]),
    ("get", f"/tramites/{N}/editar/", ["tramite.editar"]),
    ("post", f"/tramites/{N}/estado/", ["tramite.ver"]),
    ("get", f"/tramites/{N}/autorizar/", ["tramite.autorizar"]),
    ("post", f"/tramites/{N}/rechazar/", ["tramite.autorizar"]),
    ("post", f"/tramites/{N}/anular/", ["tramite.anular"]),
    ("get", f"/tramites/{N}/historial/", ["tramite.ver"]),
    ("get", f"/tramites/{N}/comprobante.pdf", ["tramite.ver"]),
    ("post", f"/tramites/{N}/documentos/1/subir/", ["tramite.editar"]),
    ("post", f"/tramites/{N}/documentos/1/verificar/", ["documento.verificar"]),
    ("post", f"/tramites/{N}/documentos/1/rechazar/", ["documento.verificar"]),
    ("post", f"/tramites/{N}/documentos/1/no-aplica/", ["documento.verificar"]),
    ("get", "/turnos/", ["turno.gestionar"]),
    ("get", "/api/turnos/disponibilidad/?agenda=1&fecha=2026-01-01", ["turno.gestionar"]),
    ("post", "/turnos/nuevo/", ["turno.gestionar"]),
    ("post", "/turnos/1/estado/", ["turno.gestionar"]),
    ("post", "/turnos/1/reprogramar/", ["turno.gestionar"]),
    ("post", "/turnos/ausentes-lote/", ["turno.gestionar"]),
    ("get", "/examenes/bandeja/", ["examen.registrar"]),
    ("get", f"/tramites/{N}/examenes/nuevo/", ["examen.registrar"]),
    ("post", "/examenes/1/anular/", ["examen.registrar", "tramite.autorizar"], True),
    ("get", f"/api/aranceles/vigentes/?tramite={N}", ["pago.registrar"]),
    ("get", f"/tramites/{N}/pagos/nuevo/", ["pago.registrar"]),
    ("post", "/pagos/1/anular/", ["pago.anular"]),
    ("get", "/pagos/", ["reporte.ver"]),
    ("get", f"/tramites/{N}/licencia/", ["licencia.registrar"]),
    ("get", "/licencias/historica/nueva/", ["licencia.registrar"]),
    ("get", "/licencias/", ["tramite.ver"]),
    ("get", "/licencias/proximas-a-vencer/", ["reporte.ver"]),
    ("get", "/licencias/1/entrega/", ["entrega.registrar"]),
    ("get", "/licencias/1/entrega/constancia.pdf", ["entrega.registrar"]),
    ("get", "/api/dashboard/resumen/", ["reporte.ver", "tramite.ver"], True),
    ("get", "/api/dashboard/serie-semanal/", ["reporte.ver", "tramite.ver"], True),
    ("get", "/reportes/", ["reporte.ver"]),
    ("get", "/reportes/REP-02/?formato=pdf", ["reporte.exportar"]),
    ("get", "/admin-sistema/usuarios/", ["usuario.gestionar"]),
    ("get", "/admin-sistema/usuarios/nuevo/", ["usuario.gestionar"]),
    ("get", "/admin-sistema/usuarios/1/editar/", ["usuario.gestionar"]),
    ("post", "/admin-sistema/usuarios/1/reset-password/", ["usuario.gestionar"]),
    ("post", "/admin-sistema/usuarios/1/reset-2fa/", ["usuario.gestionar"]),
    ("post", "/admin-sistema/usuarios/1/desactivar/", ["usuario.gestionar"]),
    ("get", "/admin-sistema/catalogos/", ["catalogo.gestionar"]),
    ("get", "/admin-sistema/catalogos/aranceles/", ["catalogo.gestionar"]),
    ("get", "/admin-sistema/catalogos/aranceles/nuevo/", ["catalogo.gestionar"]),
    ("get", "/auditoria/", ["auditoria.ver"]),
    ("get", "/auditoria/1/", ["auditoria.ver"]),
]


def _casos():
    for ruta in RUTAS:
        metodo, url, requeridos = ruta[:3]
        alguno = len(ruta) > 3
        for rol, codigos in ROLES.items():
            tiene = [c in codigos for c in requeridos]
            if any(tiene) if alguno else all(tiene):
                continue
            yield pytest.param(metodo, url, rol, id=f"{rol}-{metodo}-{url}")


@pytest.mark.parametrize("metodo,url,rol", list(_casos()))
def test_ts01_rutas_responden_403_sin_permiso(db, metodo, url, rol):
    c = cliente(crear_usuario(rol))
    r = getattr(c, metodo)(url)
    assert r.status_code == 403, f"{rol} {metodo.upper()} {url} → {r.status_code}"


def test_ts01_sin_sesion_redirige_a_login(db):
    r = Client().get("/tramites/")
    assert r.status_code in (302, 403)


def test_ts02_gestion_de_roles(db):
    admin = crear_usuario(ADMINISTRADOR)
    with pytest.raises(ErrorNegocio):
        cuentas.actualizar_usuario(admin, admin, {"first_name": "X"}, {ADMINISTRADOR, SUPERVISOR})
    # Un usuario con usuario.gestionar pero sin rol Administrador no puede asignar Administrador.
    gestor = crear_usuario(OPERADOR)
    from django.contrib.auth.models import Permission

    gestor.user_permissions.add(Permission.objects.get(codename="usuario_gestionar"))
    gestor = Usuario.objects.get(pk=gestor.pk)
    with pytest.raises(ErrorNegocio):
        cuentas.crear_usuario(gestor, {"username": "nuevo", "first_name": "N", "last_name": "N"}, {ADMINISTRADOR})
    otro = crear_usuario(OPERADOR)
    with pytest.raises(ErrorNegocio):
        cuentas.actualizar_usuario(gestor, otro, {}, {OPERADOR, ADMINISTRADOR})
    # El Administrador sí puede asignar Administrador a otro.
    cuentas.actualizar_usuario(admin, otro, {}, {OPERADOR, ADMINISTRADOR})
    assert ADMINISTRADOR in Usuario.objects.get(pk=otro.pk).roles


def test_ts03_no_se_desactiva_el_ultimo_administrador(db):
    a1 = crear_usuario(ADMINISTRADOR)
    a2 = crear_usuario(ADMINISTRADOR)
    cuentas.desactivar(a1, a2)  # queda un solo Administrador activo: a1
    with pytest.raises(ErrorNegocio):
        cuentas.desactivar(a1, a1)
    # Vía HTTP tampoco: la acción se rechaza con mensaje.
    r = cliente(a1).post(f"/admin-sistema/usuarios/{a1.pk}/desactivar/")
    assert r.status_code == 302 and Usuario.objects.get(pk=a1.pk).is_active


def test_ts03_ultimo_admin_sin_rol(db):
    a1 = crear_usuario(ADMINISTRADOR)
    a2 = crear_usuario(ADMINISTRADOR)
    cuentas.desactivar(a2, a1)  # queda solo a2
    with pytest.raises(ErrorNegocio):
        cuentas._validar_roles(a2, Usuario.objects.get(pk=a2.pk), {OPERADOR})


@pytest.mark.usefixtures("catalogos")
def test_ts04_evaluador_sin_acceso_a_documentos_pagos_contacto(operador, evaluador):
    from .conftest import crear_ciudadano

    t = a_evaluacion(iniciar(operador, crear_ciudadano(domicilio_calle="Calle Reservada", email="ana@example.org")), operador)
    c = cliente(evaluador)
    assert c.get(f"/tramites/{t.numero}/").status_code == 403
    assert c.get(f"/tramites/{t.numero}/pagos/nuevo/").status_code == 403
    assert c.get(f"/ciudadanos/{t.ciudadano.uuid}/").status_code == 403
    doc = t.documentos.exclude(archivo=None).first()
    assert c.get(f"/archivos/{doc.archivo.uuid}/").status_code == 403
    html = c.get(f"/tramites/{t.numero}/examenes/nuevo/").content.decode()
    assert t.ciudadano.nombre_completo in html
    assert "385 4000000" not in html and "Calle Reservada" not in html and "ana@example.org" not in html


@pytest.mark.usefixtures("catalogos")
def test_ts05_restricciones_ausentes_en_reportes_auditoria_y_vistas(operador, evaluador, supervisor):
    from .conftest import aprobar_examenes

    secreto = "Restriccion-Secreta-XYZ"
    t = aprobar_examenes(a_evaluacion(iniciar(operador), operador), evaluador, restricciones=secreto)
    # auditoría
    assert not RegistroAuditoria.objects.filter(cambios__icontains=secreto).exists()
    assert all(secreto not in str(r.cambios) for r in RegistroAuditoria.objects.all())
    # vistas sin permiso: el operador no tiene examen.ver_restricciones
    assert secreto not in cliente(operador).get(f"/tramites/{t.numero}/").content.decode()
    assert secreto in cliente(supervisor).get(f"/tramites/{t.numero}/").content.decode()
    # reportes
    admin = crear_usuario(ADMINISTRADOR)
    c = cliente(admin)
    hoy = timezone.localdate().isoformat()
    for codigo, fmt in [
        ("REP-01", "pdf"),
        ("REP-02", "pdf"),
        ("REP-02", "xlsx"),
        ("REP-03", "xlsx"),
        ("REP-04", "xlsx"),
        ("REP-05", "pdf"),
        ("REP-06", "xlsx"),
        ("REP-07", "xlsx"),
        ("REP-07", "pdf"),
    ]:
        r = c.get(f"/reportes/{codigo}/?formato={fmt}&desde={hoy}&hasta={hoy}")
        assert r.status_code == 200, codigo
        assert secreto.encode() not in r.content
        if fmt == "xlsx":
            wb = load_workbook(io.BytesIO(r.content))
            texto = " ".join(str(v) for ws in wb for fila in ws.iter_rows(values_only=True) for v in fila)
            assert secreto not in texto and "0+" not in texto
    assert RegistroAuditoria.objects.filter(accion="EXPORTAR", entidad="reporte").count() == 9


@pytest.mark.usefixtures("catalogos")
def test_ts06_descarga_de_archivos(operador, supervisor, settings):
    t = iniciar(operador)
    from apps.tramites import services as s

    sensible = t.documentos.get(requisito__codigo="CERT_GRUPO_SANG")
    comun = t.documentos.get(requisito__codigo="DOC_IDENTIDAD")
    s.subir_documento(operador, sensible, archivo_pdf())
    s.subir_documento(operador, comun, archivo_pdf())
    sensible.refresh_from_db()
    comun.refresh_from_db()
    r = cliente(operador).get(f"/archivos/{comun.archivo.uuid}/")
    assert r.status_code == 200 and r["X-Accel-Redirect"].startswith("/protegido/")
    assert r["Content-Disposition"].startswith("attachment") and r["X-Content-Type-Options"] == "nosniff"
    assert cliente(operador).get(f"/archivos/{sensible.archivo.uuid}/").status_code == 403  # sin examen.ver_restricciones
    assert cliente(supervisor).get(f"/archivos/{sensible.archivo.uuid}/").status_code == 200
    assert cliente(operador).get("/protegido/" + comun.archivo.archivo.name).status_code == 404
    assert cliente(operador).get("/data/private/" + comun.archivo.archivo.name).status_code == 404
    assert RegistroAuditoria.objects.filter(accion="DESCARGAR").count() == 2
    ruta = settings.DOCUMENTOS_ROOT / comun.archivo.archivo.name
    assert oct(ruta.stat().st_mode & 0o777) == "0o640"


@pytest.mark.usefixtures("catalogos")
def test_ts07_contenido_que_no_coincide_con_extension(operador):
    from django.core.exceptions import ValidationError

    from apps.tramites import services as s

    t = iniciar(operador)
    d = t.documentos.first()
    falsos = [
        SimpleUploadedFile("a.pdf", b"<html><script>alert(1)</script></html>", content_type="application/pdf"),
        SimpleUploadedFile("a.pdf", b"MZ\x90\x00\x03\x00\x00\x00\x04\x00" + b"\x00" * 200, content_type="application/pdf"),
        SimpleUploadedFile("a.exe", archivo_pdf().read(), content_type="application/pdf"),
    ]
    for f in falsos:
        with pytest.raises(ValidationError):
            s.subir_documento(operador, d, f)
    grande = SimpleUploadedFile("g.pdf", b"%PDF-1.4\n" + b"0" * (10 * 1024 * 1024 + 1), content_type="application/pdf")
    with pytest.raises(ValidationError):
        s.subir_documento(operador, d, grande)
    r = cliente(operador).post(
        f"/tramites/{t.numero}/documentos/{d.pk}/subir/", {"archivo": falsos[0]}, HTTP_REFERER=f"/tramites/{t.numero}/"
    )
    assert r.status_code == 303


def _login(c, usuario, clave, **meta):
    return c.post("/login/", {"username": usuario, "password": clave}, **meta)


def test_ts08_bloqueo_y_mensaje_generico(db):
    crear_usuario(OPERADOR, username="ana")
    c = Client(REMOTE_ADDR="10.0.0.1")
    inexistente = _login(c, "nadie", "x").content.decode()
    for _ in range(5):
        _login(c, "ana", "mala")
    bloqueado = _login(c, "ana", "Clave-Segura-123")  # clave correcta, pero bloqueado
    assert bloqueado.status_code == 200
    assert "Usuario o contraseña incorrectos." in bloqueado.content.decode()
    assert "Usuario o contraseña incorrectos." in inexistente
    assert "_auth_user_id" not in c.session
    assert RegistroAuditoria.objects.filter(accion="LOGIN_FALLIDO").count() >= 6


def test_ts09_x_forwarded_for_falso_no_evita_bloqueo(db):
    crear_usuario(OPERADOR, username="beto")
    c = Client()
    for i in range(5):
        _login(c, "beto", "mala", HTTP_X_REAL_IP="10.0.0.9", HTTP_X_FORWARDED_FOR=f"1.2.3.{i}")
    r = _login(c, "beto", "Clave-Segura-123", HTTP_X_REAL_IP="10.0.0.9", HTTP_X_FORWARDED_FOR="9.9.9.9")
    assert "_auth_user_id" not in c.session and r.status_code == 200


def test_ts10_supervisor_sin_2fa_no_accede(db):
    sup = crear_usuario(SUPERVISOR, con_2fa=False)
    c = cliente(sup, verificado=False)
    for url in ("/", "/tramites/", "/reportes/", "/auditoria/"):
        r = c.get(url)
        assert r.status_code == 302 and r["Location"] == "/cuenta/2fa/configurar/"
    assert c.get("/api/dashboard/resumen/").status_code == 403


def test_ts10_con_dispositivo_exige_codigo(db):
    op = crear_usuario(OPERADOR)
    c = cliente(op, verificado=False)
    r = c.get("/tramites/")
    assert r["Location"] == "/login/2fa/"
    assert c.get("/cuenta/2fa/configurar/")["Location"] == "/login/2fa/"


def test_login_completo_con_totp(db):
    from django_otp.oath import totp
    from django_otp.plugins.otp_totp.models import TOTPDevice

    op = crear_usuario(OPERADOR, username="carla")
    c = Client()
    r = _login(c, "carla", "Clave-Segura-123")
    assert r["Location"] == "/login/2fa/"
    d = TOTPDevice.objects.get(user=op)
    r = c.post("/login/2fa/", {"codigo": f"{totp(d.bin_key):06d}"})
    assert r.status_code == 302 and c.get("/").status_code == 200


def test_sec03_primer_ingreso_cambia_password(db):
    u = crear_usuario(OPERADOR)
    u.debe_cambiar_password = True
    u.save()
    c = cliente(u)
    assert c.get("/tramites/")["Location"] == "/cuenta/password/"


def test_sec07_desactivar_cierra_sesion(db):
    admin = crear_usuario(ADMINISTRADOR)
    op = crear_usuario(OPERADOR)
    c = cliente(op)
    assert c.get("/tramites/").status_code == 200
    cuentas.desactivar(admin, op)
    assert c.get("/tramites/").status_code in (302, 403)


def test_ts11_formulas_escapadas():
    from apps.core.excel import escapar, libro

    assert escapar('=HYPERLINK("x")') == '\'=HYPERLINK("x")'
    assert escapar("+1") == "'+1" and escapar("-1") == "'-1" and escapar("@SUM(A1)") == "'@SUM(A1)"
    assert escapar("Pérez") == "Pérez" and escapar(5) == 5
    wb = load_workbook(io.BytesIO(libro([("Hoja", ["Col"], [["=1+1"]])])))
    assert wb["Hoja"]["A2"].value == "'=1+1" and wb["Hoja"]["A2"].data_type == "s"


def test_ts12_auditoria_sin_update_ni_delete(db):
    r = RegistroAuditoria.objects.create(accion="CONFIG", entidad="x", descripcion="prueba")
    for sql in (
        "UPDATE auditoria_registroauditoria SET descripcion='otra' WHERE id=%s",
        "DELETE FROM auditoria_registroauditoria WHERE id=%s",
    ):
        with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cur:
            cur.execute(sql, [r.pk])
    with pytest.raises(RuntimeError):
        r.save()
    with pytest.raises(RuntimeError):
        r.delete()


def test_ts13_sin_seed_en_produccion(db, settings):
    settings.ENTORNO = "prod"
    with pytest.raises(CommandError):
        call_command("cargar_demo")
    assert not Usuario.objects.exists()


ENV_PROD = {
    "ENTORNO": "prod",
    "SECRET_KEY": "p" * 30 + "R4nd0m-K3y-" + "x" * 30,
    "ALLOWED_HOSTS": "transporte.example.org",
    "DATABASE_URL": "postgres://u:p@localhost:5432/x",
    "DJANGO_SETTINGS_MODULE": "config.settings.prod",
}


def test_ts14_check_deploy_sin_advertencias():
    env = {**os.environ, **ENV_PROD}
    r = subprocess.run(
        [sys.executable, "manage.py", "check", "--deploy", "--fail-level", "WARNING"],
        env=env,
        capture_output=True,
        text=True,
        cwd=os.path.dirname(os.path.dirname(__file__)),
    )
    assert r.returncode == 0, r.stdout + r.stderr


def test_sec18_secret_key_debil_falla():
    env = {**os.environ, **ENV_PROD, "SECRET_KEY": "corta"}
    r = subprocess.run(
        [sys.executable, "manage.py", "check"], env=env, capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(__file__))
    )
    assert r.returncode != 0 and "SECRET_KEY" in r.stderr


def test_sec17_cabeceras(db):
    r = cliente(crear_usuario(OPERADOR)).get("/")
    assert "script-src 'self'" in r["Content-Security-Policy"] and "unsafe-inline" not in r["Content-Security-Policy"]
    assert r["X-Frame-Options"] == "DENY" and r["Referrer-Policy"] == "same-origin" and "Permissions-Policy" in r


def test_api_json_formato_error(db):
    c = cliente(crear_usuario(OPERADOR))
    r = c.get("/api/turnos/disponibilidad/?agenda=999&fecha=2026-01-01")
    assert r.status_code == 404 and r.json()["ok"] is False


def test_permisos_de_roles_coinciden_con_matriz():
    """§5.3: chequeos puntuales de la matriz rol × permiso."""
    assert "examen.registrar" not in ROLES[ADMINISTRADOR] and "tramite.autorizar" not in ROLES[ADMINISTRADOR]
    assert "examen.ver_restricciones" in ROLES[SUPERVISOR] and "examen.ver_restricciones" in ROLES[EVALUADOR]
    assert ROLES[EVALUADOR] == ["examen.registrar", "examen.ver_restricciones"]
    assert "reporte.ver" not in ROLES[OPERADOR] and "auditoria.ver" not in ROLES[OPERADOR]
    assert set(permisos.PERMISOS) >= set().union(*ROLES.values())
