import asyncio

import pytest

from app.main import app
from app.providers.base import ModelProvider
from app.domain.models import Document
from app.services.ingest import ingest_document
from tests.conftest import load_document


class FailingModel(ModelProvider):
    name = "failing"

    def __init__(self):
        self.calls = 0

    async def extract(self, text):
        self.calls += 1
        raise ConnectionError("modelo caído")

    async def generate(self, question, context):
        raise ConnectionError("modelo caído")

    async def health(self):
        return False


class InventingModel(FailingModel):
    """Devuelve tipos desconocidos, entidades que no están en el texto y elementos mal formados."""

    async def extract(self, text):
        return {
            "entities": [
                {"text": "Cuervo Azul", "type": "actor"},
                {"text": "Nordis Corp", "type": "EMPRESA"},
                {"text": "Lazarus", "type": "ACTOR"},
                {"text": 42, "type": "IP"},
                "basura",
            ],
            "relations": [
                {"source": "Cuervo Azul", "predicate": "uses", "target": "LoboGris"},
                {"source": "Cuervo Azul", "predicate": "uses", "target": "Lazarus"},
                {"source": "Cuervo Azul", "target": "LoboGris"},
            ],
        }


def test_ingest_returns_201_with_validated_entities(client, db):
    response = client.post("/documents", json=load_document("D01"))

    assert response.status_code == 201
    body = response.json()
    assert body["id"] == "D01"
    assert body["status"] == "ingested"
    entities = {(e["text"], e["type"]) for e in body["entities"]}
    assert {("Cuervo Azul", "ACTOR"), ("LoboGris", "MALWARE"), ("203.0.113.45", "IP"),
            ("facturas-nordis.example", "DOMAIN")} <= entities
    assert {"source": "Cuervo Azul", "predicate": "uses", "target": "LoboGris"} in body["relations"]

    [document] = db("SELECT extraction_status FROM documents WHERE id = 'D01'")
    assert document["extraction_status"] == "model"
    groups = db("SELECT group_name FROM document_groups WHERE doc_id = 'D01'")
    assert [row["group_name"] for row in groups] == ["soc"]


def test_ingest_stores_title_and_sentences_as_chunks(client, db):
    client.post("/documents", json=load_document("D01"))

    chunks = db("SELECT position, text, embedder FROM chunks WHERE doc_id = 'D01' ORDER BY position")
    assert chunks[0]["text"] == "Informe de actividad del actor Cuervo Azul"
    assert len(chunks) == 4  # título + 3 frases
    assert {row["embedder"] for row in chunks} == {"hashing"}


def test_repeated_ingest_returns_409_without_duplicates(client, db):
    first = client.post("/documents", json=load_document("D01"))
    second = client.post("/documents", json=load_document("D01"))

    assert second.status_code == 409
    assert second.json()["status"] == "already_ingested"
    # Mismo contenido y mismo orden que el 201.
    assert second.json()["entities"] == first.json()["entities"]
    assert second.json()["relations"] == first.json()["relations"]
    assert db("SELECT count(*) AS n FROM chunks WHERE doc_id = 'D01'")[0]["n"] == 4


def test_same_id_with_other_content_keeps_first_version(client, db):
    client.post("/documents", json=load_document("D01"))
    changed = {**load_document("D01"), "text": "Texto distinto", "groups": ["soc", "externo"]}

    response = client.post("/documents", json=changed)

    assert response.status_code == 409
    [document] = db("SELECT text FROM documents WHERE id = 'D01'")
    assert document["text"] == load_document("D01")["text"]
    assert len(db("SELECT 1 FROM document_groups WHERE doc_id = 'D01'")) == 1


def test_retry_does_not_call_the_model_again(client, use_model):
    client.post("/documents", json=load_document("D01"))
    model = use_model(FailingModel())

    response = client.post("/documents", json=load_document("D01"))

    assert response.status_code == 409
    assert model.calls == 0


def test_concurrent_requests_with_same_id_create_one_document(client, db):
    raw = load_document("D02")
    doc = Document(raw["id"], raw["title"], raw["text"], tuple(sorted(raw["groups"])))
    state = app.state

    async def two_at_once():
        return await asyncio.gather(
            ingest_document(state.documents, state.model, state.embedder, doc),
            ingest_document(state.documents, state.model, state.embedder, doc),
        )

    results = client.portal.call(two_at_once)

    assert sorted(result.created for result in results) == [False, True]
    assert db("SELECT count(*) AS n FROM documents WHERE id = 'D02'")[0]["n"] == 1
    assert db("SELECT count(*) AS n FROM chunks WHERE doc_id = 'D02'")[0]["n"] == 4


def test_unknown_group_is_400_and_stores_nothing(client, db):
    response = client.post("/documents", json={**load_document("D01"), "groups": ["soc", "admin"]})

    assert response.status_code == 400
    assert response.json() == {"error": "unknown_group", "detail": "Grupos desconocidos: admin"}
    assert db("SELECT 1 FROM documents") == []


@pytest.mark.parametrize(
    "change",
    [
        {"id": None},
        {"title": ""},
        {"text": "   "},
        {"groups": []},
        {"groups": "soc"},
        {"id": 123},
    ],
    ids=["sin-id", "titulo-vacio", "texto-en-blanco", "sin-grupos", "grupos-no-lista", "id-no-texto"],
)
def test_invalid_document_is_400(client, db, change):
    doc = {**load_document("D01"), **change}
    doc = {key: value for key, value in doc.items() if value is not None}

    response = client.post("/documents", json=doc)

    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"
    assert db("SELECT 1 FROM documents") == []


def test_model_down_falls_back_to_regex(client, db, use_model):
    model = use_model(FailingModel())

    response = client.post("/documents", json=load_document("D01"))

    assert response.status_code == 201
    entities = {(e["text"], e["type"]) for e in response.json()["entities"]}
    assert entities == {("203.0.113.45", "IP"), ("facturas-nordis.example", "DOMAIN")}
    assert model.calls == 2  # primer intento + 1 reintento
    [document] = db("SELECT extraction_status FROM documents WHERE id = 'D01'")
    assert document["extraction_status"] == "fallback"


def test_model_output_is_validated(client, use_model):
    use_model(InventingModel())

    response = client.post("/documents", json=load_document("D01"))

    body = response.json()
    assert {(e["text"], e["type"]) for e in body["entities"]} == {("Cuervo Azul", "ACTOR"), ("Nordis Corp", "OTHER")}
    assert body["relations"] == [{"source": "Cuervo Azul", "predicate": "uses", "target": "LoboGris"}]


def test_ids_with_sql_characters_are_stored_literally(client, db):
    doc = {**load_document("D03"), "id": "x'); DROP TABLE documents; --"}

    assert client.post("/documents", json=doc).status_code == 201
    assert [row["id"] for row in db("SELECT id FROM documents")] == [doc["id"]]
