from typing import Annotated

from pydantic import BaseModel, StringConstraints

MAX_QUESTION_CHARS = 4000


def _text(max_length: int):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=max_length)]


class QueryIn(BaseModel):
    user: _text(256)
    group: _text(100)
    question: _text(MAX_QUESTION_CHARS)


class Source(BaseModel):
    doc_id: str
    snippet: str


class QueryOut(BaseModel):
    answer: str
    sources: list[Source]
    no_support: bool
