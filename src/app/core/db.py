from pathlib import Path

import asyncpg
from pgvector.asyncpg import register_vector

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


async def apply_schema(dsn: str) -> None:
    """Crea la extensión y las tablas. Va antes del pool porque register_vector necesita la extensión."""
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute(SCHEMA_PATH.read_text(encoding="utf-8"))
    finally:
        await conn.close()


async def create_pool(dsn: str) -> asyncpg.Pool:
    await apply_schema(dsn)
    return await asyncpg.create_pool(dsn, min_size=1, max_size=10, init=register_vector)
