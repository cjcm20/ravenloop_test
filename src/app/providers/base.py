from abc import ABC, abstractmethod


class ModelUnavailable(Exception):
    """El modelo no responde, tarda demasiado o devuelve algo inutilizable.

    retryable=False indica un rechazo definitivo (petición inválida, clave incorrecta, modelo
    inexistente): repetir la misma petición daría el mismo error, así que no se reintenta.
    """

    def __init__(self, message: str, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable


def http_error(path: str, exc: Exception) -> ModelUnavailable:
    """Traduce un error HTTP a ModelUnavailable, con el motivo que da el proveedor.

    4xx (salvo 408 y 429) es un rechazo definitivo; 5xx, 408, 429 y los fallos de red son transitorios.
    El cuerpo de la respuesta se incluye recortado: es donde el proveedor explica el rechazo.
    """
    import httpx

    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        retryable = status >= 500 or status in (408, 429)
        return ModelUnavailable(f"{path}: HTTP {status}: {exc.response.text[:500]}", retryable=retryable)
    return ModelUnavailable(f"{path}: {exc!r}")


class ModelProvider(ABC):
    """Versión asíncrona de mock-model/model_interface.py. El resto del código solo conoce esta interfaz.

    Los servicios solo capturan ModelUnavailable: la fábrica envuelve cada adaptador en
    ResilientProvider, que añade timeout y reintentos y convierte cualquier otro fallo en ModelUnavailable.
    """

    name: str

    @abstractmethod
    async def extract(self, text: str) -> dict:
        """Devuelve {"entities": [{"text", "type"}], "relations": [{"source", "predicate", "target"}]}."""

    @abstractmethod
    async def generate(self, question: str, context: list[dict]) -> dict:
        """context: [{"doc_id", "text"}]. Devuelve {"answer", "doc_ids", "no_support"}."""

    @abstractmethod
    async def health(self) -> bool:
        """True si el modelo puede atender peticiones. No lanza excepciones."""

    async def close(self) -> None:
        """Libera recursos (conexiones HTTP). Opcional."""
