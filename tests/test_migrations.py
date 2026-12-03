"""El esquema de tables.py y el que crean las migraciones son el mismo, y el rol de la API tiene
solo los permisos que necesita (SECURITY.md A20)."""

import asyncio

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings
from app.repositories.tables import metadata


async def _differences() -> list:
    engine = create_async_engine(settings.admin_database_url)
    try:
        async with engine.connect() as conn:
            return await conn.run_sync(lambda sync: compare_metadata(MigrationContext.configure(sync), metadata))
    finally:
        await engine.dispose()


def test_tables_match_the_migrations():
    # Si falla: se cambió tables.py sin crear la migración (o al revés).
    assert asyncio.run(_differences()) == []


async def _run_as_app(sql: str) -> None:
    engine = create_async_engine(settings.database_url)
    try:
        async with engine.begin() as conn:
            await conn.execute(text(sql))
    finally:
        await engine.dispose()


@pytest.mark.skipif(not settings.postgres_app_user, reason="sin rol de la API configurado")
@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM documents",
        "UPDATE documents SET title = 'x'",
        "INSERT INTO groups (name, description) VALUES ('admin', 'x')",
        "CREATE TABLE intruso (id int)",
        "DROP TABLE relations",
    ],
    ids=["delete", "update", "insert-groups", "create-table", "drop-table"],
)
def test_app_role_cannot_modify_beyond_insert(sql):
    with pytest.raises(DBAPIError, match="permission denied|must be owner"):
        asyncio.run(_run_as_app(sql))
