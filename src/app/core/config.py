from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuración leída de variables de entorno y, fuera de Docker, de .env/.dev.

    Ningún secreto tiene valor por defecto. Las variables de entorno tienen prioridad sobre el fichero.
    """

    model_config = SettingsConfigDict(env_file=".env/.dev", extra="ignore", env_parse_none_str="null")

    postgres_user: str
    postgres_password: str
    postgres_db: str
    postgres_host: str = "localhost"
    postgres_port: int = 5432

    model_provider: Literal["mock", "http", "openai_compatible"] = "mock"
    model_url: str = "http://localhost:9000"
    # Solo para openai_compatible. La clave nunca tiene valor por defecto ni va al repositorio.
    model_name: str = ""
    model_api_key: SecretStr | None = None
    # 0 = respuestas lo más deterministas posible. "null" = no se envía (algunos modelos solo aceptan su valor por defecto).
    model_temperature: float | None = 0.0
    model_timeout_s: float = 2.0
    # Reintentos adicionales tras el primer intento, solo para llamadas sin efectos secundarios.
    model_retries: int = 1

    embedder: Literal["hashing"] = "hashing"

    # Consulta
    retrieval_top_k: int = 8
    context_max_docs: int = 5
    context_max_chars: int = 12_000
    # Si el modelo falla: True responde con la línea base; False devuelve 503 (fuera del contrato).
    fallback_enabled: bool = True

    health_timeout_s: float = 1.0

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @property
    def database_url(self) -> str:
        return (
            f"postgresql://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


# Pyright no sabe que pydantic-settings rellena los campos obligatorios desde el entorno.
settings = Settings()  # pyright: ignore[reportCallIssue]
