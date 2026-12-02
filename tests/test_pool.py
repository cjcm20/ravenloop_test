"""Regla de la base de datos: nunca se mantiene una conexión abierta durante trabajo lento.

Con un pool de una sola conexión y un modelo que tarda MODEL_DELAY_S, varias peticiones a la vez
deben tardar en total lo que una sola llamada al modelo. Si alguna retuviera la conexión mientras
espera al modelo, las peticiones irían de una en una y el total se acercaría a N × MODEL_DELAY_S.
"""

import asyncio
import time

import asyncpg
from pgvector.asyncpg import register_vector

from app.core.config import settings
from app.core.db import apply_schema
from app.embedders.hashing import HashingEmbedder
from app.providers.base import ModelProvider
from app.providers.resilience import ResilientProvider
from app.schemas.documents import DocumentIn
from app.schemas.query import QueryIn
from app.services.ingest import ingest_document
from app.services.query import answer

MODEL_DELAY_S = 0.3
CONCURRENT = 10
# Margen amplio frente al caso serializado (CONCURRENT × MODEL_DELAY_S = 3 s).
MAX_TOTAL_S = CONCURRENT * MODEL_DELAY_S / 2


class SlowModel(ModelProvider):
    name = "slow"

    async def extract(self, text):
        await asyncio.sleep(MODEL_DELAY_S)
        return {"entities": [], "relations": []}

    async def generate(self, question, context):
        await asyncio.sleep(MODEL_DELAY_S)
        return {"answer": "respuesta", "doc_ids": [context[0]["doc_id"]], "no_support": False}

    async def health(self):
        return True


def document(doc_id: str) -> DocumentIn:
    return DocumentIn(id=doc_id, title="Prueba de pool", text="Zorro Plata usa KeyNido.", groups=["soc"])


async def run_with_single_connection(scenario):
    """Ejecuta el escenario con un pool de 1 conexión; si se bloquea, falla por timeout en vez de colgarse."""
    await apply_schema(settings.database_url)
    pool = await asyncpg.create_pool(settings.database_url, min_size=1, max_size=1, init=register_vector)
    model = ResilientProvider(SlowModel(), timeout_s=5, retries=0)
    try:
        await pool.execute("DELETE FROM documents WHERE id LIKE 'POOL-%'")
        started = time.perf_counter()
        result = await asyncio.wait_for(scenario(pool, model, HashingEmbedder()), timeout=10)
        return time.perf_counter() - started, result
    finally:
        await pool.execute("DELETE FROM documents WHERE id LIKE 'POOL-%'")
        await pool.close()


def test_concurrent_ingestion_does_not_hold_the_connection_during_the_model():
    async def scenario(pool, model, embedder):
        docs = [document(f"POOL-{i}") for i in range(CONCURRENT)]
        return await asyncio.gather(*(ingest_document(pool, model, embedder, doc) for doc in docs))

    elapsed, results = asyncio.run(run_with_single_connection(scenario))

    assert all(created for _, created in results)
    assert elapsed < MAX_TOTAL_S, f"{elapsed:.2f} s: alguna ingesta retuvo la conexión durante el modelo"


def test_concurrent_duplicates_with_one_connection_create_one_document():
    async def scenario(pool, model, embedder):
        doc = document("POOL-dup")
        return await asyncio.gather(*(ingest_document(pool, model, embedder, doc) for _ in range(CONCURRENT)))

    _, results = asyncio.run(run_with_single_connection(scenario))

    assert sorted(created for _, created in results) == [False] * (CONCURRENT - 1) + [True]


def test_concurrent_queries_do_not_hold_the_connection_during_the_model():
    async def scenario(pool, model, embedder):
        await ingest_document(pool, model, embedder, document("POOL-q"))
        started = time.perf_counter()
        question = QueryIn(user="u", group="soc", question="¿Qué usa Zorro Plata?")
        results = await asyncio.gather(*(answer(pool, model, embedder, question) for _ in range(CONCURRENT)))
        return time.perf_counter() - started, results

    _, (queries_elapsed, results) = asyncio.run(run_with_single_connection(scenario))

    assert all(result.mode == "model" for result in results)
    assert queries_elapsed < MAX_TOTAL_S, f"{queries_elapsed:.2f} s: alguna consulta retuvo la conexión durante el modelo"

