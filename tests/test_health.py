from app.core.dependencies import get_database_probe
from app.domain.ports import ModelProvider


class DownModel(ModelProvider):
    name = "down"

    async def extract(self, text):
        raise NotImplementedError

    async def generate(self, question, context):
        raise NotImplementedError

    async def health(self):
        return False


def test_health_ok(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "model": "ok"}


def test_health_degraded_when_model_unavailable(client, use_model):
    use_model(DownModel())

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "degraded", "model": "unavailable"}


def test_health_down_when_database_does_not_respond(client):
    async def database_down() -> bool:
        raise ConnectionError("PostgreSQL no responde")

    client.app.dependency_overrides[get_database_probe] = lambda: database_down

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "down", "model": "ok"}
