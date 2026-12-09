#!/bin/bash
# Restauración (RNF-05). Uso: restaurar.sh AAAA-MM-DD [diarias|mensuales]
# Restaura sobre la base indicada en PGDATABASE. Probar SIEMPRE primero en un entorno de prueba.
set -euo pipefail
FECHA="$1"; ORIGEN="/backups/${2:-diarias}"
( cd "$ORIGEN" && sha256sum -c "sha256-$FECHA.txt" )
pg_restore --clean --if-exists --no-owner --dbname="$PGDATABASE" "$ORIGEN/bd-$FECHA.dump"
echo "Base restaurada. Para los documentos: tar -C /data -xzf $ORIGEN/documentos-$FECHA.tar.gz (con el volumen montado en escritura)."
