from abc import ABC, abstractmethod


class ModelUnavailable(Exception):
    """El modelo no responde, tarda demasiado o devuelve algo inutilizable."""


class ModelProvider(ABC):
    """Versión asíncrona de mock-model/model_interface.py. El resto del código solo conoce esta interfaz."""

    name: str

    @abstractmethod
    async def extract(self, text: str) -> dict:
        """Devuelve {"entities": [{"text", "type"}], "relations": [{"source", "predicate", "target"}]}."""

    @abstractmethod
    async def generate(self, question: str, context: list[dict]) -> dict:
        """context: [{"doc_id", "text"}]. Devuelve {"answer", "doc_ids", "no_support"}."""

    @abstractmethod
    async def health(self) -> bool:
        """True si el modelo puede atender peticiones. No lanza excepciones."""

    async def close(self) -> None:
        """Libera recursos (conexiones HTTP). Opcional."""
