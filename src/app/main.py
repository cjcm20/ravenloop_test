from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import documents, health, query
from app.core.config import settings
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.embedders.factory import build_embedder
from app.providers.factory import build_provider
from app.repositories.db import create_engine, database_probe
from app.repositories.documents import DocumentRepository
from app.repositories.search import SearchRepository

configure_logging(settings.log_level)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.engine = create_engine(
        settings.database_url, pool_size=settings.db_pool_size, pool_timeout_s=settings.db_pool_timeout_s
    )
    app.state.database_probe = database_probe(app.state.engine)
    app.state.documents = DocumentRepository(app.state.engine)
    app.state.search = SearchRepository(app.state.engine)
    app.state.model = build_provider(settings)
    app.state.embedder = build_embedder(settings)
    try:
        yield
    finally:
        await app.state.model.close()
        await app.state.engine.dispose()


app = FastAPI(title="Prueba técnica: análisis documental con IA", version="0.1.0", lifespan=lifespan)
register_error_handlers(app)
app.add_middleware(RequestContextMiddleware)
app.include_router(health.router)
app.include_router(documents.router)
app.include_router(query.router)
