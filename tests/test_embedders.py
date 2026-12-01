import asyncio
import math
import os
import subprocess
import sys

from app.embedders.base import EMBEDDING_DIM
from app.embedders.hashing import HashingEmbedder, tokenize

embedder = HashingEmbedder()


def _cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def test_vectors_have_expected_dimension_and_unit_norm():
    [vector] = asyncio.run(embedder.embed(["El actor Cuervo Azul usa LoboGris"]))

    assert len(vector) == EMBEDDING_DIM
    assert math.isclose(math.sqrt(sum(v * v for v in vector)), 1.0)


def test_same_text_gives_same_vector():
    assert embedder.embed_one("Zorro Plata") == embedder.embed_one("Zorro Plata")


def test_vectors_are_stable_across_processes():
    """hash() de Python cambia entre procesos; blake2b no. Sin esto, los vectores guardados no servirían tras un reinicio."""
    code = "from app.embedders.hashing import HashingEmbedder; print(HashingEmbedder().embed_one('Zorro Plata'))"
    outputs = {
        subprocess.run(
            [sys.executable, "-c", code],
            env={**os.environ, "PYTHONHASHSEED": seed},
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        for seed in ("1", "2")
    }

    assert len(outputs) == 1


def test_tokenize_ignores_case_accents_and_stopwords():
    assert tokenize("La Regulación de la UE") == tokenize("regulacion UE")


def test_related_texts_are_closer_than_unrelated():
    question = embedder.embed_one("¿Qué malware usa Cuervo Azul?")
    related = embedder.embed_one("El actor Cuervo Azul usó el malware LoboGris")
    unrelated = embedder.embed_one("Se recomienda la regla 3-2-1 para las copias de seguridad")

    assert _cosine(question, related) > _cosine(question, unrelated)


def test_text_without_useful_words_gives_zero_vector():
    assert embedder.embed_one("de la y el") == [0.0] * EMBEDDING_DIM
