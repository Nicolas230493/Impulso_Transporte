"""Códigos de permiso (§5.2), roles (§5.1) y matriz (§5.3).

Los permisos se guardan como permisos de Django del modelo `cuentas.Permisos`
con codename `<recurso>_<accion>`; en el código se usan con el código del spec (`tramite.ver`).
"""

from functools import wraps

from django.core.exceptions import PermissionDenied

PERMISOS: dict[str, str] = {
    "ciudadano.ver": "Consultar ciudadanos",
    "ciudadano.editar": "Registrar y modificar ciudadanos",
    "tramite.ver": "Consultar trámites",
    "tramite.crear": "Iniciar trámites",
    "tramite.editar": "Modificar datos del trámite",
    "tramite.observar": "Marcar un trámite como observado",
    "tramite.autorizar": "Aprobar o rechazar un trámite",
    "tramite.anular": "Anular un trámite",
    "documento.verificar": "Verificar o rechazar documentación",
    "turno.gestionar": "Crear, reprogramar y cancelar turnos",
    "examen.registrar": "Registrar resultados de exámenes",
    "examen.ver_restricciones": "Ver restricciones médicas (dato sensible)",
    "pago.registrar": "Registrar pagos",
    "pago.anular": "Anular pagos",
    "licencia.registrar": "Registrar licencia emitida",
    "entrega.registrar": "Registrar entrega del carnet",
    "reporte.ver": "Consultar reportes",
    "reporte.exportar": "Exportar reportes",
    "usuario.gestionar": "Administrar usuarios",
    "catalogo.gestionar": "Administrar catálogos y parámetros",
    "auditoria.ver": "Consultar auditoría",
}

ADMINISTRADOR = "Administrador"
OPERADOR = "Operador"
EVALUADOR = "Evaluador"
SUPERVISOR = "Supervisor"

_ATENCION = [
    "ciudadano.ver",
    "ciudadano.editar",
    "tramite.ver",
    "tramite.crear",
    "tramite.editar",
    "tramite.observar",
    "documento.verificar",
    "turno.gestionar",
    "pago.registrar",
    "licencia.registrar",
    "entrega.registrar",
]

ROLES: dict[str, list[str]] = {
    ADMINISTRADOR: _ATENCION
    + [
        "reporte.ver",
        "reporte.exportar",
        "usuario.gestionar",
        "catalogo.gestionar",
        "auditoria.ver",
    ],
    OPERADOR: list(_ATENCION),
    EVALUADOR: ["examen.registrar", "examen.ver_restricciones"],
    SUPERVISOR: _ATENCION
    + [
        "tramite.autorizar",
        "tramite.anular",
        "examen.ver_restricciones",
        "pago.anular",
        "reporte.ver",
        "reporte.exportar",
        "auditoria.ver",
    ],
}

ROLES_CON_2FA_OBLIGATORIO = {ADMINISTRADOR, SUPERVISOR}


def codename(codigo: str) -> str:
    if codigo not in PERMISOS:
        raise KeyError(f"Permiso desconocido: {codigo}")
    return codigo.replace(".", "_")


def tiene(usuario, codigo: str) -> bool:
    if usuario is None or not usuario.is_authenticated or not usuario.is_active:
        return False
    return usuario.has_perm(f"cuentas.{codename(codigo)}")


def exigir(usuario, *codigos: str) -> None:
    """P-01: verificación en servidor. Lanza PermissionDenied si falta alguno."""
    for codigo in codigos:
        if not tiene(usuario, codigo):
            raise PermissionDenied(f"Falta el permiso {codigo}")


def exigir_alguno(usuario, *codigos: str) -> None:
    if not any(tiene(usuario, c) for c in codigos):
        raise PermissionDenied("Permiso insuficiente")


def roles_de(usuario) -> set[str]:
    if not usuario.is_authenticated:
        return set()
    return set(usuario.groups.values_list("name", flat=True))


def permiso_requerido(*codigos: str, alguno: bool = False):
    """Decorador de vistas. Con alguno=True basta uno de los códigos."""

    def decorador(vista):
        @wraps(vista)
        def envoltura(request, *args, **kwargs):
            if not request.user.is_authenticated:
                raise PermissionDenied
            if alguno:
                exigir_alguno(request.user, *codigos)
            else:
                exigir(request.user, *codigos)
            return vista(request, *args, **kwargs)

        envoltura.permisos_requeridos = codigos
        return envoltura

    return decorador
