from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import documents, health, query
from app.core.config import settings
from app.core.db import create_pool
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.embedders.factory import build_embedder
from app.providers.factory import build_provider

configure_logging(settings.log_level)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.pool = await create_pool(settings.database_url)
    app.state.model = build_provider(settings)
    app.state.embedder = build_embedder(settings)
    try:
        yield
    finally:
        await app.state.model.close()
        await app.state.pool.close()


app = FastAPI(title="Ravenloop", version="0.1.0", lifespan=lifespan)
register_error_handlers(app)
app.add_middleware(RequestContextMiddleware)
app.include_router(health.router)
app.include_router(documents.router)
app.include_router(query.router)
