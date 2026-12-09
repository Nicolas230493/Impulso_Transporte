import datetime as dt

from django.db.models import Q

from .models import Arancel, ReglaVigencia


def aranceles_vigentes(tipo_tramite, categorias_ids: list[int], fecha: dt.date):
    return (
        Arancel.objects.filter(tipo_tramite=tipo_tramite, vigente_desde__lte=fecha)
        .filter(Q(vigente_hasta__isnull=True) | Q(vigente_hasta__gte=fecha))
        .filter(Q(categoria__isnull=True) | Q(categoria_id__in=categorias_ids))
        .select_related("categoria")
        .order_by("concepto")
    )


def regla_vigencia(categoria, edad: int, es_primera: bool, fecha: dt.date) -> ReglaVigencia | None:
    """La regla más específica: con categoría > sin categoría; con primera licencia definida > indistinta."""
    candidatas = (
        ReglaVigencia.objects.filter(edad_desde__lte=edad, edad_hasta__gte=edad, vigente_desde__lte=fecha)
        .filter(Q(vigente_hasta__isnull=True) | Q(vigente_hasta__gte=fecha))
        .filter(Q(categoria=categoria) | Q(categoria__isnull=True))
        .filter(Q(es_primera_licencia=es_primera) | Q(es_primera_licencia__isnull=True))
    )

    def especificidad(r: ReglaVigencia):
        return (r.categoria_id is not None, r.es_primera_licencia is not None, -(r.edad_hasta - r.edad_desde))

    return max(candidatas, key=especificidad, default=None)
