import re

# Una frase muy larga se corta para que el fragmento citado siga siendo legible.
MAX_CHUNK_CHARS = 800

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def split_sentences(text: str) -> list[str]:
    return [sentence.strip() for sentence in _SENTENCE_END.split(text) if sentence.strip()]


def _split_long(sentence: str) -> list[str]:
    if len(sentence) <= MAX_CHUNK_CHARS:
        return [sentence]
    parts, current = [], ""
    for word in sentence.split():
        if current and len(current) + 1 + len(word) > MAX_CHUNK_CHARS:
            parts.append(current)
            current = word
        else:
            current = f"{current} {word}" if current else word
    return parts + [current] if current else parts


def build_chunks(title: str, text: str) -> list[str]:
    """Fragmentos indexados: el título (posición 0) y después cada frase del texto.

    Fragmentos del tamaño de una frase hacen que el `snippet` citado sea exactamente lo que
    respalda la respuesta. El título se indexa porque suele nombrar el tema del documento.
    """
    chunks = [title]
    for sentence in split_sentences(text):
        chunks.extend(_split_long(sentence))
    return chunks
