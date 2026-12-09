from django.core.management.base import BaseCommand

from apps.tramites.services import vencer_tramites


class Command(BaseCommand):
    help = "T13: pasa a VENCIDO los trámites sin movimientos dentro del plazo de su tipo."

    def handle(self, *args, **opciones):
        vencidos = vencer_tramites()
        self.stdout.write(f"Trámites vencidos: {len(vencidos)}")
