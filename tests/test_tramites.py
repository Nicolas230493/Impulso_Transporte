import re
from pathlib import Path

import pytest
from django.core.exceptions import PermissionDenied

from apps.core.excepciones import ConflictoConcurrencia, ErrorNegocio, EstadoInvalido
from apps.tramites import services as s
from apps.tramites.models import ESTADOS_FINALES, Estado, HistorialEstado, Tramite

from .conftest import (
    a_pendiente_autorizacion,
    categoria,
    cliente,
    crear_ciudadano,
    documentacion_completa,
    iniciar,
    tipo,
)

pytestmark = pytest.mark.usefixtures("catalogos")


def test_numero_y_estado_inicial(operador):
    t = iniciar(operador)
    assert re.fullmatch(r"TR-\d{4}-\d{6}", t.numero)
    assert t.estado == Estado.INICIADO
    assert HistorialEstado.objects.filter(tramite=t, estado_nuevo=Estado.INICIADO).exists()


def test_tu04_tramite_abierto_mismo_tipo(operador):
    c = crear_ciudadano()
    t = iniciar(operador, c)
    with pytest.raises(ErrorNegocio) as e:
        iniciar(operador, c)
    assert t.numero in e.value.mensaje  # CA-02
    s.anular(crear_supervisor(), t, t.version, "error de carga")
    iniciar(operador, c)  # anulado: ya no cuenta como abierto


def crear_supervisor():
    from apps.core.permisos import SUPERVISOR

    from .conftest import crear_usuario

    return crear_usuario(SUPERVISOR)


def test_tu05_edad_insuficiente(operador):
    c = crear_ciudadano(edad=17)
    with pytest.raises(ErrorNegocio) as e:
        iniciar(operador, c, categorias=("C.1",))
    assert e.value.codigo == "EDAD_INSUFICIENTE"


def test_tu06_requisitos_por_tipo_y_edad(operador):
    menor = iniciar(operador, crear_ciudadano(edad=17))
    mayor = iniciar(operador, crear_ciudadano(edad=40))
    cod_menor = set(menor.documentos.values_list("requisito__codigo", flat=True))
    cod_mayor = set(mayor.documentos.values_list("requisito__codigo", flat=True))
    assert "AUT_PADRES" in cod_menor and "AUT_PADRES" not in cod_mayor
    assert {"DOC_IDENTIDAD", "CONST_DOMICILIO", "COMP_PAGO", "CENAT", "CERT_GRUPO_SANG"} <= cod_mayor
    assert mayor.documentos.get(requisito__codigo="CERT_GRUPO_SANG").es_sensible


def test_tu08_guarda_documentacion(operador):
    t = iniciar(operador)
    with pytest.raises(ErrorNegocio) as e:
        s.cambiar_estado(t, Estado.DOCUMENTACION_COMPLETA, operador)
    assert e.value.codigo == "DOCUMENTACION_INCOMPLETA"
    assert s.contador_documentacion(t) == (0, t.documentos.filter(obligatorio=True).count())


def test_tu09_conflicto_de_version(operador):
    t = iniciar(operador)
    with pytest.raises(ConflictoConcurrencia):
        s.cambiar_estado(t, Estado.OBSERVADO, operador, "falta algo", version_esperada=t.version + 5)


def test_tu07_transiciones_no_listadas_fallan(operador, supervisor):
    t = iniciar(operador)
    for destino in [
        Estado.EN_EVALUACION,
        Estado.PENDIENTE_AUTORIZACION,
        Estado.APROBADO,
        Estado.LISTO_PARA_ENTREGA,
        Estado.ENTREGADO,
        Estado.RECHAZADO,
    ]:
        with pytest.raises(EstadoInvalido):
            s.cambiar_estado(t, destino, supervisor, "x")
    # El sistema no puede hacer transiciones manuales y los usuarios no pueden hacer las del sistema.
    with pytest.raises(EstadoInvalido):
        s.cambiar_estado(t, Estado.OBSERVADO, None, "x")
    with pytest.raises(EstadoInvalido):
        s.cambiar_estado(t, Estado.VENCIDO, supervisor)


def test_tu07_tabla_completa():
    """Cada transición de §7.2 está en la tabla con su permiso; ningún estado final tiene salidas."""
    codigos = {t.codigo for t in s.TRANSICIONES.values()}
    assert codigos == {"T2", "T3", "T4", "T4b", "T5", "T6", "T7", "T8", "T9", "T10", "T11", "T12", "T13"}
    assert not [k for k in s.TRANSICIONES if k[0] in ESTADOS_FINALES]
    assert (Estado.APROBADO, Estado.OBSERVADO) not in s.TRANSICIONES
    assert (Estado.LISTO_PARA_ENTREGA, Estado.VENCIDO) not in s.TRANSICIONES
    assert s.TRANSICIONES[(Estado.PENDIENTE_AUTORIZACION, Estado.APROBADO)].permiso == "tramite.autorizar"


def test_t10_t11_observado_vuelve_al_estado_previo(operador):
    t = documentacion_completa(iniciar(operador), operador)
    t = s.cambiar_estado(t, Estado.OBSERVADO, operador, "Comprobante ilegible")
    assert t.estado_previo_observacion == Estado.DOCUMENTACION_COMPLETA
    with pytest.raises(EstadoInvalido):
        s.cambiar_estado(t, Estado.INICIADO, operador, "x")
    with pytest.raises(ErrorNegocio):
        s.cambiar_estado(t, Estado.DOCUMENTACION_COMPLETA, operador, "")
    t = s.cambiar_estado(t, Estado.DOCUMENTACION_COMPLETA, operador, "Presentó comprobante nuevo")
    assert t.estado == Estado.DOCUMENTACION_COMPLETA and t.observacion_actual == ""


def test_tu14_autorizante_no_puede_ser_quien_inicio(supervisor, operador, evaluador):
    t = a_pendiente_autorizacion(iniciar(supervisor), operador, evaluador)
    assert t.estado == Estado.PENDIENTE_AUTORIZACION
    with pytest.raises(PermissionDenied):
        s.autorizar(supervisor, t, t.version)


def test_rn_aut_02_quien_verifico_no_autoriza(operador, evaluador):
    sup = crear_supervisor()
    t = iniciar(operador)
    t = a_pendiente_autorizacion(t, sup, evaluador)  # el supervisor verificó la documentación
    with pytest.raises(PermissionDenied):
        s.autorizar(sup, t, t.version)


def test_p03_tramite_propio(operador, evaluador):
    sup = crear_supervisor()
    c = crear_ciudadano()
    sup.tipo_documento, sup.numero_documento = "DNI", c.numero_documento
    sup.save()
    t = a_pendiente_autorizacion(iniciar(operador, c), operador, evaluador)
    assert any("propio" in m for m in s.impedimentos_autorizacion(t, sup))
    with pytest.raises(PermissionDenied):
        s.autorizar(sup, t, t.version)


def test_ca06_autoriza_supervisor_ajeno(operador, evaluador, supervisor):
    t = a_pendiente_autorizacion(iniciar(operador), operador, evaluador)
    t = s.autorizar(supervisor, t, t.version)
    assert t.estado == Estado.APROBADO and t.autorizado_por == supervisor and t.autorizado_en
    assert set(t.categorias.values_list("resultado", flat=True)) == {"OTORGADA"}


def test_ca06_http_boton_y_403(operador, evaluador):
    sup = crear_supervisor()
    t = a_pendiente_autorizacion(iniciar(sup), operador, evaluador)
    c = cliente(sup)
    html = c.get(f"/tramites/{t.numero}/").content.decode()
    assert "Revisar y autorizar" not in html
    assert c.post(f"/tramites/{t.numero}/autorizar/", {"version": t.version, "confirmo": "si"}).status_code == 403


def test_rn_tra_09_edicion_solo_en_iniciado_u_observado(operador):
    t = documentacion_completa(iniciar(operador), operador)
    with pytest.raises(EstadoInvalido):
        s.editar_tramite(operador, t, t.version, motivo="cambio")


def test_rn_tra_06_ampliacion_categoria_ya_otorgada(operador):
    import datetime as dt

    from django.utils import timezone

    from apps.licencias import services as lic

    c = crear_ciudadano(edad=40)
    hoy = timezone.localdate()
    lic.registrar_licencia_historica(
        operador,
        c,
        numero_oficial="H-1",
        fecha_emision=hoy - dt.timedelta(days=800),
        fecha_vencimiento=hoy + dt.timedelta(days=800),
        categorias=[categoria("B.1")],
    )
    with pytest.raises(ErrorNegocio) as e:
        s.crear_tramite(operador, c, tipo("AMPLIACION"), [categoria("B.1")])
    assert e.value.codigo == "CATEGORIA_YA_OTORGADA"


def test_rn_tra_05_categoria_previa_con_antiguedad(operador):
    import datetime as dt

    from django.utils import timezone

    from apps.licencias import services as lic

    c = crear_ciudadano(edad=40)
    hoy = timezone.localdate()
    with pytest.raises(ErrorNegocio) as e:
        s.crear_tramite(operador, c, tipo("PRIMERA"), [categoria("C.1")])
    assert e.value.codigo == "CATEGORIA_PREVIA"
    lic.registrar_licencia_historica(
        operador,
        c,
        numero_oficial="H-2",
        fecha_emision=hoy - dt.timedelta(days=100),
        fecha_vencimiento=hoy + dt.timedelta(days=800),
        categorias=[categoria("B.1")],
    )
    with pytest.raises(ErrorNegocio) as e:
        s.crear_tramite(operador, c, tipo("AMPLIACION"), [categoria("C.1")])
    assert e.value.codigo == "ANTIGUEDAD_INSUFICIENTE"


def test_rn_tra_07_duplicado_exige_denuncia(operador):
    import datetime as dt

    from django.utils import timezone

    from apps.licencias import services as lic

    c = crear_ciudadano()
    hoy = timezone.localdate()
    lic.registrar_licencia_historica(
        operador,
        c,
        numero_oficial="H-3",
        fecha_emision=hoy - dt.timedelta(days=100),
        fecha_vencimiento=hoy + dt.timedelta(days=800),
        categorias=[categoria("B.1")],
    )
    with pytest.raises(ErrorNegocio) as e:
        s.crear_tramite(operador, c, tipo("DUPLICADO"), [], motivo="Robo")
    assert e.value.codigo == "DENUNCIA_OBLIGATORIA"


def test_rn_doc_02_rechazo_exige_motivo(operador):
    t = iniciar(operador)
    d = t.documentos.first()
    with pytest.raises(ErrorNegocio):
        s.rechazar_documento(operador, d, "  ")


def test_rechazo_y_reemplazo_conserva_version_anterior(operador):
    from apps.core.models import Archivo

    from .conftest import archivo_pdf

    t = iniciar(operador)
    d = t.documentos.first()
    s.subir_documento(operador, d, archivo_pdf("a.pdf"))
    s.rechazar_documento(operador, d, "Ilegible")
    s.subir_documento(operador, d, archivo_pdf("b.pdf"))
    assert Archivo.objects.filter(propietario_tipo="documento", propietario_id=d.pk).count() == 2


def test_tu19_vencer_tramites(operador):
    import datetime as dt

    from django.utils import timezone

    t = iniciar(operador)
    Tramite.objects.filter(pk=t.pk).update(ultima_actividad=timezone.now() - dt.timedelta(days=400))
    assert s.vencer_tramites() == [t.numero]
    t.refresh_from_db()
    assert t.estado == Estado.VENCIDO and t.fecha_cierre
    assert t.historial.last().usuario is None


def test_estado_solo_se_asigna_en_cambiar_estado():
    """§7.3: ninguna otra parte del código asigna tramite.estado."""
    raiz = Path(__file__).resolve().parent.parent / "apps"
    patron = re.compile(r"\btramite\.estado\s*=(?!=)|Tramite\.objects[^\n]*\.update\([^)]*\bestado\s*=")
    infractores = []
    for archivo in raiz.rglob("*.py"):
        if "migrations" in archivo.parts or "management" in archivo.parts:
            continue
        for n, linea in enumerate(archivo.read_text(encoding="utf-8").splitlines(), 1):
            if patron.search(linea) and not (archivo.name == "services.py" and archivo.parent.name == "tramites"):
                infractores.append(f"{archivo}:{n}")
    assert infractores == []
    texto = (raiz / "tramites" / "services.py").read_text(encoding="utf-8")
    assert len(re.findall(r"\btramite\.estado\s*=(?!=)", texto)) == 1


def test_ca03_documentacion_completa_y_contador(operador):
    t = iniciar(operador)
    c = cliente(operador)
    from .conftest import archivo_pdf

    for d in t.documentos.all():
        c.post(f"/tramites/{t.numero}/documentos/{d.pk}/subir/", {"archivo": archivo_pdf()})
        c.post(f"/tramites/{t.numero}/documentos/{d.pk}/verificar/")
    total = t.documentos.filter(obligatorio=True).count()
    html = c.get(f"/tramites/{t.numero}/").content.decode()
    assert f"{total}/{total}" in html and "Documentación completa" in html
    r = c.post(f"/tramites/{t.numero}/documentos/{t.documentos.first().pk}/rechazar/", {"motivo": ""})
    assert r.status_code == 303  # sin motivo: rechazado con mensaje, sin cambios
    assert t.documentos.first().estado == "VERIFICADO"
