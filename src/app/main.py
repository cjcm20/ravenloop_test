import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from app.core.config import settings
from app.core.db import create_pool
from app.providers.factory import build_provider
from app.schemas.health import Health


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.pool = await create_pool(settings.database_url)
    app.state.model = build_provider(settings)
    try:
        yield
    finally:
        await app.state.model.close()
        await app.state.pool.close()


app = FastAPI(title="Ravenloop", version="0.1.0", lifespan=lifespan)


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


@app.get("/health", response_model=Health)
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
