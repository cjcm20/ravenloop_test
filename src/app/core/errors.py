"""Todas las respuestas de error siguen el esquema Error del contrato: {"error", "detail"?}."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import TimeoutError as PoolTimeout
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.domain.errors import AnswerUnavailable, DomainError, GroupNotAuthorized, InvalidDocument, UnknownGroups
from app.schemas.error import Error

logger = logging.getLogger(__name__)

# Códigos de error estables para los clientes; el texto de "detail" puede cambiar.
_HTTP_ERROR_CODES = {400: "invalid_request", 404: "not_found", 405: "method_not_allowed"}

# Único sitio que decide el código HTTP de cada error de dominio.
_DOMAIN_ERRORS: dict[type[DomainError], tuple[int, str]] = {
    InvalidDocument: (400, "invalid_request"),
    UnknownGroups: (400, "unknown_group"),
    GroupNotAuthorized: (403, "group_not_authorized"),
    AnswerUnavailable: (503, "model_unavailable"),
}


def _response(status_code: int, error: str, detail: str | None = None) -> JSONResponse:
    body = Error(error=error, detail=detail).model_dump(exclude_none=True)
    return JSONResponse(status_code=status_code, content=body)


def _describe_validation(exc: RequestValidationError) -> str:
    """Campo y motivo de cada error, sin repetir la entrada (puede ser larga o sensible)."""
    parts = []
    for err in exc.errors():
        location = ".".join(str(part) for part in err["loc"] if part != "body")
        parts.append(f"{location}: {err['msg']}" if location else err["msg"])
    return "; ".join(parts)


async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # El contrato usa 400 para entradas inválidas; FastAPI devolvería 422.
    return _response(400, "invalid_request", _describe_validation(exc))


async def _domain_error(request: Request, exc: DomainError) -> JSONResponse:
    mapping = _DOMAIN_ERRORS.get(type(exc))
    if mapping is None:
        # Un error de dominio nuevo sin traducción es un fallo nuestro, no del cliente.
        return await _unexpected_error(request, exc)
    status_code, error = mapping
    return _response(status_code, error, str(exc))


async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    error = _HTTP_ERROR_CODES.get(exc.status_code, "http_error")
    return _response(exc.status_code, error, str(exc.detail))


async def _pool_exhausted(request: Request, exc: PoolTimeout) -> JSONResponse:
    # Saturación, no fallo: el cliente puede reintentar. Fuera del contrato, como el 503 sin respaldo.
    logger.warning("Sin conexiones libres en el pool tras la espera máxima", extra={"path": request.url.path})
    return _response(503, "database_busy", "Base de datos saturada; reintenta en unos segundos")


async def _unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    # El detalle queda en el log; al cliente no se le filtran trazas ni datos internos.
    logger.exception("Error no controlado en %s %s", request.method, request.url.path)
    return _response(500, "internal_error")


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(DomainError, _domain_error)
    app.add_exception_handler(PoolTimeout, _pool_exhausted)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(Exception, _unexpected_error)
