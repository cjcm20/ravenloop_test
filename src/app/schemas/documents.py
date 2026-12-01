from typing import Annotated, Literal, get_args

from pydantic import BaseModel, Field, StringConstraints, field_validator

# Límite propio: el contrato no fija tamaño y un texto enorme bloquearía la ingesta.
MAX_TEXT_CHARS = 1_000_000

EntityType = Literal["ACTOR", "MALWARE", "IP", "DOMAIN", "HASH", "ORG", "LOCATION", "OTHER"]
ENTITY_TYPES: tuple[str, ...] = get_args(EntityType)


def _text(max_length: int):
    """Texto obligatorio: sin espacios al principio ni al final y con al menos un carácter."""
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=max_length)]


class DocumentIn(BaseModel):
    id: _text(256)
    title: _text(1000)
    text: _text(MAX_TEXT_CHARS)
    groups: Annotated[list[_text(100)], Field(min_length=1, description="Grupos con permiso de lectura")]

    @field_validator("groups")
    @classmethod
    def _unique_sorted(cls, groups: list[str]) -> list[str]:
        # Orden estable: el mismo conjunto de grupos produce el mismo hash de contenido.
        return sorted(set(groups))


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
