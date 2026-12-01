import hashlib
import json
import logging
from typing import Literal

import asyncpg

from app.core.config import settings
from app.core.errors import AppError
from app.embedders.base import Embedder
from app.providers.base import ModelProvider, ModelUnavailable
from app.providers.resilience import call_with_retries
from app.repositories import documents as repo
from app.schemas.documents import DocumentIn, DocumentOut, Entity, Relation
from app.services.chunking import build_chunks
from app.services.extraction import InvalidModelOutput, regex_extract, sorted_extraction, validate_extraction

logger = logging.getLogger(__name__)


def content_hash(doc: DocumentIn) -> str:
    """Huella de todo lo que define el documento: mismo id con otra huella = contenido distinto."""
    canonical = json.dumps({"title": doc.title, "text": doc.text, "groups": doc.groups}, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def ingest_document(
    pool: asyncpg.Pool,
    model: ModelProvider,
    embedder: Embedder,
    doc: DocumentIn,
) -> tuple[DocumentOut, bool]:
    """Ingiere un documento de forma idempotente. Devuelve (resultado, creado).

    Repetir la petición nunca duplica efectos: si el id ya existe se devuelve lo guardado sin
    modificar nada, también cuando dos peticiones con el mismo id llegan a la vez.
    """
    doc_hash = content_hash(doc)

    async with pool.acquire() as conn:
        unknown = await repo.unknown_groups(conn, doc.groups)
        if unknown:
            raise AppError(400, "unknown_group", f"Grupos desconocidos: {', '.join(unknown)}")
        stored_hash = await repo.content_hash(conn, doc.id)
    if stored_hash is not None:
        # Atajo para reintentos: no se vuelve a llamar al modelo.
        return await _already_ingested(pool, doc, doc_hash, stored_hash), False

    # El modelo y los embeddings se calculan fuera de la transacción para no retenerla.
    entities, relations, extraction_status = await _extract(model, doc.text)
    chunks = build_chunks(doc.title, doc.text)
    vectors = await embedder.embed(chunks)

    async with pool.acquire() as conn, conn.transaction():
        inserted = await repo.insert_document(conn, doc, doc_hash, extraction_status)
        if inserted:
            await repo.insert_details(conn, doc, chunks, vectors, embedder.name, entities, relations)

    if not inserted:
        # Otra petición con el mismo id ganó la carrera entre la comprobación y la inserción.
        async with pool.acquire() as conn:
            stored_hash = await repo.content_hash(conn, doc.id)
        return await _already_ingested(pool, doc, doc_hash, stored_hash), False

    logger.info(
        "Documento ingerido",
        extra={"doc_id": doc.id, "extraction": extraction_status, "chunks": len(chunks), "entities": len(entities)},
    )
    entities, relations = sorted_extraction(entities, relations)
    return DocumentOut(id=doc.id, status="ingested", entities=entities, relations=relations), True


async def _extract(model: ModelProvider, text: str) -> tuple[list[Entity], list[Relation], Literal["model", "fallback"]]:
    try:
        raw = await call_with_retries(
            lambda: model.extract(text),
            timeout_s=settings.model_timeout_s,
            retries=settings.model_retries,
        )
        entities, relations = validate_extraction(raw, text)
        return entities, relations, "model"
    except (ModelUnavailable, InvalidModelOutput) as exc:
        # Respaldo: el documento se guarda y se puede consultar; queda marcado como "fallback".
        logger.warning("Extracción con regex de respaldo: %r", exc)
        return regex_extract(text), [], "fallback"


async def _already_ingested(pool: asyncpg.Pool, doc: DocumentIn, doc_hash: str, stored_hash: str | None) -> DocumentOut:
    if stored_hash != doc_hash:
        # Gana la primera versión: actualizar sería otra operación que el contrato no define.
        logger.warning("Mismo id con contenido distinto; se conserva la primera versión", extra={"doc_id": doc.id})
    async with pool.acquire() as conn:
        entities, relations = sorted_extraction(*await repo.extraction(conn, doc.id))
    return DocumentOut(id=doc.id, status="already_ingested", entities=entities, relations=relations)
