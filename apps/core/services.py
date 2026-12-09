from django.db import transaction

from .models import Numerador


def siguiente_numero(clave: str, anio: int, ancho: int = 6) -> str:
    """RN-TRA-01: correlativo por año, único y no reutilizable. Debe llamarse dentro de la transacción del alta."""
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("siguiente_numero() debe ejecutarse dentro de una transacción.")
    Numerador.objects.get_or_create(clave=clave, anio=anio)
    numerador = Numerador.objects.select_for_update().get(clave=clave, anio=anio)
    numerador.ultimo += 1
    numerador.save(update_fields=["ultimo"])
    return f"{clave}-{anio}-{numerador.ultimo:0{ancho}d}"
