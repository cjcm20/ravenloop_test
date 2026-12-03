from mock_model import MockModel

from app.domain.ports import ModelProvider


class MockProvider(ModelProvider):
    """Modelo simulado de la prueba ejecutado dentro del servicio. Requiere mock-model/ en PYTHONPATH."""

    name = "mock"

    def __init__(self) -> None:
        self._model = MockModel()

    async def extract(self, text: str) -> dict:
        return self._model.extract(text)

    async def generate(self, question: str, context: list[dict]) -> dict:
        return self._model.generate(question, context)

    async def health(self) -> bool:
        return self._model.health()
