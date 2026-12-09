#!/bin/bash
# RNF-04: copia diaria de BD + documentos; retención 30 diarias y 12 mensuales; copia fuera del servidor.
set -euo pipefail
FECHA=$(date +%Y-%m-%d)
DIARIAS=/backups/diarias
MENSUALES=/backups/mensuales
mkdir -p "$DIARIAS" "$MENSUALES"

pg_dump --format=custom --no-owner --file="$DIARIAS/bd-$FECHA.dump"
tar -C /data -czf "$DIARIAS/documentos-$FECHA.tar.gz" private
( cd "$DIARIAS" && sha256sum "bd-$FECHA.dump" "documentos-$FECHA.tar.gz" > "sha256-$FECHA.txt" )

if [ "$(date +%d)" = "01" ]; then
  cp "$DIARIAS/bd-$FECHA.dump" "$DIARIAS/documentos-$FECHA.tar.gz" "$DIARIAS/sha256-$FECHA.txt" "$MENSUALES/"
fi

# Rotación
ls -1t "$DIARIAS"/bd-*.dump 2>/dev/null | tail -n +31 | while read -r f; do d=$(basename "$f" .dump | cut -d- -f2-); rm -f "$DIARIAS"/*-"$d".*; done
ls -1t "$MENSUALES"/bd-*.dump 2>/dev/null | tail -n +13 | while read -r f; do d=$(basename "$f" .dump | cut -d- -f2-); rm -f "$MENSUALES"/*-"$d".*; done

# Copia fuera del servidor (rsync local o remoto vía SSH).
if [ -n "${BACKUP_DESTINO:-}" ]; then
  rsync -a --delete /backups/ "$BACKUP_DESTINO"/
fi
echo "Copia $FECHA completa."
