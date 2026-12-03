"""Puertos del dominio: lo que los servicios y la API necesitan del exterior, sin saber quién lo implementa.

Los adaptadores (providers/, embedders/, repositories/) los implementan. Son Protocol: un adaptador puede
declararlo heredando de él (y entonces Python exige los métodos abstractos) o simplemente cumplirlo.
"""

from abc import abstractmethod
from collections.abc import Awaitable, Callable
from typing import Protocol

# Coincide con la columna chunks.embedding vector(384) y con los modelos MiniLM.
EMBEDDING_DIM = 384

# Comprobación de salud de una dependencia (p. ej. la base de datos): True si responde.
HealthProbe = Callable[[], Awaitable[bool]]


class ModelUnavailable(Exception):
    """El modelo no responde, tarda demasiado o devuelve algo inutilizable.

    retryable=False indica un rechazo definitivo (petición inválida, clave incorrecta, modelo
    inexistente): repetir la misma petición daría el mismo error, así que no se reintenta.
    """

    def __init__(self, message: str, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable


class ModelProvider(Protocol):
    """Versión asíncrona de mock-model/model_interface.py.

    Los servicios solo capturan ModelUnavailable: la fábrica envuelve cada adaptador en
    ResilientProvider, que añade timeout y reintentos y convierte cualquier otro fallo en ModelUnavailable.
    """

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
        """Libera recursos (conexiones HTTP). Opcional: por defecto no hace nada."""


class Embedder(Protocol):
    """Convierte textos en vectores de EMBEDDING_DIM posiciones, normalizados (norma 1).

    Los vectores de embedders distintos no son comparables: `name` se guarda con cada fragmento.
    """

    name: str

    @abstractmethod
    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Un vector por texto, en el mismo orden. Un texto sin palabras útiles da el vector cero."""
