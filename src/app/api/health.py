import asyncio

from fastapi import APIRouter
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import settings
from app.core.dependencies import EngineDep, ModelDep
from app.providers.base import ModelProvider
from app.schemas.health import Health

router = APIRouter()


async def _database_ok(engine: AsyncEngine) -> bool:
    try:
        async with asyncio.timeout(settings.health_timeout_s), engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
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
async def health(engine: EngineDep, model: ModelDep) -> Health:
    """down: sin base de datos. degraded: sin modelo (se responde con la línea base). ok: todo disponible."""
    database_ok, model_ok = await asyncio.gather(_database_ok(engine), _model_ok(model))
    if not database_ok:
        status = "down"
    elif not model_ok:
        status = "degraded"
    else:
        status = "ok"
    return Health(status=status, model="ok" if model_ok else "unavailable")
