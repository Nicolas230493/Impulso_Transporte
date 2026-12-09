import datetime as dt

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.core import parametros
from apps.core.models import Archivo


class Command(BaseCommand):
    help = "LEG-06: lista los archivos que superan el plazo de conservación. No borra nada."

    def handle(self, *args, **opciones):
        anios = parametros.entero("RETENCION_DOCUMENTOS_ANIOS")
        if not anios:
            self.stdout.write("RETENCION_DOCUMENTOS_ANIOS no está definido (V-10). No se lista nada.")
            return
        limite = timezone.now() - dt.timedelta(days=365 * anios)
        qs = Archivo.objects.filter(subido_en__lt=limite).order_by("subido_en")
        for a in qs.iterator():
            self.stdout.write(f"{a.uuid}\t{a.propietario_tipo}\t{a.propietario_id}\t{a.subido_en:%Y-%m-%d}\t{a.sha256}")
        self.stdout.write(f"Total: {qs.count()} archivos con más de {anios} años.")
