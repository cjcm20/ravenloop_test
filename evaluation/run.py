"""Evaluación: 12 casos contra el sistema con modelo y contra la línea base sin modelo.

Uso: docker compose run --rm eval

- Usa su propia base de datos (POSTGRES_DB, por defecto ravenloop_eval) y la vacía al empezar.
- "Modelo": la API completa con el proveedor configurado (el mock por HTTP en docker compose).
- "Línea base": la misma API y la misma búsqueda, sin modelo: responde siempre la línea base extractiva.
- Cada llamada al modelo se mide (caracteres, latencia) para estimar tokens y coste.
- Mide además el rendimiento de la ingesta frente a la referencia de 500 documentos por minuto.

Variables: EVAL_REPETITIONS (20), EVAL_INGEST_DOCS (300), EVAL_PRICE_INPUT_PER_MTOK (0.15),
EVAL_PRICE_OUTPUT_PER_MTOK (0.60). Los precios son supuestos en USD por millón de tokens.
"""

import asyncio
import json
import math
import os
import statistics
import time
from dataclasses import dataclass, field
from pathlib import Path

import asyncpg
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings
from app.core.dependencies import get_model
from app.main import app
from app.providers.base import ModelProvider, ModelUnavailable
from evaluation.cases import CASES, Case, check

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
REPETITIONS = int(os.environ.get("EVAL_REPETITIONS", "20"))
INGEST_DOCS = int(os.environ.get("EVAL_INGEST_DOCS", "300"))
PRICE_INPUT = float(os.environ.get("EVAL_PRICE_INPUT_PER_MTOK", "0.15"))
PRICE_OUTPUT = float(os.environ.get("EVAL_PRICE_OUTPUT_PER_MTOK", "0.60"))
CHARS_PER_TOKEN = 4  # aproximación habitual; el mock no informa de tokens reales


def tokens(chars: int) -> int:
    return math.ceil(chars / CHARS_PER_TOKEN)


def cost_usd(chars_in: int, chars_out: int) -> float:
    return (tokens(chars_in) * PRICE_INPUT + tokens(chars_out) * PRICE_OUTPUT) / 1_000_000


def percentile(values: list[float], pct: float) -> float:
    """Percentil por rango más cercano: el valor observado por debajo del cual queda el pct % de las muestras."""
    if not values:
        return float("nan")
    ordered = sorted(values)
    return ordered[max(0, math.ceil(pct / 100 * len(ordered)) - 1)]


@dataclass
class ModelCall:
    kind: str
    chars_in: int
    chars_out: int
    seconds: float


class MeteredProvider(ModelProvider):
    """Envuelve al proveedor real y registra cada llamada sin cambiar su comportamiento."""

    def __init__(self, inner: ModelProvider) -> None:
        self.inner = inner
        self.name = inner.name
        self.calls: list[ModelCall] = []

    async def extract(self, text):
        started = time.perf_counter()
        result = await self.inner.extract(text)
        self.calls.append(ModelCall("extract", len(text), len(json.dumps(result, ensure_ascii=False)), time.perf_counter() - started))
        return result

    async def generate(self, question, context):
        started = time.perf_counter()
        result = await self.inner.generate(question, context)
        chars_in = len(question) + sum(len(item["text"]) for item in context)
        chars_out = len(result.get("answer", "")) if isinstance(result, dict) else 0
        self.calls.append(ModelCall("generate", chars_in, chars_out, time.perf_counter() - started))
        return result

    async def health(self):
        return await self.inner.health()

    async def close(self):
        await self.inner.close()


class NoModel(ModelProvider):
    """Sistema sin modelo de lenguaje: toda consulta pasa a la línea base extractiva."""

    name = "none"

    async def extract(self, text):
        raise ModelUnavailable("sin modelo")

    async def generate(self, question, context):
        raise ModelUnavailable("sin modelo")

    async def health(self):
        return False


@dataclass
class Run:
    system: str
    latencies: dict[str, list[float]] = field(default_factory=dict)
    failures: dict[str, list[str]] = field(default_factory=dict)
    modes: dict[str, set[str]] = field(default_factory=dict)
    inconsistent: set[str] = field(default_factory=set)
    model_calls: list[ModelCall] = field(default_factory=list)


async def ensure_database() -> None:
    conn = await asyncpg.connect(
        user=settings.postgres_user, password=settings.postgres_password,
        host=settings.postgres_host, port=settings.postgres_port, database="postgres",
    )
    try:
        if not await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", settings.postgres_db):
            await conn.execute(f'CREATE DATABASE "{settings.postgres_db}"')
    finally:
        await conn.close()


async def admin_execute(sql: str) -> None:
    """SQL de mantenimiento con el usuario propietario: el rol de la API no puede borrar."""
    engine = create_async_engine(settings.admin_database_url)
    try:
        async with engine.begin() as conn:
            await conn.execute(text(sql))
    finally:
        await engine.dispose()


def load_documents() -> list[dict]:
    return [json.loads(path.read_text(encoding="utf-8")) for path in sorted(DATA_DIR.glob("D*.json"))]


def run_suite(client: TestClient, system: str, model: ModelProvider) -> Run:
    metered = MeteredProvider(model)
    app.dependency_overrides[get_model] = lambda: metered
    run = Run(system)
    for repetition in range(REPETITIONS):
        for case in CASES:
            started = time.perf_counter()
            response = client.post(case.endpoint, json=case.body)
            elapsed = time.perf_counter() - started
            failures = check(case, response.status_code, response.json())
            run.latencies.setdefault(case.id, []).append(elapsed)
            run.modes.setdefault(case.id, set()).add(response.headers.get("X-Answer-Mode", "-"))
            if repetition == 0:
                run.failures[case.id] = failures
            elif failures != run.failures[case.id]:
                run.inconsistent.add(case.id)
    run.model_calls = [call for call in metered.calls if call.kind == "generate"]
    return run


def measure_ingest(client: TestClient, model: ModelProvider) -> dict:
    """Ingesta secuencial de copias de los documentos con ids nuevos (con extracción y embeddings)."""
    metered = MeteredProvider(model)
    app.dependency_overrides[get_model] = lambda: metered
    originals = load_documents()
    per_doc = []
    started = time.perf_counter()
    for index in range(INGEST_DOCS):
        doc = {**originals[index % len(originals)], "id": f"S{index:05d}"}
        doc_started = time.perf_counter()
        assert client.post("/documents", json=doc).status_code == 201
        per_doc.append(time.perf_counter() - doc_started)
    total = time.perf_counter() - started
    client.portal.call(admin_execute, "DELETE FROM documents WHERE id LIKE 'S%'")
    calls = metered.calls
    return {
        "docs": INGEST_DOCS,
        "seconds": total,
        "docs_per_minute": INGEST_DOCS / total * 60,
        "p95_ms": percentile(per_doc, 95) * 1000,
        "cost_per_doc": sum(cost_usd(c.chars_in, c.chars_out) for c in calls) / INGEST_DOCS,
    }


def summarize(run: Run) -> dict:
    quality_cases = [case for case in CASES if case.answer_quality]
    correct_all = sum(not run.failures[case.id] for case in CASES)
    correct_quality = sum(not run.failures[case.id] for case in quality_cases)
    query_latencies = [
        seconds for case in CASES if case.endpoint == "/query" and case.expected_status == 200
        for seconds in run.latencies[case.id]
    ]
    model_seconds = [call.seconds for call in run.model_calls]
    total_cost = sum(cost_usd(call.chars_in, call.chars_out) for call in run.model_calls)
    quality_requests = len(quality_cases) * REPETITIONS
    correct_requests = correct_quality * REPETITIONS
    return {
        "correct_all": correct_all,
        "correct_quality": correct_quality,
        "quality_cases": len(quality_cases),
        "p50_ms": percentile(query_latencies, 50) * 1000,
        "p95_ms": percentile(query_latencies, 95) * 1000,
        "model_p50_ms": percentile(model_seconds, 50) * 1000,
        "model_p95_ms": percentile(model_seconds, 95) * 1000,
        "model_calls_per_query": len(run.model_calls) / quality_requests,
        "tokens_in_per_call": statistics.mean(tokens(c.chars_in) for c in run.model_calls) if run.model_calls else 0,
        "tokens_out_per_call": statistics.mean(tokens(c.chars_out) for c in run.model_calls) if run.model_calls else 0,
        "cost_per_query": total_cost / quality_requests,
        "cost_per_correct": total_cost / correct_requests if correct_requests else float("nan"),
    }


def mark(failures: list[str]) -> str:
    return "✔" if not failures else "✘ " + "; ".join(failures)


def report(model_run: Run, baseline_run: Run, ingest: dict) -> str:
    model, baseline = summarize(model_run), summarize(baseline_run)
    lines = [
        f"Repeticiones por caso: {REPETITIONS}. Precio supuesto: {PRICE_INPUT} USD/Mtok de entrada, "
        f"{PRICE_OUTPUT} USD/Mtok de salida, {CHARS_PER_TOKEN} caracteres por token.",
        "",
        "| Caso | Categoría | Descripción | Modelo | Modo | Línea base |",
        "|---|---|---|---|---|---|",
    ]
    for case in CASES:
        modes = ", ".join(sorted(model_run.modes[case.id]))
        lines.append(
            f"| {case.id} | {case.category} | {case.description} | {mark(model_run.failures[case.id])} "
            f"| {modes} | {mark(baseline_run.failures[case.id])} |"
        )
    if model_run.inconsistent or baseline_run.inconsistent:
        lines += ["", f"Resultados distintos entre repeticiones: {sorted(model_run.inconsistent | baseline_run.inconsistent)}"]

    def row(label: str, key: str, fmt: str) -> str:
        return f"| {label} | {format(model[key], fmt)} | {format(baseline[key], fmt)} |"

    lines += [
        "",
        f"| Métrica | Modelo ({settings.model_provider} {settings.model_name}".rstrip() + ") | Línea base sin modelo |",
        "|---|---|---|",
        f"| Casos correctos (12) | {model['correct_all']}/12 | {baseline['correct_all']}/12 |",
        f"| Casos de respuesta correctos | {model['correct_quality']}/{model['quality_cases']} "
        f"| {baseline['correct_quality']}/{baseline['quality_cases']} |",
        row("Latencia /query p50 (ms)", "p50_ms", ".1f"),
        row("Latencia /query p95 (ms)", "p95_ms", ".1f"),
        row("Llamada al modelo p50 (ms)", "model_p50_ms", ".2f"),
        row("Llamada al modelo p95 (ms)", "model_p95_ms", ".2f"),
        row("Llamadas al modelo por consulta", "model_calls_per_query", ".2f"),
        row("Tokens de entrada por llamada (estim.)", "tokens_in_per_call", ".0f"),
        row("Tokens de salida por llamada (estim.)", "tokens_out_per_call", ".0f"),
        row("Coste por consulta (USD, estim.)", "cost_per_query", ".7f"),
        row("Coste por respuesta correcta (USD, estim.)", "cost_per_correct", ".7f"),
        "",
        "| Ingesta | Valor |",
        "|---|---|",
        f"| Documentos (secuencial, uno a uno) | {ingest['docs']} |",
        f"| Tiempo total (s) | {ingest['seconds']:.2f} |",
        f"| Documentos por minuto | {ingest['docs_per_minute']:.0f} |",
        f"| Latencia por documento p95 (ms) | {ingest['p95_ms']:.1f} |",
        f"| Coste de extracción por documento (USD, estim.) | {ingest['cost_per_doc']:.7f} |",
    ]
    return "\n".join(lines)


def main() -> None:
    asyncio.run(ensure_database())
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    with TestClient(app) as client:
        client.portal.call(admin_execute, "TRUNCATE documents CASCADE")
        real_model = app.state.model
        for doc in load_documents():
            assert client.post("/documents", json=doc).status_code == 201

        model_run = run_suite(client, "modelo", real_model)
        # NoModel lanza ModelUnavailable al momento y sin reintentos: siempre responde la línea base.
        baseline_run = run_suite(client, "línea base", NoModel())
        ingest = measure_ingest(client, real_model)
        app.dependency_overrides.clear()

    print(report(model_run, baseline_run, ingest))


if __name__ == "__main__":
    main()
