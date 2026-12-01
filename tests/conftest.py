import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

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
        original_model = app.state.model
        yield test_client
        app.state.model = original_model


@pytest.fixture
def db(client):
    """Ejecuta una consulta en la base de tests desde el bucle de eventos de la app."""

    def fetch(query: str, *args):
        return client.portal.call(app.state.pool.fetch, query, *args)

    return fetch
