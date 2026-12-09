"""AUD-01: la tabla de auditoría es append-only.

1. Se revocan UPDATE y DELETE al usuario de la aplicación (current_user).
2. Un trigger rechaza UPDATE/DELETE fila a fila incluso para roles con privilegios elevados.
(TRUNCATE queda reservado al mantenimiento y a la limpieza de bases de prueba.)
"""

from django.db import migrations

SQL = """
CREATE OR REPLACE FUNCTION auditoria_solo_insercion() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'auditoria: la tabla es de solo insercion (%)', TG_OP;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS auditoria_sin_modificaciones ON auditoria_registroauditoria;
CREATE TRIGGER auditoria_sin_modificaciones
    BEFORE UPDATE OR DELETE ON auditoria_registroauditoria
    FOR EACH ROW EXECUTE FUNCTION auditoria_solo_insercion();

REVOKE UPDATE, DELETE ON auditoria_registroauditoria FROM CURRENT_USER;
GRANT SELECT, INSERT ON auditoria_registroauditoria TO CURRENT_USER;
"""

REVERSA = """
DROP TRIGGER IF EXISTS auditoria_sin_modificaciones ON auditoria_registroauditoria;
DROP FUNCTION IF EXISTS auditoria_solo_insercion();
"""


class Migration(migrations.Migration):
    dependencies = [("auditoria", "0002_initial")]
    operations = [migrations.RunSQL(SQL, REVERSA)]
