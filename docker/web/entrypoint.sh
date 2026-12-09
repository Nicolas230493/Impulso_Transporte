#!/bin/sh
# Copia los estáticos al volumen compartido con Nginx y lanza el proceso indicado.
set -e
python manage.py collectstatic --noinput --verbosity 0
exec "$@"
