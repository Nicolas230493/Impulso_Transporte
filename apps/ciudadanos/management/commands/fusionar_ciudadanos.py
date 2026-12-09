"""RN-CIU-05: fusión de ciudadanos duplicados (solo Administrador, por comando, con auditoría)."""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.auditoria.services import Accion, registrar
from apps.ciudadanos.models import Ciudadano
from apps.core.permisos import ADMINISTRADOR
from apps.cuentas.models import Usuario
from apps.licencias.models import Licencia
from apps.tramites.models import Tramite
from apps.turnos.models import Turno


class Command(BaseCommand):
    help = (
        "Fusiona el ciudadano DUPLICADO en el ciudadano CONSERVAR. "
        "Uso: fusionar_ciudadanos <uuid_conservar> <uuid_duplicado> --admin <usuario>"
    )

    def add_arguments(self, parser):
        parser.add_argument("conservar")
        parser.add_argument("duplicado")
        parser.add_argument("--admin", required=True, help="Usuario Administrador que ejecuta la fusión")

    @transaction.atomic
    def handle(self, conservar, duplicado, admin, **opciones):
        try:
            usuario = Usuario.objects.get(username=admin, is_active=True, groups__name=ADMINISTRADOR)
        except Usuario.DoesNotExist as e:
            raise CommandError("El usuario indicado no es un Administrador activo.") from e
        a = Ciudadano.objects.select_for_update().get(uuid=conservar)
        b = Ciudadano.objects.select_for_update().get(uuid=duplicado)
        if a.pk == b.pk:
            raise CommandError("Los ciudadanos son el mismo.")
        if (
            Licencia.objects.filter(ciudadano=a, estado="VIGENTE").exists()
            and Licencia.objects.filter(ciudadano=b, estado="VIGENTE").exists()
        ):
            raise CommandError("Ambos tienen licencia vigente: resolver manualmente antes de fusionar.")
        movidos = {
            "tramites": Tramite.objects.filter(ciudadano=b).update(ciudadano=a),
            "licencias": Licencia.objects.filter(ciudadano=b).update(ciudadano=a),
            "turnos": Turno.objects.filter(ciudadano=b).update(ciudadano=a),
        }
        documento = f"{b.tipo_documento} {b.numero_documento}"
        b.numero_documento = f"FUS{b.pk}"[:20]
        b.observaciones = (b.observaciones + f"\nFusionado en {a.uuid} (documento original {documento}).").strip()
        b.save()
        registrar(
            Accion.MODIFICAR,
            "ciudadano",
            a.pk,
            f"Fusión: {documento} incorporado a {a}",
            {"fusion": [str(b.uuid), str(a.uuid)], **{k: [0, v] for k, v in movidos.items()}},
            usuario,
        )
        self.stdout.write(self.style.SUCCESS(f"Fusión realizada: {movidos}"))
