from app.core.config import Settings
from app.providers.base import ModelProvider


def build_provider(settings: Settings) -> ModelProvider:
    """Elige el adaptador según MODEL_PROVIDER. Un proveedor nuevo se registra aquí."""
    if settings.model_provider == "mock":
        from app.providers.mock import MockProvider

        return MockProvider()
    if settings.model_provider == "http":
        from app.providers.http import HttpProvider

        return HttpProvider(settings.model_url, settings.model_timeout_s)
    raise ValueError(f"MODEL_PROVIDER desconocido: {settings.model_provider}")
