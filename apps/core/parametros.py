"""Parámetros configurables (§6.3 core.Parametro). El valor en BD prevalece sobre el default."""

from .models import Parametro

DEFAULTS: dict[str, tuple[str, str]] = {
    "EXAMEN_MAX_INTENTOS": ("3", "Intentos por tipo de examen y trámite"),
    "EXAMEN_DIAS_ENTRE_INTENTOS": ("7", "Días mínimos entre intentos"),
    "EXAMEN_AUSENTE_CUENTA_INTENTO": ("true", "AUSENTE cuenta como intento (a validar)"),
    "EXAMEN_PSICOFISICO_PRIMERO": ("true", "El psicofísico debe estar aprobado antes del teórico/práctico"),
    "DIAS_AVISO_VENCIMIENTO": ("30", "Días para el listado de licencias próximas a vencer"),
    "ENTREGA_TERCEROS_PERMITIDA": ("true", "Permite entregar el carnet a terceros autorizados"),
    "TURNO_DURACION_MIN": ("15", "Duración por defecto de un turno"),
    "REPORTE_MAX_DIAS": ("366", "Rango máximo de días por exportación"),
    "RETENCION_DOCUMENTOS_ANIOS": ("", "Plazo de conservación de documentos (a definir, V-10)"),
    "SESION_INACTIVIDAD_MIN": ("30", "Minutos de inactividad hasta cerrar la sesión"),
}


def obtener(clave: str) -> str:
    fila = Parametro.objects.filter(clave=clave).values_list("valor", flat=True).first()
    if fila is not None:
        return fila
    return DEFAULTS.get(clave, ("", ""))[0]


def entero(clave: str, default: int | None = None) -> int | None:
    valor = obtener(clave)
    try:
        return int(valor)
    except (TypeError, ValueError):
        return default


def booleano(clave: str) -> bool:
    return obtener(clave).strip().lower() in {"1", "true", "si", "sí", "yes"}


def asegurar_defaults() -> None:
    for clave, (valor, descripcion) in DEFAULTS.items():
        Parametro.objects.get_or_create(clave=clave, defaults={"valor": valor, "descripcion": descripcion})
