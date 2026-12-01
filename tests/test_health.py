from app.providers.base import ModelProvider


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


def test_health_degraded_when_model_unavailable(client):
    client.app.state.model = DownModel()

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "degraded", "model": "unavailable"}
