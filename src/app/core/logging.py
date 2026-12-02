"""Logs JSON de una línea por evento, con el request_id de la petición en curso.

El request_id lo asigna core/middleware.py. Nunca se registra el texto de las preguntas ni de los
documentos: pueden contener información restringida. Sí se registran usuario, grupo, documentos
citados, modo de respuesta y latencia.
"""

import json
import logging
from contextvars import ContextVar
from datetime import UTC, datetime

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

# Atributos que trae todo LogRecord; lo demás son campos añadidos con extra={...}.
_STANDARD_ATTRS = set(vars(logging.makeLogRecord({}))) | {"message", "asctime", "taskName"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if request_id := request_id_var.get():
            entry["request_id"] = request_id
        entry.update({key: value for key, value in vars(record).items() if key not in _STANDARD_ATTRS})
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False, default=str)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    # uvicorn instala sus propios handlers: se quitan para que todo salga en el mismo formato.
    # Su log de accesos se sustituye por el de core/middleware.py.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers = []
        logger.propagate = True
    logging.getLogger("uvicorn.access").disabled = True
    # httpx registra cada llamada al modelo en INFO; la latencia ya está en "Consulta respondida".
    logging.getLogger("httpx").setLevel(logging.WARNING)
