"""§16.1: cobertura mínima de 90 % en services.py y policies/. Uso: coverage json && python scripts/verificar_cobertura.py"""

import json
import sys
from pathlib import Path

MINIMO = 90.0
datos = json.loads(Path("coverage.json").read_text())
faltan = []
for archivo, info in datos["files"].items():
    if archivo.endswith("services.py") or "/policies/" in archivo:
        pct = info["summary"]["percent_covered"]
        print(f"{pct:6.1f} %  {archivo}")
        if pct < MINIMO and info["summary"]["num_statements"]:
            faltan.append(archivo)
if faltan:
    sys.exit(f"Cobertura menor a {MINIMO} % en: {', '.join(faltan)}")
