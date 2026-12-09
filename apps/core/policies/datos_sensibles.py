"""Política ÚNICA de datos sensibles (§13.3).

Vistas, reportes, exportaciones y auditoría consultan este módulo. Ninguna otra parte
del sistema decide por su cuenta qué ocultar.
"""

from apps.core import permisos

PROTEGIDO = "[protegido]"

# Campos cuyo valor nunca sale en reportes ni en auditoría.
CAMPOS_SENSIBLES: dict[str, set[str]] = {
    "examen": {"restricciones", "observaciones"},
    "licencia": {"restricciones"},
    "ciudadano": {"grupo_sanguineo", "donante_organos"},
}

# Campos que no se registran nunca, ni siquiera como "modificado".
CAMPOS_SECRETOS: dict[str, set[str]] = {
    "usuario": {"password", "last_login"},
    "totp": {"key"},
    "*": {"password", "key", "token", "secret"},
}


def es_sensible(entidad: str, campo: str) -> bool:
    return campo in CAMPOS_SENSIBLES.get(entidad, set())


def es_secreto(entidad: str, campo: str) -> bool:
    return campo in CAMPOS_SECRETOS.get(entidad, set()) or campo in CAMPOS_SECRETOS["*"]


def filtrar_cambios(entidad: str, cambios: dict | None) -> dict:
    """AUD-03: los sensibles figuran como "[protegido]" y los secretos se omiten."""
    resultado: dict = {}
    for campo, valores in (cambios or {}).items():
        if es_secreto(entidad, campo):
            continue
        if es_sensible(entidad, campo):
            resultado[campo] = [PROTEGIDO, PROTEGIDO]
        else:
            resultado[campo] = valores
    return resultado


def campos_para_reporte(entidad: str, campos: list[str]) -> list[str]:
    """Los reportes nunca incluyen campos sensibles ni secretos."""
    return [c for c in campos if not es_sensible(entidad, c) and not es_secreto(entidad, c)]


# --- Quién puede ver qué -------------------------------------------------------------


def puede_ver_restricciones_examen(usuario) -> bool:
    return permisos.tiene(usuario, "examen.ver_restricciones")


def puede_ver_restricciones_licencia(usuario) -> bool:
    return any(permisos.tiene(usuario, c) for c in ("examen.ver_restricciones", "licencia.registrar", "entrega.registrar"))


def puede_ver_salud_ciudadano(usuario) -> bool:
    """Grupo sanguíneo y donación: solo quien edita al ciudadano."""
    return permisos.tiene(usuario, "ciudadano.editar")


def puede_ver_contacto_ciudadano(usuario) -> bool:
    """P-06: el Evaluador no ve contacto ni domicilio."""
    return permisos.tiene(usuario, "ciudadano.ver")


def puede_ver_documento(usuario, documento) -> bool:
    if documento.es_sensible:
        return permisos.tiene(usuario, "documento.verificar") and permisos.tiene(usuario, "examen.ver_restricciones")
    return permisos.tiene(usuario, "tramite.ver") or permisos.tiene(usuario, "documento.verificar")


def ocultar(valor, visible: bool):
    return valor if visible else PROTEGIDO
