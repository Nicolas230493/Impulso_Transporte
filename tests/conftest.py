import datetime as dt
import itertools

import pytest
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client
from django.utils import timezone
from django_otp import DEVICE_ID_SESSION_KEY
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.catalogos.models import Arancel, Categoria, TipoTramite
from apps.ciudadanos.models import Ciudadano
from apps.core import pdf
from apps.core.permisos import ADMINISTRADOR, EVALUADOR, OPERADOR, SUPERVISOR
from apps.cuentas.models import Usuario

_dni = itertools.count(30_000_001)
_user = itertools.count(1)
_comp = itertools.count(1)


@pytest.fixture(autouse=True)
def _documentos(settings, tmp_path):
    settings.DOCUMENTOS_ROOT = tmp_path / "privado"


@pytest.fixture
def catalogos(db):
    call_command("loaddata", "catalogos_iniciales", verbosity=0)
    desde = dt.date(2020, 1, 1)
    for tipo in TipoTramite.objects.all():
        Arancel.objects.create(tipo_tramite=tipo, concepto=f"Tasa {tipo.codigo}", monto=10000, vigente_desde=desde)
    return True


def crear_usuario(*roles, con_2fa=True, **extra) -> Usuario:
    n = next(_user)
    u = Usuario.objects.create_user(
        username=extra.pop("username", f"u{n}"),
        password="Clave-Segura-123",
        first_name="Nombre",
        last_name=f"Apellido{n}",
        debe_cambiar_password=False,
        **extra,
    )
    u.groups.set(Group.objects.filter(name__in=roles))
    if con_2fa:
        TOTPDevice.objects.create(user=u, name="test", confirmed=True)
    return u


def cliente(usuario: Usuario, verificado: bool = True, **kwargs) -> Client:
    c = Client(**kwargs)
    c.force_login(usuario)
    if verificado:
        dispositivo = TOTPDevice.objects.filter(user=usuario, confirmed=True).first()
        if dispositivo:
            s = c.session
            s[DEVICE_ID_SESSION_KEY] = dispositivo.persistent_id
            s.save()
    return c


@pytest.fixture
def operador(db):
    return crear_usuario(OPERADOR)


@pytest.fixture
def operador2(db):
    return crear_usuario(OPERADOR)


@pytest.fixture
def supervisor(db):
    return crear_usuario(SUPERVISOR)


@pytest.fixture
def evaluador(db):
    return crear_usuario(EVALUADOR)


@pytest.fixture
def admin(db):
    return crear_usuario(ADMINISTRADOR)


def crear_ciudadano(edad: int = 30, **extra) -> Ciudadano:
    hoy = timezone.localdate()
    return Ciudadano.objects.create(
        tipo_documento="DNI",
        numero_documento=str(next(_dni)),
        sexo="F",
        apellido=extra.pop("apellido", "Pérez"),
        nombre=extra.pop("nombre", "Ana"),
        fecha_nacimiento=hoy.replace(year=hoy.year - edad) - dt.timedelta(days=10),
        grupo_sanguineo="0+",
        telefono="385 4000000",
        **extra,
    )


@pytest.fixture
def ciudadano(db):
    return crear_ciudadano()


def archivo_pdf(nombre: str = "doc.pdf") -> SimpleUploadedFile:
    return SimpleUploadedFile(nombre, pdf.documento("Prueba", [("texto", "contenido")]), content_type="application/pdf")


def categoria(codigo: str) -> Categoria:
    return Categoria.objects.get(codigo=codigo)


def tipo(codigo: str) -> TipoTramite:
    return TipoTramite.objects.get(codigo=codigo)


def numero_comprobante() -> str:
    return f"C-{next(_comp):06d}"


# --- Avance del circuito por servicios -------------------------------------------------------


def documentacion_completa(tramite, operador):
    from apps.tramites import services as s

    for d in tramite.documentos.all():
        s.subir_documento(operador, d, archivo_pdf())
        s.verificar_documento(operador, d)
    return s.cambiar_estado(tramite, "DOCUMENTACION_COMPLETA", operador)


def pagar(tramite, operador):
    from apps.pagos import services as p

    for a in p.conceptos_pendientes(tramite):
        p.registrar_pago(
            operador, tramite, a, fecha_pago=timezone.localdate(), medio="CAJA_MUNICIPAL", numero_comprobante=numero_comprobante()
        )


def a_evaluacion(tramite, operador):
    from apps.tramites import services as s

    tramite = documentacion_completa(tramite, operador)
    pagar(tramite, operador)
    return s.cambiar_estado(tramite, "EN_EVALUACION", operador)


def aprobar_examenes(tramite, evaluador, restricciones: str = ""):
    from apps.examenes import services as e

    e.registrar_examen(
        evaluador, tramite, "PSICOFISICO", "APTO_CON_RESTRICCIONES" if restricciones else "APTO", restricciones=restricciones
    )
    e.registrar_examen(evaluador, tramite, "TEORICO", "APROBADO", puntaje=85)
    for tc in tramite.categorias.all():
        e.registrar_examen(evaluador, tramite, "PRACTICO", "APROBADO", categoria=tc.categoria)
    tramite.refresh_from_db()
    return tramite


def a_pendiente_autorizacion(tramite, operador, evaluador):
    tramite = a_evaluacion(tramite, operador)
    return aprobar_examenes(tramite, evaluador)


def iniciar(operador, ciudadano=None, codigo="PRIMERA", categorias=("B.1",), **kw):
    from apps.tramites import services as s

    ciudadano = ciudadano or crear_ciudadano()
    return s.crear_tramite(operador, ciudadano, tipo(codigo), [categoria(c) for c in categorias], **kw)
