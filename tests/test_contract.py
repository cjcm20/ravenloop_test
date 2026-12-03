"""El contrato que sirve la API (schemas/) coincide con openapi.yaml, y el dominio con el contrato.

schemas/ escribe sus enums y límites de forma literal, sin importarlos del dominio: así, un cambio en
el dominio no altera el contrato público en silencio, sino que hace fallar estos tests hasta que alguien
decide de forma explícita si el contrato cambia.
"""

import re
from pathlib import Path

import pytest

from app.domain import models as domain
from app.schemas import documents, health, query

CONTRACT = Path(__file__).resolve().parent.parent / "openapi.yaml"

_SCHEMA_NAME = re.compile(r"^    (\w+):\s*$")
_ENUM = re.compile(r"^\s+(\w+): \{type: string, enum: \[(.*)\]\}")
_MAX_LENGTH = re.compile(r"^\s+(\w+): \{type: string, maxLength: (\d+)\}")


def contract_constraints() -> dict[tuple[str, str], object]:
    """{(esquema, campo): enum o maxLength} de components/schemas en openapi.yaml."""
    found, current = {}, None
    in_schemas = False
    for line in CONTRACT.read_text(encoding="utf-8").splitlines():
        if line.strip() == "schemas:":
            in_schemas = True
            continue
        if not in_schemas:
            continue
        if match := _SCHEMA_NAME.match(line):
            current = match.group(1)
        elif match := _ENUM.match(line):
            found[(current, match.group(1))] = [value.strip() for value in match.group(2).split(",")]
        elif match := _MAX_LENGTH.match(line):
            found[(current, match.group(1))] = int(match.group(2))
    return found


SERVED_ENUMS = {
    ("Entity", "type"): documents.Entity,
    ("DocumentOut", "status"): documents.DocumentOut,
    ("Health", "status"): health.Health,
    ("Health", "model"): health.Health,
}


def test_contract_file_is_parsed():
    # Si openapi.yaml cambia de formato, este test avisa en lugar de comparar contra nada.
    assert set(SERVED_ENUMS) | {("QueryIn", "question")} <= set(contract_constraints())


@pytest.mark.parametrize("key", sorted(SERVED_ENUMS), ids=lambda key: ".".join(key))
def test_served_enums_match_the_contract(key):
    schema, field = key
    served = SERVED_ENUMS[key].model_json_schema()["properties"][field]["enum"]

    assert served == contract_constraints()[key]


def test_question_max_length_matches_the_contract():
    served = query.QueryIn.model_json_schema()["properties"]["question"]["maxLength"]

    assert served == contract_constraints()[("QueryIn", "question")]


def test_domain_entity_types_match_the_contract():
    # Un tipo nuevo en el dominio es un cambio de contrato: hay que añadirlo también en schemas/
    # y en openapi.yaml, de forma explícita.
    assert list(domain.ENTITY_TYPES) == contract_constraints()[("Entity", "type")]


def test_text_limit_is_the_same_in_contract_and_domain():
    # Límite propio (openapi.yaml no lo fija): la API y el dominio deben rechazar a partir del mismo tamaño.
    assert documents.MAX_TEXT_CHARS == domain.MAX_TEXT_CHARS
