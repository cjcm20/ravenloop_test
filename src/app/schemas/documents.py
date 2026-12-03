from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

# Enum y límite escritos aquí de forma literal, sin importarlos del dominio: un cambio en el dominio no
# altera el contrato público en silencio. tests/test_contract.py los compara con openapi.yaml y el dominio.
EntityType = Literal["ACTOR", "MALWARE", "IP", "DOMAIN", "HASH", "ORG", "LOCATION", "OTHER"]

# Límite propio: el contrato no fija tamaño y un texto enorme bloquearía la ingesta (igual que el dominio).
MAX_TEXT_CHARS = 1_000_000


def _text(max_length: int):
    """Texto obligatorio: sin espacios al principio ni al final y con al menos un carácter."""
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=max_length)]


class DocumentIn(BaseModel):
    id: _text(256)
    title: _text(1000)
    text: _text(MAX_TEXT_CHARS)
    groups: Annotated[list[_text(100)], Field(min_length=1, description="Grupos con permiso de lectura")]


class Entity(BaseModel):
    text: str
    type: EntityType


class Relation(BaseModel):
    source: str
    predicate: str
    target: str


class DocumentOut(BaseModel):
    id: str
    status: Literal["ingested", "already_ingested"]
    entities: list[Entity] = []
    relations: list[Relation] = []
