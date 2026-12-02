import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import TypeVar

from app.providers.base import ModelProvider, ModelUnavailable

logger = logging.getLogger(__name__)

T = TypeVar("T")


async def call_with_retries(
    operation: Callable[[], Awaitable[T]],
    *,
    timeout_s: float,
    retries: int,
    backoff_s: float = 0.1,
) -> T:
    """Ejecuta una llamada al modelo con timeout y reintentos con espera creciente.

    Solo para llamadas sin efectos secundarios (extract, generate): repetirlas no duplica nada.
    Cualquier fallo del proveedor, sea cual sea, acaba en ModelUnavailable para que el llamador
    pase al respaldo.
    """
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            async with asyncio.timeout(timeout_s):
                return await operation()
        except Exception as exc:  # el proveedor es código de terceros: cualquier fallo cuenta
            last_error = exc
            logger.warning("Fallo del modelo (intento %d de %d): %r", attempt + 1, retries + 1, exc)
            if not getattr(exc, "retryable", True):
                break  # rechazo definitivo: repetir la petición daría el mismo error
            if attempt < retries:
                await asyncio.sleep(backoff_s * 2**attempt)
    raise ModelUnavailable(repr(last_error)) from last_error


class ResilientProvider(ModelProvider):
    """Envuelve un proveedor con timeout y reintentos en extract y generate.

    Los servicios llaman al modelo sin saber nada de reintentos: solo esperan un resultado o
    ModelUnavailable. health() no se reintenta; /health tiene su propio timeout.
    """

    def __init__(self, inner: ModelProvider, *, timeout_s: float, retries: int, backoff_s: float = 0.1) -> None:
        self.inner = inner
        self.name = inner.name
        self._timeout_s = timeout_s
        self._retries = retries
        self._backoff_s = backoff_s

    async def _call(self, operation: Callable[[], Awaitable[T]]) -> T:
        return await call_with_retries(
            operation, timeout_s=self._timeout_s, retries=self._retries, backoff_s=self._backoff_s
        )

    async def extract(self, text: str) -> dict:
        return await self._call(lambda: self.inner.extract(text))

    async def generate(self, question: str, context: list[dict]) -> dict:
        return await self._call(lambda: self.inner.generate(question, context))

    async def health(self) -> bool:
        return await self.inner.health()

    async def close(self) -> None:
        await self.inner.close()
