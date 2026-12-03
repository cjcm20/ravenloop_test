from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    """Configuración leída de variables de entorno y, fuera de Docker, de .env/.dev.

    Ningún secreto tiene valor por defecto. Las variables de entorno tienen prioridad sobre el fichero.
    """

    model_config = SettingsConfigDict(env_file=".env/.dev", extra="ignore", env_parse_none_str="null")

    # Propietario de la base: migraciones y tareas de mantenimiento (tests, evaluación).
    postgres_user: str
    postgres_password: str
    postgres_db: str
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    # Rol de la API, con permisos mínimos. Sin él, la API usa el propietario.
    postgres_app_user: str | None = None
    postgres_app_password: str | None = None
    db_pool_size: int = 10
    # Espera máxima por una conexión libre; después, 503 database_busy.
    db_pool_timeout_s: float = 5.0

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

    def _url(self, user: str, password: str) -> URL:
        # URL.create guarda usuario y contraseña como componentes: una contraseña con "@" o "/" no rompe la URL.
        return URL.create(
            "postgresql+asyncpg",
            username=user,
            password=password,
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )

    @property
    def database_url(self) -> URL:
        """Conexión de la API: el rol con permisos mínimos si está configurado."""
        if self.postgres_app_user and self.postgres_app_password:
            return self._url(self.postgres_app_user, self.postgres_app_password)
        return self.admin_database_url

    @property
    def admin_database_url(self) -> URL:
        """Conexión del propietario: migraciones, limpieza en tests y evaluación."""
        return self._url(self.postgres_user, self.postgres_password)


# Pyright no sabe que pydantic-settings rellena los campos obligatorios desde el entorno.
settings = Settings()  # pyright: ignore[reportCallIssue]
