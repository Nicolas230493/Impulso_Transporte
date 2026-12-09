"""Tareas programadas (§18.3) sin cron: un proceso de larga duración que ejecuta cada tarea a su hora.

Se usa en el servicio `tareas` de docker-compose.prod.yml. Las copias de seguridad las hace el servicio `backup`.
"""

import datetime as dt
import logging
import time

from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.utils import timezone

log = logging.getLogger("impulso.programador")

# (comando, hora local, día del mes o None = todos los días)
TAREAS = [
    ("vencer_tramites", dt.time(0, 30), None),
    ("vencer_licencias", dt.time(0, 40), None),
    ("clearsessions", dt.time(1, 0), None),
    ("listar_retencion_vencida", dt.time(3, 0), 1),
]


def corresponde(ahora: dt.datetime, hora: dt.time, dia: int | None, ultima: dt.date | None) -> bool:
    if dia is not None and ahora.day != dia:
        return False
    return ahora.time() >= hora and ultima != ahora.date()


class Command(BaseCommand):
    help = "Ejecuta las tareas diarias y mensuales a su hora (proceso permanente)."

    def add_arguments(self, parser):
        parser.add_argument("--una-vez", action="store_true", help="Ejecuta todas las tareas una vez y termina.")

    def handle(self, *args, una_vez=False, **opciones):
        if una_vez:
            for comando, _, _ in TAREAS:
                self._ejecutar(comando)
            return
        ultimas: dict[str, dt.date] = {c: timezone.localdate() for c, h, _ in TAREAS if timezone.localtime().time() >= h}
        log.info("Programador iniciado")
        while True:
            ahora = timezone.localtime()
            for comando, hora, dia in TAREAS:
                if corresponde(ahora, hora, dia, ultimas.get(comando)):
                    self._ejecutar(comando)
                    ultimas[comando] = ahora.date()
            time.sleep(30)

    def _ejecutar(self, comando: str) -> None:
        close_old_connections()
        try:
            call_command(comando)
            log.info("Tarea %s ejecutada", comando)
        except Exception:
            log.exception("Falló la tarea %s", comando)
