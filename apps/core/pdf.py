"""Generación simple de PDF con reportlab (constancias y reportes)."""

from io import BytesIO

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ENCABEZADO = "Municipalidad de La Banda · Dirección de Transporte"
PIE = "Impulso Transporte · Impulso Digital SGO"


def _celda(valor, estilo):
    return Paragraph(str("" if valor is None else valor).replace("&", "&amp;").replace("<", "&lt;"), estilo)


def documento(titulo: str, bloques: list, *, apaisado: bool = False) -> bytes:
    """`bloques` es una lista de: ("texto", str) | ("subtitulo", str) | ("tabla", encabezados, filas)
    | ("pares", [(etiqueta, valor), ...])."""
    salida = BytesIO()
    tam = landscape(A4) if apaisado else A4
    doc = SimpleDocTemplate(
        salida,
        pagesize=tam,
        title=titulo,
        leftMargin=1.5 * cm,
        rightMargin=1.5 * cm,
        topMargin=1.5 * cm,
        bottomMargin=1.5 * cm,
    )
    estilos = getSampleStyleSheet()
    chico = estilos["BodyText"].clone("chico", fontSize=8, leading=10)
    historia = [
        Paragraph(ENCABEZADO, estilos["Normal"]),
        Paragraph(titulo, estilos["Title"]),
        Paragraph(f"Generado: {timezone.localtime():%d/%m/%Y %H:%M}", chico),
        Spacer(1, 0.4 * cm),
    ]
    for bloque in bloques:
        tipo = bloque[0]
        if tipo == "texto":
            historia.append(Paragraph(bloque[1], estilos["BodyText"]))
        elif tipo == "subtitulo":
            historia += [Spacer(1, 0.3 * cm), Paragraph(bloque[1], estilos["Heading3"])]
        elif tipo == "pares":
            tabla = Table([[_celda(k, chico), _celda(v, chico)] for k, v in bloque[1]], colWidths=[5 * cm, None])
            tabla.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.25, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            historia.append(tabla)
        elif tipo == "tabla":
            encabezados, filas = bloque[1], bloque[2]
            datos = [[_celda(e, chico) for e in encabezados]] + [[_celda(v, chico) for v in f] for f in filas]
            if not filas:
                datos.append([_celda("Sin datos", chico)] + [""] * (len(encabezados) - 1))
            tabla = Table(datos, repeatRows=1)
            tabla.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f3b57")),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                        ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ]
                )
            )
            historia.append(tabla)
        historia.append(Spacer(1, 0.2 * cm))
    historia += [Spacer(1, 0.6 * cm), Paragraph(PIE, chico)]
    doc.build(historia)
    return salida.getvalue()
