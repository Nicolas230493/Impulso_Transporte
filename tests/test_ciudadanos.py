import pytest
from django.core.exceptions import ValidationError

from apps.ciudadanos import services
from apps.ciudadanos.models import Ciudadano
from apps.core.excepciones import ErrorNegocio

from .conftest import cliente, crear_ciudadano

DATOS = {
    "tipo_documento": "DNI",
    "numero_documento": "30.123.456",
    "sexo": "M",
    "apellido": "Gómez",
    "nombre": "Juan",
    "fecha_nacimiento": "1990-05-01",
}


def _datos(**k):
    import datetime as dt

    d = dict(DATOS, **k)
    d["fecha_nacimiento"] = dt.date.fromisoformat(d["fecha_nacimiento"])
    return d


def test_tu02_normaliza_dni():
    assert services.normalizar_documento("DNI", "30.123.456") == "30123456"
    assert services.normalizar_documento("DNI", " 7 123 456 ") == "7123456"
    with pytest.raises(ValidationError):
        services.normalizar_documento("DNI", "123")


def test_tu01_dni_duplicado(operador):
    services.crear_ciudadano(operador, _datos())
    with pytest.raises(ErrorNegocio) as e:
        services.crear_ciudadano(operador, _datos(numero_documento="30123456", nombre="Otro"))
    assert e.value.codigo == "CIUDADANO_DUPLICADO"
    assert Ciudadano.objects.count() == 1


def test_fecha_nacimiento_futura(operador):
    with pytest.raises(ValidationError):
        services.crear_ciudadano(operador, _datos(fecha_nacimiento="2999-01-01"))


def test_cambio_domicilio_auditado(operador):
    from apps.auditoria.models import RegistroAuditoria

    c = services.crear_ciudadano(operador, _datos())
    services.actualizar_ciudadano(operador, c, {"domicilio_calle": "Mitre", "grupo_sanguineo": "A+"})
    r = RegistroAuditoria.objects.filter(entidad="ciudadano", accion="MODIFICAR").latest("id")
    assert r.cambios["domicilio_calle"] == ["", "Mitre"]
    assert r.cambios["grupo_sanguineo"] == ["[protegido]", "[protegido]"]


def test_ca01_alta_y_busqueda(operador):
    c = cliente(operador)
    r = c.post(
        "/ciudadanos/nuevo/",
        {
            **DATOS,
            "nacionalidad": "Argentina",
            "localidad": "La Banda",
            "provincia": "Santiago del Estero",
            "donante_organos": "NO_INFORMA",
        },
    )
    assert r.status_code == 302
    ciudadano = Ciudadano.objects.get(numero_documento="30123456")
    assert c.get("/ciudadanos/?q=30123456").content.decode().count("Gómez, Juan") == 1
    api = c.get("/api/ciudadanos/buscar/?documento=30.123.456").json()
    assert api == {
        "ok": True,
        "data": {"existe": True, "uuid": str(ciudadano.uuid), "nombre_completo": "Gómez, Juan", "edad": ciudadano.edad()},
    }
    # CA-01: con un DNI existente muestra el ciudadano y no crea otro.
    r = c.post(
        "/ciudadanos/nuevo/",
        {
            **DATOS,
            "nombre": "Duplicado",
            "nacionalidad": "Argentina",
            "localidad": "La Banda",
            "provincia": "Santiago del Estero",
            "donante_organos": "NO_INFORMA",
        },
    )
    assert r.status_code == 302 and str(ciudadano.uuid) in r["Location"]
    assert Ciudadano.objects.count() == 1


def test_busqueda_por_apellido_trigram(db):
    crear_ciudadano(apellido="Santillán", nombre="Rosa")
    from apps.ciudadanos.selectors import buscar

    assert [c.apellido for c in buscar("Santillan")] == ["Santillán"]
