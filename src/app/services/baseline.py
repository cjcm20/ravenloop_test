"""Línea base extractiva sin modelo de lenguaje.

Se usa como respaldo cuando el modelo falla y como referencia en la evaluación: elige la frase
autorizada que comparte más palabras con la pregunta y la devuelve literal, con su fuente.
Nunca redacta texto nuevo, así que no puede inventar.
"""

from dataclasses import dataclass

from app.embedders.hashing import tokenize
from app.repositories.search import Chunk

# Mismo umbral que el mock: con menos de dos palabras en común no se considera respaldo.
MIN_SHARED_WORDS = 2


@dataclass(frozen=True)
class ExtractiveAnswer:
    doc_id: str
    sentence: str


def shared_words(a: str, b: str) -> int:
    return len(set(tokenize(a)) & set(tokenize(b)))


def extractive_answer(question: str, chunks: list[Chunk]) -> ExtractiveAnswer | None:
    """La frase con más palabras en común con la pregunta; a igualdad, la mejor posicionada en la búsqueda."""
    best, best_score = None, 0
    for chunk in chunks:
        if chunk.position == 0:
            continue  # el título ayuda a encontrar el documento, pero no es una respuesta
        score = shared_words(question, chunk.text)
        if score > best_score:
            best, best_score = chunk, score
    if best is None or best_score < MIN_SHARED_WORDS:
        return None
    return ExtractiveAnswer(doc_id=best.doc_id, sentence=best.text)
