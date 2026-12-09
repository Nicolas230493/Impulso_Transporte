import re

from django.contrib.postgres.search import TrigramSimilarity
from django.db.models import Q, Value
from django.db.models.functions import Concat, Upper

from .models import Ciudadano


def buscar(texto: str, limite: int = 50):
    texto = (texto or "").strip()
    if not texto:
        return Ciudadano.objects.none()
    digitos = re.sub(r"[.\s-]", "", texto)
    if digitos.isdigit():
        return Ciudadano.objects.filter(numero_documento__startswith=digitos).order_by("numero_documento")[:limite]
    nombre = Upper(Concat("apellido", Value(" "), "nombre"))
    return (
        Ciudadano.objects.annotate(sim=TrigramSimilarity(nombre, texto.upper()))
        .filter(Q(apellido__istartswith=texto) | Q(sim__gt=0.25))
        .order_by("-sim", "apellido", "nombre")[:limite]
    )
