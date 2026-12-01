import pytest

from app.services.chunking import MAX_CHUNK_CHARS, build_chunks
from app.services.extraction import InvalidModelOutput, regex_extract, validate_extraction


@pytest.mark.parametrize("raw", [None, "texto", [], {"entities": "no-lista"}, {"relations": {}}])
def test_wrong_shape_is_rejected(raw):
    with pytest.raises(InvalidModelOutput):
        validate_extraction(raw, "texto")


def test_missing_keys_mean_nothing_extracted():
    assert validate_extraction({}, "texto") == ([], [])


def test_duplicates_are_removed():
    raw = {"entities": [{"text": "LoboGris", "type": "MALWARE"}] * 2}

    entities, _ = validate_extraction(raw, "LoboGris persiste")

    assert len(entities) == 1


def test_regex_fallback_finds_indicators_only():
    text = (
        "Cuervo Azul usa 203.0.113.45 y acceso-valmor.example. "
        "Hash AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA. Versión 999.1.1.1."
    )

    entities = {(e.text, e.type) for e in regex_extract(text)}

    assert entities == {
        ("203.0.113.45", "IP"),
        ("acceso-valmor.example", "DOMAIN"),
        ("a" * 64, "HASH"),
    }


def test_long_sentences_are_split():
    long_sentence = " ".join(["palabra"] * 300) + "."

    chunks = build_chunks("Título", long_sentence)

    assert chunks[0] == "Título"
    assert len(chunks) > 2
    assert all(len(chunk) <= MAX_CHUNK_CHARS for chunk in chunks)
