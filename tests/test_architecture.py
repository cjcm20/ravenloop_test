"""Reglas de dependencia entre capas, comprobadas leyendo los imports (sin ejecutar el código).

domain/        no depende de ninguna otra capa ni de frameworks.
services/      no conoce HTTP ni la base de datos: usa el dominio y los repositorios.
repositories/  no conoce HTTP: guarda y devuelve modelos de dominio.
"""

import ast
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent.parent / "src" / "app"

FORBIDDEN = {
    "domain": [
        "app.api", "app.core", "app.schemas", "app.services", "app.repositories", "app.providers", "app.embedders",
        "fastapi", "starlette", "pydantic", "sqlalchemy", "asyncpg", "httpx",
    ],
    "services": [
        "app.api", "app.schemas", "app.core.dependencies", "app.core.errors", "app.repositories.db",
        "app.repositories.tables", "fastapi", "starlette", "sqlalchemy", "asyncpg",
    ],
    "repositories": ["app.api", "app.schemas", "app.services", "fastapi", "starlette"],
}


def imported_modules(path: Path) -> set[str]:
    modules = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def violations(layer: str) -> list[str]:
    found = []
    for path in sorted((APP / layer).rglob("*.py")):
        for module in imported_modules(path):
            for forbidden in FORBIDDEN[layer]:
                if module == forbidden or module.startswith(forbidden + "."):
                    found.append(f"{path.relative_to(APP).as_posix()} importa {module}")
    return found


@pytest.mark.parametrize("layer", sorted(FORBIDDEN))
def test_layer_does_not_import_forbidden_modules(layer):
    assert violations(layer) == []


def test_the_check_detects_a_violation(tmp_path, monkeypatch):
    """El test anterior no es trivial: un import prohibido se detecta."""
    (tmp_path / "domain").mkdir()
    (tmp_path / "domain" / "bad.py").write_text("from app.schemas.query import QueryIn\n", encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "APP", tmp_path)

    assert violations("domain") == ["domain/bad.py importa app.schemas.query"]
