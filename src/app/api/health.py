import asyncio

import asyncpg
from fastapi import APIRouter

from app.core.config import settings
from app.core.dependencies import ModelDep, PoolDep
from app.providers.base import ModelProvider
from app.schemas.health import Health

router = APIRouter()


async def _database_ok(pool: asyncpg.Pool) -> bool:
    try:
        async with asyncio.timeout(settings.health_timeout_s):
            await pool.fetchval("SELECT 1")
        return True
    except Exception:
        return False


async def _model_ok(model: ModelProvider) -> bool:
    try:
        async with asyncio.timeout(settings.health_timeout_s):
            return await model.health()
    except Exception:
        return False


@router.get("/health", response_model=Health)
async def health(pool: PoolDep, model: ModelDep) -> Health:
    """down: sin base de datos. degraded: sin modelo (se responde con la línea base). ok: todo disponible."""
    database_ok, model_ok = await asyncio.gather(_database_ok(pool), _model_ok(model))
    if not database_ok:
        status = "down"
    elif not model_ok:
        status = "degraded"
    else:
        status = "ok"
    return Health(status=status, model="ok" if model_ok else "unavailable")
