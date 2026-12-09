"""Flujos completos TI-01..TI-07 por HTTP, con cada rol en su papel."""

import datetime as dt

import pytest
from django.utils import timezone

from apps.catalogos.models import Arancel
from apps.ciudadanos.models import Ciudadano
from apps.examenes.models import Examen
from apps.licencias.models import Licencia
from apps.tramites.models import Estado, Tramite

from .conftest import archivo_pdf, categoria, cliente, crear_ciudadano, numero_comprobante, tipo

pytestmark = pytest.mark.usefixtures("catalogos")


def _estado(numero):
    return Tramite.objects.get(numero=numero).estado


def _transicion(c, t, nuevo, comentario=""):
    t.refresh_from_db()
    return c.post(f"/tramites/{t.numero}/estado/", {"nuevo_estado": nuevo, "version": t.version, "comentario": comentario})


def _documentar_y_pagar(c, t):
    for d in t.documentos.all():
        assert c.post(f"/tramites/{t.numero}/documentos/{d.pk}/subir/", {"archivo": archivo_pdf()}).status_code == 302
        assert c.post(f"/tramites/{t.numero}/documentos/{d.pk}/verificar/").status_code == 302
    assert _transicion(c, t, "DOCUMENTACION_COMPLETA").status_code == 302
    for a in Arancel.objects.filter(tipo_tramite=t.tipo_tramite):
        r = c.post(
            f"/tramites/{t.numero}/pagos/nuevo/",
            {
                "arancel": a.pk,
                "fecha_pago": timezone.localdate().isoformat(),
                "medio": "CAJA_MUNICIPAL",
                "numero_comprobante": numero_comprobante(),
            },
        )
        assert r.status_code == 302


def _examen(c, t, tipo_examen, resultado, **extra):
    datos = {"tipo": tipo_examen, "resultado": resultado, **extra}
    return c.post(f"/tramites/{t.numero}/examenes/nuevo/", datos)


def _autorizar_registrar_entregar(sup, op, t):
    t.refresh_from_db()
    assert sup.get(f"/tramites/{t.numero}/autorizar/").status_code == 200
    assert sup.post(f"/tramites/{t.numero}/autorizar/", {"version": t.version, "confirmo": "si"}).status_code == 302
    assert _estado(t.numero) == Estado.APROBADO
    t.refresh_from_db()
    hoy = timezone.localdate()
    r = op.post(
        f"/tramites/{t.numero}/licencia/",
        {
            "version": t.version,
            "numero_oficial": f"LN-{t.pk}",
            "fecha_emision": hoy.isoformat(),
            "fecha_vencimiento": "",
            "comentario_vencimiento": "",
        },
    )
    assert r.status_code == 302, r.content.decode()[:2000]
    assert _estado(t.numero) == Estado.LISTO_PARA_ENTREGA
    lic = Licencia.objects.get(tramite=t)
    assert op.post(f"/licencias/{lic.pk}/entrega/", {"receptor_es_titular": "1"}).status_code == 302
    assert _estado(t.numero) == Estado.ENTREGADO
    return lic


def test_ti01_primera_licencia(operador, evaluador, supervisor):
    op, ev, sup = cliente(operador), cliente(evaluador), cliente(supervisor)
    r = op.post(
        "/ciudadanos/nuevo/?siguiente=tramite",
        {
            "tipo_documento": "DNI",
            "numero_documento": "35111222",
            "sexo": "F",
            "apellido": "Ruiz",
            "nombre": "Carla",
            "fecha_nacimiento": "1995-03-10",
            "nacionalidad": "Argentina",
            "localidad": "La Banda",
            "provincia": "Santiago del Estero",
            "donante_organos": "SI",
            "grupo_sanguineo": "A+",
        },
    )
    c = Ciudadano.objects.get(numero_documento="35111222")
    assert r["Location"] == f"/tramites/nuevo/?ciudadano={c.uuid}"
    r = op.post("/tramites/nuevo/", {"ciudadano": str(c.uuid), "tipo_tramite": tipo("PRIMERA").pk, "categorias": [categoria("B.1").pk]})
    t = Tramite.objects.get(ciudadano=c)
    assert r["Location"] == f"/tramites/{t.numero}/"
    assert op.get(f"/tramites/{t.numero}/comprobante.pdf").content.startswith(b"%PDF")
    _documentar_y_pagar(op, t)
    assert _transicion(op, t, "EN_EVALUACION").status_code == 302
    assert _examen(ev, t, "PSICOFISICO", "APTO_CON_RESTRICCIONES", restricciones="Lentes").status_code == 302
    assert _examen(ev, t, "TEORICO", "APROBADO", puntaje="88").status_code == 302
    assert _examen(ev, t, "PRACTICO", "APROBADO", categoria=categoria("B.1").pk).status_code == 302
    assert _estado(t.numero) == Estado.PENDIENTE_AUTORIZACION
    lic = _autorizar_registrar_entregar(sup, op, t)
    assert lic.restricciones == "Lentes" and lic.codigos_categorias == "B.1"
    assert list(t.historial.values_list("estado_nuevo", flat=True)) == [
        "INICIADO",
        "DOCUMENTACION_COMPLETA",
        "EN_EVALUACION",
        "PENDIENTE_AUTORIZACION",
        "APROBADO",
        "LISTO_PARA_ENTREGA",
        "ENTREGADO",
    ]
    # CA-09: el dashboard refleja los datos
    datos = sup.get("/api/dashboard/resumen/").json()["data"]
    assert datos["entregadas"] == 1 and datos["tramites_periodo"] == 1


def test_ti02_renovacion_solo_psicofisico(operador, evaluador, supervisor):
    from apps.licencias import services as lic

    op, ev, sup = cliente(operador), cliente(evaluador), cliente(supervisor)
    c = crear_ciudadano(edad=50)
    hoy = timezone.localdate()
    previa = lic.registrar_licencia_historica(
        operador,
        c,
        numero_oficial="H-REN",
        fecha_emision=hoy - dt.timedelta(days=1800),
        fecha_vencimiento=hoy - dt.timedelta(days=2),
        categorias=[categoria("B.1")],
    )
    op.post("/tramites/nuevo/", {"ciudadano": str(c.uuid), "tipo_tramite": tipo("RENOVACION").pk, "categorias": [categoria("B.1").pk]})
    t = Tramite.objects.get(ciudadano=c)
    assert t.licencia_previa == previa
    _documentar_y_pagar(op, t)
    _transicion(op, t, "EN_EVALUACION")
    assert _examen(ev, t, "TEORICO", "APROBADO", puntaje="90").status_code == 200  # no requerido
    _examen(ev, t, "PSICOFISICO", "APTO")
    assert _estado(t.numero) == Estado.PENDIENTE_AUTORIZACION
    nueva = _autorizar_registrar_entregar(sup, op, t)
    assert nueva.reemplaza_a == previa


def test_ti03_duplicado_por_robo(operador, supervisor):
    from apps.licencias import services as lic

    op, sup = cliente(operador), cliente(supervisor)
    c = crear_ciudadano()
    hoy = timezone.localdate()
    previa = lic.registrar_licencia_historica(
        operador,
        c,
        numero_oficial="H-DUP",
        fecha_emision=hoy - dt.timedelta(days=300),
        fecha_vencimiento=hoy + dt.timedelta(days=1500),
        categorias=[categoria("B.1")],
    )
    r = op.post("/tramites/nuevo/", {"ciudadano": str(c.uuid), "tipo_tramite": tipo("DUPLICADO").pk, "motivo": "Robo"})
    assert r.status_code == 200 and "denuncia" in r.content.decode()
    op.post(
        "/tramites/nuevo/", {"ciudadano": str(c.uuid), "tipo_tramite": tipo("DUPLICADO").pk, "motivo": "Robo", "denuncia_numero": "DEN-55"}
    )
    t = Tramite.objects.get(ciudadano=c)
    _documentar_y_pagar(op, t)
    assert _transicion(op, t, "PENDIENTE_AUTORIZACION").status_code == 302  # T4b
    t.refresh_from_db()
    sup.post(f"/tramites/{t.numero}/autorizar/", {"version": t.version, "confirmo": "si"})
    t.refresh_from_db()
    r = op.post(
        f"/tramites/{t.numero}/licencia/",
        {
            "version": t.version,
            "numero_oficial": "LN-DUP",
            "fecha_emision": hoy.isoformat(),
            "fecha_vencimiento": previa.fecha_vencimiento.isoformat(),
            "comentario_vencimiento": "Duplicado: conserva el vencimiento",
        },
    )
    assert r.status_code == 302
    nueva = Licencia.objects.get(numero_oficial="LN-DUP")
    previa.refresh_from_db()
    assert previa.estado == "REEMPLAZADA" and nueva.codigos_categorias == "B.1"


def test_ti05_observado_y_retomado(operador):
    op = cliente(operador)
    c = crear_ciudadano()
    op.post("/tramites/nuevo/", {"ciudadano": str(c.uuid), "tipo_tramite": tipo("PRIMERA").pk, "categorias": [categoria("B.1").pk]})
    t = Tramite.objects.get(ciudadano=c)
    assert _transicion(op, t, "OBSERVADO", "Falta constancia de domicilio").status_code == 302
    assert _estado(t.numero) == Estado.OBSERVADO
    assert _transicion(op, t, "INICIADO", "").status_code == 303  # comentario obligatorio
    assert _transicion(op, t, "INICIADO", "Presentó la constancia").status_code == 302
    assert _estado(t.numero) == Estado.INICIADO


def test_ti06_rechazado_por_agotar_intentos(operador, evaluador):
    from apps.examenes import services as e

    from .conftest import a_evaluacion, iniciar

    t = a_evaluacion(iniciar(operador), operador)
    e.registrar_examen(evaluador, t, "PSICOFISICO", "APTO")
    ahora = timezone.now()
    for d in (30, 20, 10):
        e.registrar_examen(evaluador, t, "TEORICO", "DESAPROBADO", puntaje=30, fecha=ahora - dt.timedelta(days=d))
    t.refresh_from_db()
    assert t.estado == Estado.RECHAZADO and Examen.objects.filter(tramite=t).count() == 4


def test_ti07_anulacion_por_supervisor(operador, supervisor):
    op, sup = cliente(operador), cliente(supervisor)
    c = crear_ciudadano()
    op.post("/tramites/nuevo/", {"ciudadano": str(c.uuid), "tipo_tramite": tipo("PRIMERA").pk, "categorias": [categoria("B.1").pk]})
    t = Tramite.objects.get(ciudadano=c)
    assert op.post(f"/tramites/{t.numero}/anular/", {"version": t.version, "comentario": "x"}).status_code == 403
    assert sup.post(f"/tramites/{t.numero}/anular/", {"version": t.version, "comentario": ""}).status_code == 303
    assert sup.post(f"/tramites/{t.numero}/anular/", {"version": t.version, "comentario": "Desistimiento"}).status_code == 302
    t.refresh_from_db()
    assert t.estado == Estado.ANULADO and t.motivo_anulacion == "Desistimiento" and t.fecha_cierre


def test_ca10_sin_opciones_de_borrado():
    """CA-10: no existe en la interfaz ninguna ruta para eliminar trámites, pagos, exámenes ni auditoría."""
    from django.urls import get_resolver

    def recorrer(patrones, prefijo=""):
        for p in patrones:
            if hasattr(p, "url_patterns"):
                yield from recorrer(p.url_patterns, prefijo + str(p.pattern))
            else:
                yield prefijo + str(p.pattern)

    rutas = list(recorrer(get_resolver().url_patterns))
    assert not [r for r in rutas if any(x in r.lower() for x in ("eliminar", "borrar", "delete"))]
    assert not [r for r in rutas if "django-admin" in r or r.startswith("admin/")]


def test_paginas_principales_renderizan(operador, supervisor, evaluador, admin):
    from .conftest import a_pendiente_autorizacion, iniciar

    t = a_pendiente_autorizacion(iniciar(operador), operador, evaluador)
    for usuario, urls in [
        (
            operador,
            [
                "/",
                "/ciudadanos/",
                f"/ciudadanos/{t.ciudadano.uuid}/",
                "/tramites/",
                "/tramites/nuevo/",
                f"/tramites/nuevo/?ciudadano={t.ciudadano.uuid}",
                f"/tramites/{t.numero}/",
                f"/tramites/{t.numero}/historial/",
                "/turnos/",
                "/licencias/",
                "/licencias/historica/nueva/",
            ],
        ),
        (
            supervisor,
            [
                "/",
                f"/tramites/{t.numero}/",
                f"/tramites/{t.numero}/autorizar/",
                "/reportes/",
                "/pagos/",
                "/licencias/proximas-a-vencer/",
                "/auditoria/",
            ],
        ),
        (evaluador, ["/", "/examenes/bandeja/", f"/tramites/{t.numero}/examenes/nuevo/"]),
        (
            admin,
            [
                "/admin-sistema/usuarios/",
                "/admin-sistema/usuarios/nuevo/",
                "/admin-sistema/catalogos/",
                "/admin-sistema/catalogos/agendas/nuevo/",
                "/admin-sistema/catalogos/tipos-tramite/",
                "/cuenta/password/",
            ],
        ),
    ]:
        c = cliente(usuario)
        for url in urls:
            assert c.get(url).status_code == 200, f"{usuario.roles} {url}"
