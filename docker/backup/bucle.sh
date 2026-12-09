#!/bin/bash
# Ejecuta backup.sh todos los días a BACKUP_HORA (hora local del contenedor).
set -uo pipefail
HORA="${BACKUP_HORA:-02:00}"
echo "Servicio de copias iniciado; ejecución diaria a las ${HORA}."
while true; do
  ahora=$(date +%s)
  objetivo=$(date -d "today ${HORA}" +%s)
  [ "$objetivo" -le "$ahora" ] && objetivo=$(date -d "tomorrow ${HORA}" +%s)
  sleep $((objetivo - ahora))
  /usr/local/bin/backup.sh || echo "ERROR: la copia de seguridad falló $(date -Is)" >&2
done
