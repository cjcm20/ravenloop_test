import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client():
    """Cliente con el ciclo de vida completo: aplica el esquema y abre el pool contra la base de tests."""
    with TestClient(app) as test_client:
        yield test_client
