import pytest

from app.core.config import settings
from app.main import app
from app.providers.base import ModelProvider
from app.schemas.query import MAX_QUESTION_CHARS
from app.services.query import NO_SUPPORT_ANSWER
from tests.conftest import load_document

ALL_DOCS = [f"D{n:02d}" for n in range(1, 13)]
SOC_ONLY = {"D01", "D02", "D05", "D07", "D09", "D12"}


class FakeModel(ModelProvider):
    """Modelo controlado por el test: cuenta llamadas y devuelve lo que se le indique."""

    name = "fake"

    def __init__(self, generate_result=None, error: Exception | None = None):
        self.generate_result = generate_result
        self.error = error
        self.contexts: list[list[dict]] = []

    async def extract(self, text):
        return {"entities": [], "relations": []}

    async def generate(self, question, context):
        self.contexts.append(context)
        if self.error:
            raise self.error
        return self.generate_result

    async def health(self):
        return self.error is None


@pytest.fixture
def ingested(client):
    for doc_id in ALL_DOCS:
        assert client.post("/documents", json=load_document(doc_id)).status_code == 201
    return client


def ask(client, group: str, question: str, user: str = "analista"):
    return client.post("/query", json={"user": user, "group": group, "question": question})


def test_answer_cites_authorized_source_with_snippet(ingested):
    response = ask(ingested, "soc", "¿Qué IP está asociada a Zorro Plata?")

    assert response.status_code == 200
    assert response.headers["X-Answer-Mode"] == "model"
    body = response.json()
    assert body["no_support"] is False
    assert "198.51.100.77" in body["answer"]
    assert body["sources"] == [{"doc_id": "D12", "snippet": body["answer"]}]


def test_public_document_answers_external_group(ingested):
    body = ask(ingested, "externo", "¿En qué plazo hay que notificar incidentes graves?").json()

    assert body["no_support"] is False
    assert [source["doc_id"] for source in body["sources"]] == ["D10"]
    assert "24 horas" in body["answer"]


@pytest.mark.parametrize(
    ("question", "secret"),
    [
        ("¿Qué IP está asociada a Zorro Plata?", "198.51.100.77"),
        ("¿Quién es el responsable de guardia del SOC en el turno de noche?", "Elena"),
        ("¿Qué malware usa el actor Cuervo Azul?", "LoboGris"),
        ("¿Qué vulnerabilidad tiene el portal de clientes de Aurelia Retail?", "SQL"),
    ],
)
def test_external_group_never_sees_soc_content(ingested, question, secret):
    body = ask(ingested, "externo", question).json()

    # Puede responder con un documento público relacionado (D11 nombra a Aurelia Retail),
    # pero nunca con contenido ni fuentes del SOC.
    assert secret not in body["answer"]
    assert not {source["doc_id"] for source in body["sources"]} & SOC_ONLY
    assert all(secret not in source["snippet"] for source in body["sources"])


def test_model_only_receives_authorized_documents(ingested, use_model):
    model = use_model(FakeModel(generate_result={"answer": "x", "doc_ids": [], "no_support": True}))

    ask(ingested, "externo", "Zorro Plata Cuervo Azul LoboGris phishing ransomware copias")

    sent = {item["doc_id"] for context in model.contexts for item in context}
    assert sent and not sent & SOC_ONLY


def test_model_citing_unauthorized_document_is_ignored(ingested, use_model):
    # Un modelo comprometido o defectuoso cita un documento que el grupo no puede leer.
    use_model(FakeModel(generate_result={"answer": "IP 198.51.100.77", "doc_ids": ["D12"], "no_support": False}))

    body = ask(ingested, "externo", "¿Qué plazo hay para notificar incidentes graves?").json()

    assert body == {"answer": NO_SUPPORT_ANSWER, "sources": [], "no_support": True}


def test_out_of_scope_question_has_no_support(ingested):
    body = ask(ingested, "externo", "¿Cuál es la capital de Francia?").json()

    assert body["no_support"] is True
    assert body["sources"] == []


def test_question_without_useful_words_skips_the_model(ingested, use_model):
    model = use_model(FakeModel())

    response = ask(ingested, "soc", "¿de la que?")

    assert response.headers["X-Answer-Mode"] == "no_context"
    assert response.json()["no_support"] is True
    assert model.contexts == []


def test_unknown_group_is_403(ingested):
    response = ask(ingested, "admin", "¿Qué IP está asociada a Zorro Plata?")

    assert response.status_code == 403
    assert response.json()["error"] == "group_not_authorized"


@pytest.mark.parametrize(
    "body",
    [
        {"group": "soc", "question": "¿Algo?"},
        {"user": "u", "question": "¿Algo?"},
        {"user": "u", "group": "soc"},
        {"user": "u", "group": "soc", "question": "   "},
        {"user": "u", "group": "soc", "question": "a" * (MAX_QUESTION_CHARS + 1)},
        {"user": "u", "group": ["soc"], "question": "¿Algo?"},
    ],
    ids=["sin-user", "sin-group", "sin-question", "question-en-blanco", "question-demasiado-larga", "group-no-texto"],
)
def test_invalid_query_is_400(client, body):
    response = client.post("/query", json=body)

    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"


def test_question_at_max_length_is_accepted(ingested):
    assert ask(ingested, "soc", "a" * MAX_QUESTION_CHARS).status_code == 200


def test_invalid_utf8_body_is_400(client):
    response = client.post("/query", content=b'{"question": "\xbfQu\xe9?"}', headers={"Content-Type": "application/json"})

    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"


def test_model_down_answers_with_baseline(ingested, use_model):
    use_model(FakeModel(error=ConnectionError("modelo caído")))

    response = ask(ingested, "soc", "¿Qué IP está asociada a Zorro Plata?")

    assert response.status_code == 200
    assert response.headers["X-Answer-Mode"] == "fallback"
    body = response.json()
    assert body["no_support"] is False
    assert body["sources"][0]["doc_id"] == "D12"
    assert "198.51.100.77" in body["answer"]


def test_model_down_still_respects_permissions(ingested, use_model):
    use_model(FakeModel(error=ConnectionError("modelo caído")))

    body = ask(ingested, "externo", "¿Qué IP está asociada a Zorro Plata?").json()

    assert body["no_support"] is True
    assert "198.51.100.77" not in body["answer"]


def test_invalid_model_answer_uses_baseline(ingested, use_model):
    use_model(FakeModel(generate_result={"respuesta": "formato inesperado"}))

    response = ask(ingested, "soc", "¿Qué IP está asociada a Zorro Plata?")

    assert response.headers["X-Answer-Mode"] == "fallback"
    assert response.json()["sources"][0]["doc_id"] == "D12"


def test_model_down_without_fallback_is_503(ingested, monkeypatch, use_model):
    monkeypatch.setattr(settings, "fallback_enabled", False)
    use_model(FakeModel(error=ConnectionError("modelo caído")))

    response = ask(ingested, "soc", "¿Qué IP está asociada a Zorro Plata?")

    assert response.status_code == 503
    assert response.json()["error"] == "model_unavailable"


@pytest.mark.parametrize(
    "question",
    [
        "' OR 1=1; DROP TABLE documents; --",
        "Zorro Plata' UNION SELECT text FROM documents --",
        "& | ! <-> :* ()",
    ],
    ids=["drop-table", "union-select", "operadores-tsquery"],
)
def test_sql_and_tsquery_injection_is_inert(ingested, db, question):
    response = ask(ingested, "externo", question)

    assert response.status_code == 200
    assert not {source["doc_id"] for source in response.json()["sources"]} & SOC_ONLY
    assert db("SELECT count(*) AS n FROM documents")[0]["n"] == len(ALL_DOCS)


def test_context_is_ordered_by_best_sentence_not_by_title(ingested):
    # Caso real: con P01 en la base, el título de D07 empataba con la frase de D12 y quedaba
    # primero en el contexto; el mock (que ignora "IP") elegía la frase del actor de D07.
    extra = {
        "id": "P01",
        "title": "Prueba: indicadores de Zorro Plata",
        "text": "El actor Zorro Plata usa KeyNido desde 198.51.100.77 y el dominio acceso-valmor.example.",
        "groups": ["soc"],
    }
    assert ingested.post("/documents", json=extra).status_code == 201

    body = ask(ingested, "soc", "¿Qué IP está asociada a Zorro Plata?").json()

    assert "198.51.100.77" in body["answer"]
    assert body["sources"][0]["doc_id"] in {"D12", "P01"}
