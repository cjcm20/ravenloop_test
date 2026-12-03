"""El documento protege sus propias reglas, venga de la API o de cualquier otra entrada."""

import pytest

from app.domain.errors import InvalidDocument
from app.domain.models import MAX_TEXT_CHARS, Document
from app.main import app
from app.services.ingest import content_hash, ingest_document


def test_groups_are_deduplicated_and_sorted():
    doc = Document("D1", "Título", "Texto.", ("soc", "externo", "soc"))

    assert doc.groups == ("externo", "soc")


def test_same_content_gives_same_hash_whatever_the_group_order():
    assert content_hash(Document("D1", "T", "X.", ("soc", "externo"))) == content_hash(
        Document("D1", "T", "X.", ("externo", "soc"))
    )


def test_surrounding_whitespace_is_removed():
    doc = Document("  D1 ", " Título ", " Texto. ", (" soc ",))

    assert (doc.id, doc.title, doc.text, doc.groups) == ("D1", "Título", "Texto.", ("soc",))


@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        (("", "T", "X.", ("soc",)), "id"),
        (("D1", "   ", "X.", ("soc",)), "title"),
        (("D1", "T", "", ("soc",)), "text"),
        (("D1", "T", "X.", ()), "groups"),
        (("D1", "T", "X.", ("soc", "  ")), "groups"),
        (("D1", "T", "x" * (MAX_TEXT_CHARS + 1), ("soc",)), "text"),
    ],
    ids=["sin-id", "titulo-en-blanco", "sin-texto", "sin-grupos", "grupo-en-blanco", "texto-demasiado-largo"],
)
def test_invalid_document_is_rejected(fields, reason):
    with pytest.raises(InvalidDocument, match=reason):
        Document(*fields)


def test_ingestion_outside_the_api_with_duplicate_groups_works(client, db):
    """Antes, un Document con grupos repetidos (p. ej. desde un worker de cola) daba un 500 por clave duplicada."""
    doc = Document("FUERA-API", "Título", "Texto de prueba.", ("soc", "soc"))
    state = app.state

    result = client.portal.call(ingest_document, state.documents, state.model, state.embedder, doc)

    assert result.created
    assert [row["group_name"] for row in db("SELECT group_name FROM document_groups WHERE doc_id = 'FUERA-API'")] == ["soc"]
