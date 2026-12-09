from decimal import Decimal, InvalidOperation

from django import template
from django.utils.html import format_html

register = template.Library()

COLORES_ESTADO = {
    "INICIADO": ("secondary", ""),
    "DOCUMENTACION_COMPLETA": ("info", ""),
    "EN_EVALUACION": ("primary", ""),
    "OBSERVADO": ("warning", "text-dark"),
    "PENDIENTE_AUTORIZACION": ("violeta", ""),
    "APROBADO": ("verde-claro", "text-dark"),
    "LISTO_PARA_ENTREGA": ("success", ""),
    "ENTREGADO": ("verde-oscuro", ""),
    "RECHAZADO": ("danger", ""),
    "ANULADO": ("dark", ""),
    "VENCIDO": ("dark", ""),
}


@register.filter
def moneda(valor) -> str:
    """RNF-07: $ 1.234,56"""
    try:
        numero = Decimal(valor)
    except (InvalidOperation, TypeError, ValueError):
        return ""
    texto = f"{numero:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"$ {texto}"


@register.simple_tag
def estado_badge(estado: str, etiqueta: str = ""):
    color, extra = COLORES_ESTADO.get(estado, ("secondary", ""))
    return format_html('<span class="badge estado bg-{} {}">{}</span>', color, extra, etiqueta or estado)


@register.filter
def get_item(diccionario, clave):
    return diccionario.get(clave) if hasattr(diccionario, "get") else None


@register.filter
def add_class(campo, clases: str):
    return campo.as_widget(attrs={**campo.field.widget.attrs, "class": clases})
