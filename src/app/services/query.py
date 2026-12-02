"""Orquestador de consultas: permisos → búsqueda → generación → validación → respaldo."""

import logging
import time
from dataclasses import dataclass
from typing import Literal

import asyncpg

from app.core.config import settings
from app.core.errors import AppError
from app.embedders.base import Embedder
from app.providers.base import ModelProvider, ModelUnavailable
from app.providers.resilience import call_with_retries
from app.repositories import search as repo
from app.repositories.search import Chunk
from app.schemas.query import QueryIn, QueryOut, Source
from app.services.baseline import extractive_answer, shared_words
from app.services.chunking import split_sentences

logger = logging.getLogger(__name__)

NO_SUPPORT_ANSWER = "No hay información suficiente en los documentos autorizados para responder."

# model: respondió el modelo. fallback: línea base sin modelo. no_context: ningún documento
# autorizado era relevante y no se llamó al modelo.
AnswerMode = Literal["model", "fallback", "no_context"]


@dataclass(frozen=True)
class QueryResult:
    out: QueryOut
    mode: AnswerMode


class InvalidModelAnswer(Exception):
    """La respuesta del modelo no tiene la forma {"answer": str, "doc_ids": [str], "no_support": bool}."""


async def answer(pool: asyncpg.Pool, model: ModelProvider, embedder: Embedder, query: QueryIn) -> QueryResult:
    started = time.perf_counter()

    # 1. Grupo: uno desconocido no llega a buscar nada.
    async with pool.acquire() as conn:
        if not await repo.group_exists(conn, query.group):
            raise AppError(403, "group_not_authorized", f"Grupo no autorizado: {query.group}")

    # 2. Búsqueda con el filtro de permisos dentro del SQL.
    [vector] = await embedder.embed([query.question])
    has_words = any(vector)  # vector cero: la similitud coseno no está definida
    async with pool.acquire() as conn:
        chunks = await repo.hybrid_search(
            conn, query.group, query.question, vector if has_words else None, embedder.name, settings.retrieval_top_k
        )
        # Orden del contexto: por la mejor frase de cada documento. Los títulos (posición 0) ayudan a
        # encontrar el documento pero no son respuestas: sus documentos van detrás si no tienen frases.
        # sorted() es estable, así que se conserva el orden de relevancia dentro de cada grupo.
        by_sentence = sorted(chunks, key=lambda chunk: chunk.position == 0)
        doc_ids = list(dict.fromkeys(chunk.doc_id for chunk in by_sentence))[: settings.context_max_docs]
        texts = await repo.authorized_texts(conn, query.group, doc_ids)

    if not texts:
        result = QueryResult(_no_support(), "no_context")
    else:
        # 3. Contexto: solo documentos autorizados, con un límite de tamaño.
        context = _build_context(doc_ids, texts)
        try:
            result = QueryResult(await _generate(model, query.question, context, texts), "model")
        except (ModelUnavailable, InvalidModelAnswer) as exc:
            if not settings.fallback_enabled:
                raise AppError(503, "model_unavailable", "El modelo no está disponible") from exc
            logger.warning("Respuesta con la línea base: %r", exc)
            result = QueryResult(_baseline(query.question, chunks), "fallback")

    logger.info(
        "Consulta respondida",
        extra={
            "user": query.user,
            "group": query.group,
            "mode": result.mode,
            "no_support": result.out.no_support,
            "doc_ids": [source.doc_id for source in result.out.sources],
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
        },
    )
    return result


def _build_context(doc_ids: list[str], texts: dict[str, str]) -> list[dict]:
    context, budget = [], settings.context_max_chars
    for doc_id in doc_ids:
        if doc_id not in texts or budget <= 0:
            continue
        text = texts[doc_id][:budget]
        context.append({"doc_id": doc_id, "text": text})
        budget -= len(text)
    return context


async def _generate(model: ModelProvider, question: str, context: list[dict], texts: dict[str, str]) -> QueryOut:
    # 4. Generación con timeout y reintentos (es una lectura: repetir no tiene efectos).
    raw = await call_with_retries(
        lambda: model.generate(question, context),
        timeout_s=settings.model_timeout_s,
        retries=settings.model_retries,
    )

    # 5. Validación de la salida, sea cual sea el proveedor.
    if not isinstance(raw, dict):
        raise InvalidModelAnswer(f"Se esperaba un objeto, llegó {type(raw).__name__}")
    model_answer, cited, no_support = raw.get("answer"), raw.get("doc_ids"), raw.get("no_support")
    if not isinstance(model_answer, str) or not isinstance(cited, list) or not isinstance(no_support, bool):
        raise InvalidModelAnswer("Faltan answer, doc_ids o no_support con su tipo")

    allowed = {item["doc_id"] for item in context}
    outside = [doc_id for doc_id in cited if doc_id not in allowed]
    if outside:
        # Un modelo no debería citar documentos que no ha recibido: se ignoran y queda registrado.
        logger.warning("El modelo citó documentos fuera del contexto autorizado: %s", outside)
    cited_ids = list(dict.fromkeys(doc_id for doc_id in cited if doc_id in allowed))

    if no_support or not cited_ids or not model_answer.strip():
        return _no_support()
    sources = [Source(doc_id=doc_id, snippet=_snippet(model_answer, texts[doc_id])) for doc_id in cited_ids]
    return QueryOut(answer=model_answer.strip(), sources=sources, no_support=False)


def _snippet(answer_text: str, doc_text: str) -> str:
    """La frase del documento citado que respalda la respuesta: la literal si existe, o la más parecida."""
    sentences = split_sentences(doc_text)
    if answer_text.strip() in sentences:
        return answer_text.strip()
    return max(sentences, key=lambda sentence: shared_words(answer_text, sentence), default=doc_text)


def _baseline(question: str, chunks: list[Chunk]) -> QueryOut:
    found = extractive_answer(question, chunks)
    if found is None:
        return _no_support()
    return QueryOut(
        answer=found.sentence,
        sources=[Source(doc_id=found.doc_id, snippet=found.sentence)],
        no_support=False,
    )


def _no_support() -> QueryOut:
    # Mensaje fijo: sin respaldo no se devuelve texto redactado por el modelo.
    return QueryOut(answer=NO_SUPPORT_ANSWER, sources=[], no_support=True)
