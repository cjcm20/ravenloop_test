from app.core.config import Settings
from app.embedders.base import Embedder


def build_embedder(settings: Settings) -> Embedder:
    """Elige el embedder según EMBEDDER. Un embedder nuevo se registra aquí."""
    if settings.embedder == "hashing":
        from app.embedders.hashing import HashingEmbedder

        return HashingEmbedder()
    raise ValueError(f"EMBEDDER desconocido: {settings.embedder}")
