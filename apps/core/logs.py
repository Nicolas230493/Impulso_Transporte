import json
import logging
from datetime import UTC, datetime

from . import contexto


class FiltroContexto(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        ctx = contexto.actual()
        record.request_id = ctx.request_id
        record.usuario_id = ctx.usuario_id
        return True


class FormateadorJSON(logging.Formatter):
    """RNF-09: logs estructurados, sin datos sensibles (no se registran cuerpos de petición)."""

    def format(self, record: logging.LogRecord) -> str:
        datos = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "nivel": record.levelname,
            "logger": record.name,
            "mensaje": record.getMessage(),
            "request_id": getattr(record, "request_id", None),
            "usuario_id": getattr(record, "usuario_id", None),
        }
        if record.exc_info:
            datos["excepcion"] = self.formatException(record.exc_info)
        return json.dumps(datos, ensure_ascii=False, default=str)
