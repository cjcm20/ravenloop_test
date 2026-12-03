"""Traducción de errores HTTP de los proveedores de modelo a ModelUnavailable."""

import httpx

from app.domain.ports import ModelUnavailable


def http_error(path: str, exc: Exception) -> ModelUnavailable:
    """Traduce un error HTTP a ModelUnavailable, con el motivo que da el proveedor.

    4xx (salvo 408 y 429) es un rechazo definitivo; 5xx, 408, 429 y los fallos de red son transitorios.
    El cuerpo de la respuesta se incluye recortado: es donde el proveedor explica el rechazo.
    """
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        retryable = status >= 500 or status in (408, 429)
        return ModelUnavailable(f"{path}: HTTP {status}: {exc.response.text[:500]}", retryable=retryable)
    return ModelUnavailable(f"{path}: {exc!r}")
