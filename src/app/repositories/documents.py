"""SQL de la ingesta. Las funciones reciben la conexión para que el llamador controle la transacción."""

from typing import Literal

import asyncpg

from app.schemas.documents import DocumentIn, Entity, Relation


async def unknown_groups(conn: asyncpg.Connection, groups: list[str]) -> list[str]:
    rows = await conn.fetch(
        "SELECT g FROM unnest($1::text[]) AS g WHERE g NOT IN (SELECT name FROM groups) ORDER BY g",
        groups,
    )
    return [row["g"] for row in rows]


async def content_hash(conn: asyncpg.Connection, doc_id: str) -> str | None:
    return await conn.fetchval("SELECT content_hash FROM documents WHERE id = $1", doc_id)


async def extraction(conn: asyncpg.Connection, doc_id: str) -> tuple[list[Entity], list[Relation]]:
    entity_rows = await conn.fetch("SELECT text, type FROM entities WHERE doc_id = $1", doc_id)
    relation_rows = await conn.fetch(
        "SELECT source, predicate, target FROM relations WHERE doc_id = $1",
        doc_id,
    )
    return (
        [Entity(**dict(row)) for row in entity_rows],
        [Relation(**dict(row)) for row in relation_rows],
    )


async def insert_document(
    conn: asyncpg.Connection,
    doc: DocumentIn,
    content_hash: str,
    extraction_status: Literal["model", "fallback"],
) -> bool:
    """True si se ha insertado; False si el id ya existía (otra petición llegó antes)."""
    inserted = await conn.fetchval(
        """
        INSERT INTO documents (id, title, text, content_hash, extraction_status)
        VALUES ($1, $2, $3, $4, $5)
        ON CONFLICT (id) DO NOTHING
        RETURNING id
        """,
        doc.id, doc.title, doc.text, content_hash, extraction_status,
    )
    return inserted is not None


async def insert_details(
    conn: asyncpg.Connection,
    doc: DocumentIn,
    chunks: list[str],
    vectors: list[list[float]],
    embedder: str,
    entities: list[Entity],
    relations: list[Relation],
) -> None:
    await conn.executemany(
        "INSERT INTO document_groups (doc_id, group_name) VALUES ($1, $2)",
        [(doc.id, group) for group in doc.groups],
    )
    await conn.executemany(
        "INSERT INTO chunks (doc_id, position, text, embedding, embedder) VALUES ($1, $2, $3, $4, $5)",
        [(doc.id, position, text, vector, embedder) for position, (text, vector) in enumerate(zip(chunks, vectors))],
    )
    await conn.executemany(
        "INSERT INTO entities (doc_id, text, type) VALUES ($1, $2, $3)",
        [(doc.id, entity.text, entity.type) for entity in entities],
    )
    await conn.executemany(
        "INSERT INTO relations (doc_id, source, predicate, target) VALUES ($1, $2, $3, $4)",
        [(doc.id, rel.source, rel.predicate, rel.target) for rel in relations],
    )
