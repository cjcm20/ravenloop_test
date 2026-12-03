"""Acceso a datos de la ingesta. Los servicios nunca ven conexiones ni transacciones: cada método
abre y devuelve su conexión, así que no pueden retenerla durante trabajo lento (ARCHITECTURE.md §3.8)."""

from dataclasses import dataclass
from typing import Literal

from sqlalchemy import insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from app.repositories.db import autocommit
from app.repositories.tables import chunks, document_groups, documents, entities, groups, relations
from app.schemas.documents import DocumentIn, Entity, Relation


@dataclass(frozen=True)
class Precheck:
    unknown_groups: list[str]
    stored_hash: str | None  # None si el id no existe


@dataclass(frozen=True)
class StoredExtraction:
    content_hash: str
    entities: list[Entity]
    relations: list[Relation]


class DocumentRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        self._reads = autocommit(engine)

    async def precheck(self, doc_id: str, group_names: list[str]) -> Precheck:
        """Lectura corta previa a la ingesta: grupos desconocidos y hash del documento si ya existe."""
        async with self._reads.connect() as conn:
            known = set(await conn.scalars(select(groups.c.name).where(groups.c.name.in_(group_names))))
            stored_hash = await conn.scalar(select(documents.c.content_hash).where(documents.c.id == doc_id))
        return Precheck(sorted(set(group_names) - known), stored_hash)

    async def save_ingested(
        self,
        doc: DocumentIn,
        content_hash: str,
        extraction_status: Literal["model", "fallback"],
        chunk_texts: list[str],
        vectors: list[list[float]],
        embedder: str,
        extracted_entities: list[Entity],
        extracted_relations: list[Relation],
    ) -> bool:
        """Guarda todo en una sola transacción. False si el id ya existía (otra petición llegó antes)."""
        async with self._engine.begin() as conn:
            inserted = await conn.scalar(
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
            if inserted is None:
                return False
            await _insert_details(
                conn, doc, chunk_texts, vectors, embedder, extracted_entities, extracted_relations
            )
        return True

    async def stored_extraction(self, doc_id: str) -> StoredExtraction | None:
        """Hash, entidades y relaciones de un documento ya guardado, en una sola conexión."""
        async with self._reads.connect() as conn:
            stored_hash = await conn.scalar(select(documents.c.content_hash).where(documents.c.id == doc_id))
            if stored_hash is None:
                return None
            entity_rows = await conn.execute(
                select(entities.c.text, entities.c.type).where(entities.c.doc_id == doc_id)
            )
            relation_rows = await conn.execute(
                select(relations.c.source, relations.c.predicate, relations.c.target).where(
                    relations.c.doc_id == doc_id
                )
            )
            return StoredExtraction(
                stored_hash,
                [Entity(**row) for row in entity_rows.mappings()],
                [Relation(**row) for row in relation_rows.mappings()],
            )


async def _insert_details(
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
