"""Acceso a datos de la ingesta. Las funciones reciben la conexión para que el llamador controle la transacción."""

from typing import Literal

from sqlalchemy import insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncConnection

from app.repositories.tables import chunks, document_groups, documents, entities, groups, relations
from app.schemas.documents import DocumentIn, Entity, Relation


async def unknown_groups(conn: AsyncConnection, names: list[str]) -> list[str]:
    known = set(await conn.scalars(select(groups.c.name).where(groups.c.name.in_(names))))
    return sorted(set(names) - known)


async def content_hash(conn: AsyncConnection, doc_id: str) -> str | None:
    return await conn.scalar(select(documents.c.content_hash).where(documents.c.id == doc_id))


async def extraction(conn: AsyncConnection, doc_id: str) -> tuple[list[Entity], list[Relation]]:
    entity_rows = await conn.execute(select(entities.c.text, entities.c.type).where(entities.c.doc_id == doc_id))
    relation_rows = await conn.execute(
        select(relations.c.source, relations.c.predicate, relations.c.target).where(relations.c.doc_id == doc_id)
    )
    return (
        [Entity(**row) for row in entity_rows.mappings()],
        [Relation(**row) for row in relation_rows.mappings()],
    )


async def insert_document(
    conn: AsyncConnection,
    doc: DocumentIn,
    content_hash: str,
    extraction_status: Literal["model", "fallback"],
) -> bool:
    """True si se ha insertado; False si el id ya existía (otra petición llegó antes)."""
    statement = (
        pg_insert(documents)
        .values(
            id=doc.id,
            title=doc.title,
            text=doc.text,
            content_hash=content_hash,
            extraction_status=extraction_status,
        )
        .on_conflict_do_nothing(index_elements=[documents.c.id])
        .returning(documents.c.id)
    )
    return (await conn.scalar(statement)) is not None


async def insert_details(
    conn: AsyncConnection,
    doc: DocumentIn,
    chunk_texts: list[str],
    vectors: list[list[float]],
    embedder: str,
    extracted_entities: list[Entity],
    extracted_relations: list[Relation],
) -> None:
    rows_by_table = [
        (document_groups, [{"doc_id": doc.id, "group_name": group} for group in doc.groups]),
        (
            chunks,
            [
                {"doc_id": doc.id, "position": position, "text": text, "embedding": vector, "embedder": embedder}
                for position, (text, vector) in enumerate(zip(chunk_texts, vectors))
            ],
        ),
        (entities, [{"doc_id": doc.id, "text": entity.text, "type": entity.type} for entity in extracted_entities]),
        (
            relations,
            [
                {"doc_id": doc.id, "source": rel.source, "predicate": rel.predicate, "target": rel.target}
                for rel in extracted_relations
            ],
        ),
    ]
    for table, rows in rows_by_table:
        if rows:  # una lista vacía haría un INSERT sin valores
            await conn.execute(insert(table), rows)
