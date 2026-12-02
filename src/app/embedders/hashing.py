import hashlib
import math
from collections import Counter

from app.domain.text import tokenize
from app.embedders.base import EMBEDDING_DIM, Embedder


def _bucket(token: str) -> tuple[int, float]:
    """Posición y signo del token en el vector.

    Usa blake2b y no hash(): hash() cambia entre procesos (PYTHONHASHSEED) y los vectores
    guardados dejarían de coincidir con los de las consultas tras un reinicio.
    """
    digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
    value = int.from_bytes(digest, "big")
    # El signo reparte las colisiones: dos tokens en la misma posición tienden a compensarse.
    return value % EMBEDDING_DIM, 1.0 if value >> 63 else -1.0


class HashingEmbedder(Embedder):
    """Proyecta cada palabra en una posición fija del vector (hashing trick).

    Sin red ni dependencias y siempre con el mismo resultado. Encuentra textos con palabras
    en común, no sinónimos: la búsqueda semántica real es el embedder `minilm`.
    """

    name = "hashing"

    def embed_one(self, text: str) -> list[float]:
        vector = [0.0] * EMBEDDING_DIM
        for token, count in Counter(tokenize(text)).items():
            index, sign = _bucket(token)
            # log atenúa las palabras repetidas para que no dominen el vector.
            vector[index] += sign * (1.0 + math.log(count))
        norm = math.sqrt(sum(value * value for value in vector))
        return [value / norm for value in vector] if norm else vector

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_one(text) for text in texts]
