"""Datos de demostración (§20.3). SOLO con ENTORNO=dev (SEC-24, TS-13).

Crea usuarios de prueba, aranceles, agendas, 200 ciudadanos ficticios y 130 trámites
distribuidos en todos los estados, recorriendo el circuito real a través de los servicios.
"""

import base64
import datetime as dt
import random

from django.conf import settings
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.catalogos.models import Arancel, Categoria, TipoTramite
from apps.ciudadanos.models import Ciudadano
from apps.core import parametros, pdf, permisos
from apps.core.excepciones import ErrorNegocio
from apps.cuentas.models import Usuario
from apps.examenes import services as examenes
from apps.licencias import services as licencias
from apps.pagos import services as pagos
from apps.tramites import services as tramites
from apps.tramites.models import Estado, HistorialEstado, Tramite
from apps.turnos import services as turnos
from apps.turnos.models import Agenda, FeriadoOCierre

APELLIDOS = [
    "Gómez",
    "Rodríguez",
    "Fernández",
    "López",
    "Díaz",
    "Martínez",
    "Pérez",
    "Sánchez",
    "Romero",
    "Suárez",
    "Juárez",
    "Paz",
    "Ledesma",
    "Coronel",
    "Herrera",
    "Medina",
    "Ruiz",
    "Ibáñez",
    "Salvatierra",
    "Carabajal",
    "Santillán",
    "Gerez",
    "Luna",
    "Ávila",
    "Sosa",
    "Villalba",
    "Navarro",
    "Acosta",
    "Correa",
    "Barraza",
]
NOMBRES_F = ["María", "Lucía", "Sofía", "Valentina", "Camila", "Ana", "Florencia", "Julieta", "Rocío", "Agustina", "Carla", "Noelia"]
NOMBRES_M = ["Juan", "José", "Carlos", "Luis", "Martín", "Diego", "Facundo", "Matías", "Pablo", "Ramón", "Gustavo", "Sergio"]
CALLES = ["Av. Besares", "Av. Belgrano", "Mitre", "Sarmiento", "25 de Mayo", "Pellegrini", "Alsina", "Rivadavia", "España", "Salta"]
CLAVE_DEMO = "Demo-Impulso-2026"


class Command(BaseCommand):
    help = "Carga datos de demostración (solo ENTORNO=dev)."

    def add_arguments(self, parser):
        parser.add_argument("--semilla", type=int, default=2026)

    def handle(self, *args, semilla, **opciones):
        if getattr(settings, "ENTORNO", "") != "dev":
            raise CommandError("cargar_demo solo puede ejecutarse con ENTORNO=dev.")
        if Tramite.objects.exists():
            raise CommandError("La base ya tiene trámites. Usá una base vacía para la demostración.")
        self.rnd = random.Random(semilla)
        if not TipoTramite.objects.exists():
            call_command("loaddata", "catalogos_iniciales", verbosity=0)
        parametros.asegurar_defaults()
        self.stdout.write("Generando datos (puede tardar un minuto)…")
        with transaction.atomic():
            self.usuarios = self._usuarios()
            self._aranceles()
            self.agendas = self._agendas()
            ciudadanos = self._ciudadanos(200)
            self._tramites(ciudadanos[:130])
            self._turnos(ciudadanos[130:])
        self.stdout.write(self.style.SUCCESS("Datos de demostración cargados."))
        self.stdout.write(f"Usuarios: admin, operador, operador2, evaluador, supervisor · contraseña: {CLAVE_DEMO}")
        self.stdout.write("2FA de demostración (cargar la clave en una app TOTP):")
        for u in self.usuarios.values():
            d = TOTPDevice.objects.get(user=u)
            self.stdout.write(f"  {u.username}: {base64.b32encode(d.bin_key).decode()}")

    # ---------------------------------------------------------------------------------

    def _usuarios(self):
        datos = {
            "admin": ("Ana", "Administradora", [permisos.ADMINISTRADOR]),
            "operador": ("Oscar", "Operador", [permisos.OPERADOR]),
            "operador2": ("Olga", "Operadora", [permisos.OPERADOR]),
            "evaluador": ("Elena", "Evaluadora", [permisos.EVALUADOR]),
            "supervisor": ("Sergio", "Supervisor", [permisos.SUPERVISOR]),
        }
        usuarios = {}
        for username, (nombre, apellido, roles) in datos.items():
            u, _ = Usuario.objects.get_or_create(username=username, defaults={"first_name": nombre, "last_name": apellido})
            u.set_password(CLAVE_DEMO)
            u.debe_cambiar_password = False
            u.save()
            u.groups.set(Group.objects.filter(name__in=roles))
            TOTPDevice.objects.get_or_create(user=u, defaults={"name": "Demo", "confirmed": True})
            usuarios[username] = u
        return usuarios

    def _aranceles(self):
        desde = dt.date(timezone.localdate().year - 1, 1, 1)
        montos = {
            "PRIMERA": 18000,
            "RENOVACION": 15000,
            "DUPLICADO": 9000,
            "AMPLIACION": 12000,
            "CAMBIO_DOMICILIO": 6000,
            "REEMPLAZO": 6000,
            "OTRO": 3000,
        }
        for tipo in TipoTramite.objects.all():
            Arancel.objects.get_or_create(
                tipo_tramite=tipo,
                categoria=None,
                concepto=f"Tasa {tipo.nombre.lower()}",
                defaults={
                    "monto": montos.get(tipo.codigo, 5000),
                    "vigente_desde": desde,
                    "norma": "Ordenanza tarifaria (ejemplo, a validar)",
                },
            )
            if tipo.requiere_practico:
                Arancel.objects.get_or_create(
                    tipo_tramite=tipo,
                    categoria=None,
                    concepto="Examen práctico",
                    defaults={"monto": 4500, "vigente_desde": desde, "norma": "Ejemplo"},
                )

    def _agendas(self):
        lv = [0, 1, 2, 3, 4]
        especificaciones = [
            ("Atención general", Agenda.Tipo.ATENCION, dt.time(7, 0), dt.time(13, 0), 15, 3),
            ("Examen psicofísico", Agenda.Tipo.PSICOFISICO, dt.time(7, 30), dt.time(12, 0), 20, 2),
            ("Examen teórico", Agenda.Tipo.TEORICO, dt.time(8, 0), dt.time(12, 0), 30, 10),
            ("Examen práctico", Agenda.Tipo.PRACTICO, dt.time(8, 0), dt.time(12, 0), 30, 2),
        ]
        agendas = {}
        for nombre, tipo, desde, hasta, dur, cupo in especificaciones:
            a, _ = Agenda.objects.get_or_create(
                nombre=nombre,
                defaults={
                    "tipo": tipo,
                    "dias_semana": lv,
                    "hora_desde": desde,
                    "hora_hasta": hasta,
                    "duracion_min": dur,
                    "cupo_por_franja": cupo,
                },
            )
            agendas[tipo] = a
        anio = timezone.localdate().year
        for fecha, desc in [
            (dt.date(anio, 12, 25), "Navidad"),
            (dt.date(anio + 1, 1, 1), "Año Nuevo"),
            (dt.date(anio, 7, 9), "Día de la Independencia"),
        ]:
            FeriadoOCierre.objects.get_or_create(fecha=fecha, defaults={"descripcion": desc})
        return agendas

    def _ciudadanos(self, n):
        res = []
        usados = set(Ciudadano.objects.values_list("numero_documento", flat=True))
        operador = self.usuarios["operador"]
        hoy = timezone.localdate()
        while len(res) < n:
            dni = str(self.rnd.randint(20_000_000, 45_000_000))
            if dni in usados:
                continue
            usados.add(dni)
            sexo = self.rnd.choice(["F", "M"])
            edad = self.rnd.randint(18, 78)
            nac = hoy - dt.timedelta(days=edad * 365 + self.rnd.randint(0, 360))
            c = Ciudadano.objects.create(
                tipo_documento="DNI",
                numero_documento=dni,
                sexo=sexo,
                apellido=self.rnd.choice(APELLIDOS),
                nombre=self.rnd.choice(NOMBRES_F if sexo == "F" else NOMBRES_M),
                fecha_nacimiento=nac,
                telefono=f"385 4{self.rnd.randint(100000, 999999)}",
                domicilio_calle=self.rnd.choice(CALLES),
                domicilio_numero=str(self.rnd.randint(10, 2500)),
                grupo_sanguineo=self.rnd.choice(["0+", "A+", "B+", "AB+", "0-"]),
                creado_por=operador,
                modificado_por=operador,
            )
            res.append(c)
        return res

    # ---------------------------------------------------------------------------------

    def _pdf(self, nombre):
        return SimpleUploadedFile(
            nombre, pdf.documento("Documento de ejemplo", [("texto", "Archivo ficticio de demostración.")]), content_type="application/pdf"
        )

    def _tramites(self, ciudadanos):
        u = self.usuarios
        tipos = {t.codigo: t for t in TipoTramite.objects.all()}
        b1 = Categoria.objects.get(codigo="B.1")
        a12 = Categoria.objects.get(codigo="A.1.2")
        objetivos = (
            [Estado.ENTREGADO] * 48
            + [Estado.LISTO_PARA_ENTREGA] * 8
            + [Estado.APROBADO] * 6
            + [Estado.PENDIENTE_AUTORIZACION] * 9
            + [Estado.EN_EVALUACION] * 14
            + [Estado.DOCUMENTACION_COMPLETA] * 8
            + [Estado.INICIADO] * 15
            + [Estado.OBSERVADO] * 8
            + [Estado.RECHAZADO] * 7
            + [Estado.ANULADO] * 4
            + [Estado.VENCIDO] * 3
        )
        self.rnd.shuffle(objetivos)
        hoy = timezone.localdate()
        for i, (c, objetivo) in enumerate(zip(ciudadanos, objetivos, strict=False)):
            operador = u["operador"] if i % 3 else u["operador2"]
            tipo = tipos["PRIMERA"] if i % 4 else tipos["DUPLICADO"]
            if tipo.codigo == "DUPLICADO":
                licencias.registrar_licencia_historica(
                    operador,
                    c,
                    numero_oficial=f"HIS-{c.numero_documento}",
                    fecha_emision=hoy - dt.timedelta(days=900),
                    fecha_vencimiento=hoy + dt.timedelta(days=900),
                    categorias=[b1],
                )
            cats = [] if tipo.codigo == "DUPLICADO" else ([b1, a12] if i % 5 == 0 else [b1])
            t = tramites.crear_tramite(
                operador,
                c,
                tipo,
                cats,
                motivo="Extravío" if tipo.codigo == "DUPLICADO" else "",
                denuncia_numero=f"D-{1000 + i}" if tipo.codigo == "DUPLICADO" else "",
            )
            self._avanzar(t, objetivo, operador, i)
            # Distribuye las fechas en las últimas 8 semanas para el gráfico semanal.
            dias_atras = self.rnd.randint(0, 55) if objetivo != Estado.INICIADO else self.rnd.randint(0, 6)
            fecha = hoy - dt.timedelta(days=dias_atras)
            Tramite.objects.filter(pk=t.pk).update(fecha_inicio=fecha)
            desplazamiento = dt.timedelta(days=dias_atras)
            for h in HistorialEstado.objects.filter(tramite=t):
                HistorialEstado.objects.filter(pk=h.pk).update(
                    fecha=h.fecha - desplazamiento + dt.timedelta(days=min(dias_atras, h.pk % 9))
                )
            from apps.licencias.models import Entrega

            Entrega.objects.filter(licencia__tramite=t).update(fecha=timezone.now() - dt.timedelta(days=max(dias_atras - 7, 0)))

    def _avanzar(self, t, objetivo, operador, i):
        u = self.usuarios
        E = Estado
        if objetivo == E.INICIADO:
            return
        if objetivo == E.ANULADO:
            tramites.anular(u["supervisor"], t, None, "Desistimiento del ciudadano")
            return
        if objetivo == E.VENCIDO:
            tramites.cambiar_estado(t, E.VENCIDO, None, "Sin movimientos dentro del plazo (demo).")
            return
        for d in t.documentos.all():
            tramites.subir_documento(operador, d, self._pdf(f"{d.requisito.codigo.lower()}.pdf"))
            tramites.verificar_documento(operador, d)
        if objetivo == E.OBSERVADO:
            motivo = self.rnd.choice(
                ["Falta constancia de domicilio actualizada", "Comprobante de pago ilegible", "Datos del CENAT no coinciden"]
            )
            tramites.cambiar_estado(t, E.OBSERVADO, operador, motivo)
            return
        t = tramites.cambiar_estado(t, E.DOCUMENTACION_COMPLETA, operador)
        if objetivo == E.DOCUMENTACION_COMPLETA:
            return
        for a in pagos.conceptos_pendientes(t):
            pagos.registrar_pago(
                operador, t, a, fecha_pago=timezone.localdate(), medio="CAJA_MUNICIPAL", numero_comprobante=f"CM-{t.pk:05d}-{a.pk}"
            )
        if t.tipo_tramite.requiere_examenes:
            t = tramites.cambiar_estado(t, E.EN_EVALUACION, operador)
            ev = u["evaluador"]
            if objetivo == E.RECHAZADO:
                examenes.registrar_examen(ev, t, "PSICOFISICO", "NO_APTO", observaciones="No apto (demo)")
                return
            restricciones = "Uso obligatorio de lentes" if i % 6 == 0 else ""
            examenes.registrar_examen(
                ev, t, "PSICOFISICO", "APTO_CON_RESTRICCIONES" if restricciones else "APTO", restricciones=restricciones
            )
            if objetivo == E.EN_EVALUACION:
                return
            examenes.registrar_examen(ev, t, "TEORICO", "APROBADO", puntaje=self.rnd.randint(70, 100))
            for tc in t.categorias.all():
                examenes.registrar_examen(ev, t, "PRACTICO", "APROBADO", categoria=tc.categoria)
            t.refresh_from_db()
        else:
            t = tramites.cambiar_estado(t, E.PENDIENTE_AUTORIZACION, operador)
        if objetivo == E.PENDIENTE_AUTORIZACION:
            return
        t = tramites.autorizar(u["supervisor"], t, None)
        if objetivo == E.APROBADO:
            return
        lic = licencias.registrar_licencia(
            operador,
            t,
            numero_oficial=f"LN-{self.rnd.randint(10**7, 10**8 - 1)}",
            fecha_emision=timezone.localdate(),
            fecha_vencimiento=None,
        )
        if objetivo == E.LISTO_PARA_ENTREGA:
            return
        licencias.registrar_entrega(operador, lic, receptor_es_titular=True)

    def _turnos(self, ciudadanos):
        hoy = timezone.localdate()
        fecha = hoy
        while not turnos.dia_habilitado(self.agendas[Agenda.Tipo.ATENCION], fecha):
            fecha += dt.timedelta(days=1)
        horas = turnos.horas_de(self.agendas[Agenda.Tipo.ATENCION])
        for i, c in enumerate(ciudadanos[:25]):
            try:
                turnos.reservar(self.usuarios["operador"], self.agendas[Agenda.Tipo.ATENCION], fecha, horas[i % len(horas)], c)
            except ErrorNegocio as e:
                self.stderr.write(f"Turno omitido: {e.mensaje}")
        for t in Tramite.objects.filter(estado=Estado.EN_EVALUACION)[:10]:
            for tipo in ("TEORICO", "PRACTICO"):
                agenda = self.agendas[tipo]
                h = turnos.horas_de(agenda)
                try:
                    turnos.reservar(self.usuarios["operador"], agenda, fecha, h[t.pk % len(h)], t.ciudadano, t)
                except ErrorNegocio as e:
                    self.stderr.write(f"Turno omitido: {e.mensaje}")
