from abc import ABC, abstractmethod

# Coincide con la columna chunks.embedding vector(384) y con los modelos MiniLM.
EMBEDDING_DIM = 384


class Embedder(ABC):
    """Convierte textos en vectores de EMBEDDING_DIM posiciones, normalizados (norma 1).

    Los vectores de embedders distintos no son comparables: `name` se guarda con cada fragmento.
    """

    name: str

    @abstractmethod
    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Un vector por texto, en el mismo orden. Un texto sin palabras útiles da el vector cero."""
