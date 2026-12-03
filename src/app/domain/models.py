"""Modelos del dominio. No dependen de HTTP ni de la base de datos: el contrato de la API está en
schemas/ y api/mappers.py traduce entre los dos; los repositorios guardan y devuelven estos tipos."""

from dataclasses import dataclass
from typing import Literal, get_args

from app.domain.errors import InvalidDocument

EntityType = Literal["ACTOR", "MALWARE", "IP", "DOMAIN", "HASH", "ORG", "LOCATION", "OTHER"]
ENTITY_TYPES: tuple[str, ...] = get_args(EntityType)

ExtractionStatus = Literal["model", "fallback"]

# Límite propio: un texto enorme bloquearía la ingesta (el contrato no fija tamaño).
MAX_TEXT_CHARS = 1_000_000


@dataclass(frozen=True)
class Document:
    """Documento válido por construcción, venga de la API o de cualquier otra entrada.

    Se normaliza al crearse: sin espacios sobrantes y con los grupos sin duplicados y ordenados,
    para que el mismo contenido dé siempre el mismo hash. Si incumple alguna regla, InvalidDocument.
    """

    id: str
    title: str
    text: str
    groups: tuple[str, ...]

    def __post_init__(self) -> None:
        id_, title, text = self.id.strip(), self.title.strip(), self.text.strip()
        groups = [group.strip() for group in self.groups]
        problems = [f"{name} vacío" for name, value in (("id", id_), ("title", title), ("text", text)) if not value]
        if len(text) > MAX_TEXT_CHARS:
            problems.append(f"text supera {MAX_TEXT_CHARS} caracteres")
        if not groups:
            problems.append("groups necesita al menos un grupo")
        elif not all(groups):
            problems.append("groups contiene un grupo vacío")
        if problems:
            raise InvalidDocument(problems)
        # Dataclass inmutable: la normalización se asigna con object.__setattr__.
        object.__setattr__(self, "id", id_)
        object.__setattr__(self, "title", title)
        object.__setattr__(self, "text", text)
        object.__setattr__(self, "groups", tuple(sorted(set(groups))))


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
