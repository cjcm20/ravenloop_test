from app.domain.text import shared_words, split_sentences, tokenize


def test_tokenize_ignores_case_accents_and_stopwords():
    assert tokenize("La Regulación de la UE") == tokenize("regulacion UE")


def test_shared_words_counts_distinct_common_tokens():
    assert shared_words("¿Qué IP usa Zorro Plata?", "Zorro Plata usa la IP 198.51.100.77") == 4


def test_split_sentences_keeps_punctuation_and_drops_empty_parts():
    text = "Primera frase. ¿Segunda?  Tercera!   "

    assert split_sentences(text) == ["Primera frase.", "¿Segunda?", "Tercera!"]
