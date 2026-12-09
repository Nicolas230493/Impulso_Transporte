"""Exportación a Excel con prevención de inyección de fórmulas (TS-11)."""

from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

PREFIJOS_PELIGROSOS = ("=", "+", "-", "@", "\t", "\r")


def escapar(valor):
    if isinstance(valor, str) and valor.startswith(PREFIJOS_PELIGROSOS):
        return "'" + valor
    return valor


def libro(hojas: list[tuple[str, list[str], list[list]]]) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    for titulo, encabezados, filas in hojas:
        ws = wb.create_sheet(title=titulo[:31])
        ws.append([escapar(e) for e in encabezados])
        for celda in ws[1]:
            celda.font = Font(bold=True)
        for fila in filas:
            ws.append([escapar(v) for v in fila])
        for i, encabezado in enumerate(encabezados, start=1):
            ancho = max([len(str(encabezado))] + [len(str(f[i - 1])) for f in filas[:200] if i - 1 < len(f)])
            ws.column_dimensions[get_column_letter(i)].width = min(max(ancho + 2, 10), 50)
        for fila in ws.iter_rows():
            for celda in fila:
                if isinstance(celda.value, str):
                    celda.data_type = "s"
    salida = BytesIO()
    wb.save(salida)
    return salida.getvalue()
