# Impulso Transporte V1.0

Sistema interno de la Municipalidad de La Banda para gestionar trámites de licencias de conducir: ciudadanos,
trámites, documentación, turnos, exámenes, pagos, emisión y entrega de licencias, tablero, reportes y auditoría.

Stack: Python 3.12 · Django 5.2 · PostgreSQL 16 · Bootstrap 5 · Nginx · Docker Compose.

## Desarrollo

```bash
docker compose up -d --build              # db + web en http://127.0.0.1:8000 (la BD no publica puertos)
docker compose exec web python manage.py migrate
docker compose exec web python manage.py loaddata catalogos_iniciales
docker compose exec web python manage.py cargar_demo      # solo ENTORNO=dev: 200 ciudadanos, 130 trámites
```

`cargar_demo` crea los usuarios `admin`, `supervisor`, `operador`, `operador2` y `evaluador` con la contraseña
`Demo-Impulso-2026` e imprime la clave TOTP de cada uno para cargarla en una app autenticadora.

### Calidad

```bash
docker compose run --rm --no-deps -e DJANGO_SETTINGS_MODULE=config.settings.test web sh -c '
  ruff check . && ruff format --check . &&
  python manage.py makemigrations --check --dry-run &&
  coverage run -m pytest && coverage report && coverage json && python scripts/verificar_cobertura.py'
docker compose run --rm --no-deps web pip-audit -r requirements/base.txt
```

La CI (`.github/workflows/ci.yml`) ejecuta lo mismo más `check --deploy --fail-level WARNING`.

## Producción (§18)

1. `cp .env.example .env` y completar (`SECRET_KEY` de ≥ 50 caracteres, contraseñas, dominio).
2. Copiar `fullchain.pem` y `privkey.pem` a `docker/nginx/certs/`.
3. Levantar y preparar:

```bash
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml exec web python manage.py migrate
docker compose -f docker-compose.prod.yml exec web python manage.py loaddata catalogos_iniciales
docker compose -f docker-compose.prod.yml exec -it web python manage.py crear_admin_inicial
```

El administrador inicial configura su 2FA en el primer ingreso y, desde la interfaz, crea los demás usuarios,
aranceles, agendas y parámetros.

Servicios:

| Servicio | Función |
|---|---|
| `nginx` | TLS, cabeceras de seguridad, estáticos, límite de peticiones en login y API, entrega de documentos vía `X-Accel-Redirect` (`/protegido/` es `internal`). Único servicio con puertos publicados. |
| `web` | Gunicorn + Django (usuario sin privilegios, UID/GID 10001). |
| `tareas` | `manage.py programador`: `vencer_tramites` 00:30, `vencer_licencias` 00:40, `clearsessions` 01:00, `listar_retencion_vencida` el día 1 a las 03:00. |
| `db` | PostgreSQL 16. La aplicación usa el rol `impulso_app` (NOSUPERUSER, sin CREATEDB en producción). La auditoría es solo inserción (REVOKE + trigger). |
| `backup` | Copia diaria (`BACKUP_HORA`) de BD (`pg_dump -Fc`) y documentos, con sumas SHA-256. Retiene 30 diarias y 12 mensuales y replica a `BACKUP_DESTINO` con rsync. |

### Restauración

`restaurar.sh` verifica los SHA-256 y hace `pg_restore --clean` sobre `PGDATABASE`. Como el rol de la aplicación no
puede crear bases, se ejecuta con el usuario administrador de PostgreSQL:

```bash
docker compose -f docker-compose.prod.yml exec -e PGUSER=postgres -e PGPASSWORD=<POSTGRES_ADMIN_PASSWORD> backup \
  sh -c 'createdb restaurada && PGDATABASE=restaurada restaurar.sh AAAA-MM-DD'
```

Probar la restauración periódicamente en un entorno separado antes de usarla sobre la base real.

## Arquitectura

- `apps/<módulo>/services.py`: toda escritura con reglas de negocio, transacciones y auditoría.
  `tramites.services.cambiar_estado()` es el único punto que modifica `Tramite.estado` (transiciones T2–T13,
  permisos, guardas, bloqueo de fila y control de versión optimista).
- `selectors.py`: consultas. `views.py`: solo HTTP.
- `apps/core/permisos.py`: matriz de permisos por rol (los roles se sincronizan como grupos en cada `migrate`).
- `apps/core/policies/datos_sensibles.py`: única política de datos sensibles (Ley 25.326) para vistas, auditoría y reportes.
- El admin de Django no se publica; toda la administración se hace desde la interfaz propia y queda auditada.

## Desvíos respecto del SPEC

- Los metadatos de los archivos (tipo MIME, tamaño, SHA-256, propietario, sensibilidad) viven en un modelo común
  `core.Archivo`, que referencian documentos, comprobantes, autorizaciones de entrega, respaldos y fotos, en lugar de
  repetirlos en cada modelo.
- Las tareas programadas se ejecutan con el servicio `tareas` (`manage.py programador`) en lugar de cron del host,
  para que el despliegue sea autocontenido.
# Impulso_Transporte
