"""Motor de SQLAlchemy sobre asyncpg y su pool de conexiones."""

from sqlalchemy import URL, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.domain.ports import HealthProbe


def create_engine(url: URL, *, pool_size: int, pool_timeout_s: float) -> AsyncEngine:
    """Pool de tamaño fijo. Si no hay conexión libre en pool_timeout_s, SQLAlchemy lanza
    sqlalchemy.exc.TimeoutError en lugar de esperar sin límite (core/errors.py → 503).

    Los vectores los convierte el tipo Vector de pgvector.sqlalchemy (tables.py); no se registra el
    codec binario de pgvector.asyncpg, que espera listas y no el texto que produce ese tipo.
    """
    return create_async_engine(
        url,
        pool_size=pool_size,
        max_overflow=0,
        pool_timeout=pool_timeout_s,
        pool_pre_ping=True,
    )


def autocommit(engine: AsyncEngine) -> AsyncEngine:
    """Mismo pool, pero sin BEGIN/ROLLBACK: para lecturas. La API nunca actualiza ni borra filas, así
    que una lectura no necesita una transacción que la aísle. Ahorra dos viajes a la base por conexión."""
    return engine.execution_options(isolation_level="AUTOCOMMIT")


def database_probe(engine: AsyncEngine) -> HealthProbe:
    """Comprobación de salud de la base de datos para /health: la API no necesita conocer SQLAlchemy."""

    async def probe() -> bool:
        async with autocommit(engine).connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True

    return probe
