"""Validación de la extracción del modelo y extracción de respaldo con expresiones regulares."""

import ipaddress
import re

from app.schemas.documents import ENTITY_TYPES, Entity, Relation


class InvalidModelOutput(Exception):
    """La respuesta del modelo no tiene la forma {"entities": [...], "relations": [...]}."""


def validate_extraction(raw: object, text: str) -> tuple[list[Entity], list[Relation]]:
    """Convierte la salida del modelo, sea cual sea el proveedor, en entidades y relaciones válidas.

    - Forma general incorrecta → InvalidModelOutput (el llamador usa el respaldo).
    - Elementos mal formados → se descartan uno a uno.
    - Tipo de entidad desconocido → OTHER.
    - Entidades y extremos de relaciones que no aparecen en el texto → se descartan: así
      ninguna entidad inventada por el modelo queda asociada al documento.
    """
    if not isinstance(raw, dict):
        raise InvalidModelOutput(f"Se esperaba un objeto, llegó {type(raw).__name__}")
    raw_entities = raw.get("entities", [])
    raw_relations = raw.get("relations", [])
    if not isinstance(raw_entities, list) or not isinstance(raw_relations, list):
        raise InvalidModelOutput("entities y relations deben ser listas")

    haystack = text.casefold()

    def in_text(value: object) -> str | None:
        if isinstance(value, str) and value.strip() and value.strip().casefold() in haystack:
            return value.strip()
        return None

    entities: dict[tuple[str, str], Entity] = {}
    for item in raw_entities:
        if not isinstance(item, dict) or (value := in_text(item.get("text"))) is None:
            continue
        kind = item.get("type")
        kind = kind.strip().upper() if isinstance(kind, str) else ""
        if kind not in ENTITY_TYPES:
            kind = "OTHER"
        entities.setdefault((value, kind), Entity(text=value, type=kind))

    relations: dict[tuple[str, str, str], Relation] = {}
    for item in raw_relations:
        if not isinstance(item, dict):
            continue
        source, target = in_text(item.get("source")), in_text(item.get("target"))
        predicate = item.get("predicate")
        if source is None or target is None or not isinstance(predicate, str) or not predicate.strip():
            continue
        key = (source, predicate.strip(), target)
        relations.setdefault(key, Relation(source=source, predicate=key[1], target=target))

    return list(entities.values()), list(relations.values())


def sorted_extraction(entities: list[Entity], relations: list[Relation]) -> tuple[list[Entity], list[Relation]]:
    """Orden único para todas las respuestas (201 y 409), independiente de la collation de la base."""
    return (
        sorted(entities, key=lambda e: (e.text, e.type)),
        sorted(relations, key=lambda r: (r.source, r.predicate, r.target)),
    )


_IPV4 = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
# SHA-256, SHA-1 y MD5, de mayor a menor longitud.
_HASH = re.compile(r"\b(?:[a-fA-F0-9]{64}|[a-fA-F0-9]{40}|[a-fA-F0-9]{32})\b")
_DOMAIN = re.compile(r"\b(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}\b", re.IGNORECASE)


def regex_extract(text: str) -> list[Entity]:
    """Respaldo sin modelo: solo indicadores con forma reconocible (IP, hash, dominio).

    No detecta actores, malware ni organizaciones: eso requiere un modelo. Sin relaciones.
    """
    entities: dict[tuple[str, str], Entity] = {}

    def add(value: str, kind: str) -> None:
        entities.setdefault((value, kind), Entity(text=value, type=kind))

    for match in _IPV4.findall(text):
        try:
            ipaddress.IPv4Address(match)
        except ValueError:
            continue  # 999.1.1.1 tiene forma de IP pero no lo es
        add(match, "IP")
    for match in _HASH.findall(text):
        add(match.lower(), "HASH")
    for match in _DOMAIN.findall(text):
        if not _IPV4.fullmatch(match):
            add(match.lower(), "DOMAIN")
    return list(entities.values())
