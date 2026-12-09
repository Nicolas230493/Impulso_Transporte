from django.core.management.base import BaseCommand

from apps.licencias.services import vencer_licencias


class Command(BaseCommand):
    help = "RN-LIC-04: marca como VENCIDA las licencias con fecha de vencimiento pasada."

    def handle(self, *args, **opciones):
        self.stdout.write(f"Licencias vencidas: {vencer_licencias()}")
