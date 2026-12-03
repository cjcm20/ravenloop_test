import hashlib
import json
import logging
from app.domain.errors import UnknownGroups
from app.domain.models import Document, Entity, ExtractionStatus, IngestResult, Relation
from app.embedders.base import Embedder
from app.providers.base import ModelProvider, ModelUnavailable
from app.repositories.documents import DocumentRepository
from app.services.chunking import build_chunks
from app.services.extraction import InvalidModelOutput, regex_extract, sorted_extraction, validate_extraction

logger = logging.getLogger(__name__)


def content_hash(doc: Document) -> str:
    """Huella de todo lo que define el documento: mismo id con otra huella = contenido distinto."""
    # list(): el mismo JSON que cuando los grupos eran una lista, para que los hashes guardados sigan valiendo.
    canonical = json.dumps({"title": doc.title, "text": doc.text, "groups": list(doc.groups)}, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def ingest_document(
    repo: DocumentRepository,
    model: ModelProvider,
    embedder: Embedder,
    doc: Document,
) -> IngestResult:
    """Ingiere un documento de forma idempotente.

    Repetir la petición nunca duplica efectos: si el id ya existe se devuelve lo guardado sin
    modificar nada, también cuando dos peticiones con el mismo id llegan a la vez.
    """
    doc_hash = content_hash(doc)

    # 1. Lectura corta: rechazar pronto, sin llamar al modelo.
    precheck = await repo.precheck(doc.id, doc.groups)
    if precheck.unknown_groups:
        raise UnknownGroups(precheck.unknown_groups)
    if precheck.stored_hash is not None:
        # Atajo para reintentos: no se vuelve a llamar al modelo.
        return await _already_ingested(repo, doc, doc_hash)

    # 2. Trabajo lento sin ninguna conexión abierta.
    entities, relations, extraction_status = await _extract(model, doc.text)
    chunks = build_chunks(doc.title, doc.text)
    vectors = await embedder.embed(chunks)

    # 3. Una única transacción para guardarlo todo.
    inserted = await repo.save_ingested(
        doc, doc_hash, extraction_status, chunks, vectors, embedder.name, entities, relations
    )
    if not inserted:
        # Otra petición con el mismo id ganó la carrera entre la comprobación y la inserción.
        return await _already_ingested(repo, doc, doc_hash)

    logger.info(
        "Documento ingerido",
        extra={"doc_id": doc.id, "extraction": extraction_status, "chunks": len(chunks), "entities": len(entities)},
    )
    entities, relations = sorted_extraction(entities, relations)
    return IngestResult(doc.id, created=True, entities=tuple(entities), relations=tuple(relations))


async def _extract(model: ModelProvider, text: str) -> tuple[list[Entity], list[Relation], ExtractionStatus]:
    try:
        raw = await model.extract(text)
        entities, relations = validate_extraction(raw, text)
        return entities, relations, "model"
    except (ModelUnavailable, InvalidModelOutput) as exc:
        # Respaldo: el documento se guarda y se puede consultar; queda marcado como "fallback".
        logger.warning("Extracción con regex de respaldo: %r", exc)
        return regex_extract(text), [], "fallback"


async def _already_ingested(repo: DocumentRepository, doc: Document, doc_hash: str) -> IngestResult:
    stored = await repo.stored_extraction(doc.id)
    if stored is None:
        # Solo si alguien borró el documento entre medias; la API nunca borra.
        raise RuntimeError(f"El documento {doc.id} existía y ya no está")
    if stored.content_hash != doc_hash:
        # Gana la primera versión: actualizar sería otra operación que el contrato no define.
        logger.warning("Mismo id con contenido distinto; se conserva la primera versión", extra={"doc_id": doc.id})
    entities, relations = sorted_extraction(stored.entities, stored.relations)
    return IngestResult(doc.id, created=False, entities=tuple(entities), relations=tuple(relations))
