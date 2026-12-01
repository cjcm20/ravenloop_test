import asyncio

from fastapi import APIRouter, Request

from app.core.config import settings
from app.schemas.health import Health

router = APIRouter()


async def _database_ok(request: Request) -> bool:
    try:
        async with asyncio.timeout(settings.health_timeout_s):
            await request.app.state.pool.fetchval("SELECT 1")
        return True
    except Exception:
        return False


async def _model_ok(request: Request) -> bool:
    try:
        async with asyncio.timeout(settings.health_timeout_s):
            return await request.app.state.model.health()
    except Exception:
        return False


@router.get("/health", response_model=Health)
async def health(request: Request) -> Health:
    """down: sin base de datos. degraded: sin modelo (se responde con la línea base). ok: todo disponible."""
    database_ok, model_ok = await asyncio.gather(_database_ok(request), _model_ok(request))
    if not database_ok:
        status = "down"
    elif not model_ok:
        status = "degraded"
    else:
        status = "ok"
    return Health(status=status, model="ok" if model_ok else "unavailable")
