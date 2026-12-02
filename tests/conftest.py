import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.dependencies import get_model
from app.main import app
from app.providers.resilience import ResilientProvider

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def load_document(doc_id: str) -> dict:
    """Documento sintético de data/ con el formato de POST /documents."""
    return json.loads((DATA_DIR / f"{doc_id}.json").read_text(encoding="utf-8"))


@pytest.fixture
def client():
    """Cliente con el ciclo de vida completo contra la base de tests, vacía al empezar cada test."""
    with TestClient(app) as test_client:
        # Los grupos se conservan: los carga schema.sql. Todo lo demás cuelga de documents.
        test_client.portal.call(app.state.pool.execute, "TRUNCATE documents CASCADE")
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

    def fetch(query: str, *args):
        return client.portal.call(app.state.pool.fetch, query, *args)

    return fetch
