"""Tratamiento de texto compartido por el embedder, la fragmentación, la línea base y la consulta."""

import re
import unicodedata

# Palabras vacías frecuentes en español: no aportan significado y solo añaden ruido.
STOPWORDS = frozenset(
    "el la los las un una unos unas de del al a en y o u que se su sus por para con sin "
    "es son fue ser ha han lo le les como mas pero sobre entre desde hasta este esta estos "
    "estas ese esa cual quien donde cuando".split()
)

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def tokenize(text: str) -> list[str]:
    """Minúsculas, sin tildes y sin palabras vacías: "Regulación" y "regulacion" son el mismo token."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    without_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return [word for word in re.findall(r"\w+", without_accents) if word not in STOPWORDS]


def shared_words(a: str, b: str) -> int:
    return len(set(tokenize(a)) & set(tokenize(b)))


def split_sentences(text: str) -> list[str]:
    return [sentence.strip() for sentence in _SENTENCE_END.split(text) if sentence.strip()]
