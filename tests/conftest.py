import json
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings
from app.core.dependencies import get_model
from app.main import app
from app.providers.resilience import ResilientProvider

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"


def load_document(doc_id: str) -> dict:
    """Documento sintético de data/ con el formato de POST /documents."""
    return json.loads((DATA_DIR / f"{doc_id}.json").read_text(encoding="utf-8"))


async def admin_execute(sql: str) -> None:
    """SQL de mantenimiento con el usuario propietario: el rol de la API no puede borrar."""
    engine = create_async_engine(settings.admin_database_url)
    try:
        async with engine.begin() as conn:
            await conn.execute(text(sql))
    finally:
        await engine.dispose()


@pytest.fixture(scope="session", autouse=True)
def migrated_database():
    """Aplica las migraciones a la base de tests una vez por sesión, igual que el servicio migrate."""
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")


@pytest.fixture
def client():
    """Cliente con el ciclo de vida completo contra la base de tests, vacía al empezar cada test."""
    with TestClient(app) as test_client:
        # Los grupos se conservan: los carga la migración inicial. Todo lo demás cuelga de documents.
        test_client.portal.call(admin_execute, "TRUNCATE documents CASCADE")
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def use_model(client):
    """Sustituye el modelo de las rutas durante el test, envuelto como lo hace la fábrica con los reales.

    Devuelve el modelo sin envolver para inspeccionarlo (llamadas, contexto recibido).
    """

    def override(model):
        wrapped = ResilientProvider(
            model, timeout_s=settings.model_timeout_s, retries=settings.model_retries, backoff_s=0
        )
        app.dependency_overrides[get_model] = lambda: wrapped
        return model

    return override


@pytest.fixture
def db(client):
    """Ejecuta una consulta en la base de tests desde el bucle de eventos de la app."""

    async def fetch(query: str):
        async with app.state.engine.connect() as conn:
            return (await conn.execute(text(query))).mappings().all()

    return lambda query: client.portal.call(fetch, query)
