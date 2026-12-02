from app.core.config import Settings
from app.providers.base import ModelProvider
from app.providers.resilience import ResilientProvider


def build_provider(settings: Settings) -> ModelProvider:
    """El adaptador de MODEL_PROVIDER envuelto con el timeout y los reintentos de la configuración."""
    return ResilientProvider(
        _build_adapter(settings), timeout_s=settings.model_timeout_s, retries=settings.model_retries
    )


def _build_adapter(settings: Settings) -> ModelProvider:
    """Elige el adaptador según MODEL_PROVIDER. Un proveedor nuevo se registra aquí."""
    if settings.model_provider == "mock":
        from app.providers.mock import MockProvider

        return MockProvider()
    if settings.model_provider == "http":
        from app.providers.http import HttpProvider

        return HttpProvider(settings.model_url, settings.model_timeout_s)
    if settings.model_provider == "openai_compatible":
        from app.providers.openai_compatible import OpenAICompatibleProvider

        api_key = settings.model_api_key.get_secret_value() if settings.model_api_key else None
        return OpenAICompatibleProvider(
            settings.model_url, settings.model_name, api_key, settings.model_timeout_s, settings.model_temperature
        )
    raise ValueError(f"MODEL_PROVIDER desconocido: {settings.model_provider}")
