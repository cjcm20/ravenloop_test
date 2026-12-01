import hashlib
import math
import re
import unicodedata
from collections import Counter

from app.embedders.base import EMBEDDING_DIM, Embedder

# Palabras vacías frecuentes en español: no aportan significado y solo añaden ruido al vector.
STOPWORDS = frozenset(
    "el la los las un una unos unas de del al a en y o u que se su sus por para con sin "
    "es son fue ser ha han lo le les como mas pero sobre entre desde hasta este esta estos "
    "estas ese esa cual quien donde cuando".split()
)


def tokenize(text: str) -> list[str]:
    """Minúsculas, sin tildes y sin palabras vacías: "Regulación" y "regulacion" son el mismo token."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    without_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return [word for word in re.findall(r"\w+", without_accents) if word not in STOPWORDS]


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
