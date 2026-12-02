import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import TypeVar

from app.providers.base import ModelUnavailable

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
