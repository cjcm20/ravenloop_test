"""Modelos del dominio. No dependen de HTTP ni de la base de datos: el contrato de la API está en
schemas/ y api/mappers.py traduce entre los dos; los repositorios guardan y devuelven estos tipos."""

from dataclasses import dataclass
from typing import Literal, get_args

EntityType = Literal["ACTOR", "MALWARE", "IP", "DOMAIN", "HASH", "ORG", "LOCATION", "OTHER"]
ENTITY_TYPES: tuple[str, ...] = get_args(EntityType)

ExtractionStatus = Literal["model", "fallback"]


@dataclass(frozen=True)
class Document:
    id: str
    title: str
    text: str
    groups: tuple[str, ...]  # sin duplicados y ordenados: el mismo conjunto da el mismo hash


@dataclass(frozen=True)
class Entity:
    text: str
    type: EntityType


@dataclass(frozen=True)
class Relation:
    source: str
    predicate: str
    target: str


@dataclass(frozen=True)
class IngestResult:
    document_id: str
    created: bool  # False: el id ya existía y se devuelve lo guardado
    entities: tuple[Entity, ...]
    relations: tuple[Relation, ...]


@dataclass(frozen=True)
class Chunk:
    """Fragmento devuelto por la búsqueda, con su puntuación de relevancia."""

    doc_id: str
    position: int  # 0 es el título del documento
    text: str
    score: float


@dataclass(frozen=True)
class Question:
    user: str
    group: str
    text: str


@dataclass(frozen=True)
class Source:
    doc_id: str
    snippet: str


@dataclass(frozen=True)
class Answer:
    text: str
    sources: tuple[Source, ...]
    no_support: bool
