from django.db.models import Q

from .models import Tramite


def listado(filtros: dict):
    qs = Tramite.objects.select_related("ciudadano", "tipo_tramite", "atendido_por")
    if filtros.get("estado"):
        qs = qs.filter(estado=filtros["estado"])
    if filtros.get("tipo"):
        qs = qs.filter(tipo_tramite=filtros["tipo"])
    if filtros.get("desde"):
        qs = qs.filter(fecha_inicio__gte=filtros["desde"])
    if filtros.get("hasta"):
        qs = qs.filter(fecha_inicio__lte=filtros["hasta"])
    if filtros.get("operador"):
        qs = qs.filter(atendido_por_id=filtros["operador"])
    q = (filtros.get("q") or "").strip()
    if q:
        qs = qs.filter(
            Q(numero__icontains=q) | Q(ciudadano__numero_documento__startswith=q.replace(".", "")) | Q(ciudadano__apellido__istartswith=q)
        )
    return qs.order_by("-fecha_inicio", "-id")
