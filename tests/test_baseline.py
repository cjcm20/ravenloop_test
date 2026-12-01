from app.repositories.search import Chunk
from app.services.baseline import extractive_answer


def chunk(doc_id: str, position: int, text: str) -> Chunk:
    return Chunk(doc_id=doc_id, position=position, text=text, score=0.0)


def test_picks_sentence_with_most_shared_words():
    chunks = [
        chunk("D01", 1, "El actor Cuervo Azul lanzó una campaña de phishing."),
        chunk("D02", 1, "LoboGris es un troyano que se comunica con 203.0.113.45."),
    ]

    found = extractive_answer("¿Con qué IP se comunica el troyano LoboGris?", chunks)

    assert found is not None
    assert found.doc_id == "D02"


def test_titles_are_never_answers():
    chunks = [chunk("D07", 0, "Análisis del actor Zorro Plata")]

    assert extractive_answer("Análisis del actor Zorro Plata", chunks) is None


def test_requires_two_shared_words():
    chunks = [chunk("D06", 1, "No se atribuyen a ningún actor concreto.")]

    assert extractive_answer("¿Qué actor es?", chunks) is None
