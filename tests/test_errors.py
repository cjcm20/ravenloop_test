from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy.exc import TimeoutError as PoolTimeout

from app.core.errors import register_error_handlers
from app.domain.errors import DomainError, GroupNotAuthorized, InvalidDocument


class Payload(BaseModel):
    name: str


def _app_with_error_handlers() -> TestClient:
    """App mínima sin base de datos: aísla el formato de errores del resto del servicio."""
    app = FastAPI()
    register_error_handlers(app)

    @app.post("/echo")
    async def echo(payload: Payload) -> Payload:
        return payload

    @app.get("/forbidden")
    async def forbidden():
        raise GroupNotAuthorized("admin")

    @app.get("/unmapped")
    async def unmapped():
        class NewDomainError(DomainError):
            pass

        raise NewDomainError("sin traducción a HTTP")

    @app.get("/invalid-document")
    async def invalid_document():
        raise InvalidDocument(["groups necesita al menos un grupo"])

    @app.get("/busy")
    async def busy():
        raise PoolTimeout("QueuePool limit reached")

    @app.get("/boom")
    async def boom():
        raise RuntimeError("secreto interno")

    return TestClient(app, raise_server_exceptions=False)


def test_validation_error_is_400_with_error_schema():
    response = _app_with_error_handlers().post("/echo", json={})

    assert response.status_code == 400
    assert response.json() == {"error": "invalid_request", "detail": "name: Field required"}


def test_malformed_json_is_400():
    response = _app_with_error_handlers().post(
        "/echo", content="{no es json", headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"


def test_domain_error_is_translated_to_its_status_and_code():
    response = _app_with_error_handlers().get("/forbidden")

    assert response.status_code == 403
    assert response.json() == {"error": "group_not_authorized", "detail": "Grupo no autorizado: admin"}


def test_invalid_document_is_400_invalid_request():
    response = _app_with_error_handlers().get("/invalid-document")

    assert response.status_code == 400
    assert response.json() == {"error": "invalid_request", "detail": "Documento inválido: groups necesita al menos un grupo"}


def test_domain_error_without_translation_is_500():
    response = _app_with_error_handlers().get("/unmapped")

    assert response.status_code == 500
    assert response.json() == {"error": "internal_error"}


def test_exhausted_pool_is_503_database_busy():
    response = _app_with_error_handlers().get("/busy")

    assert response.status_code == 503
    assert response.json()["error"] == "database_busy"


def test_unexpected_error_does_not_leak_internals():
    response = _app_with_error_handlers().get("/boom")

    assert response.status_code == 500
    assert response.json() == {"error": "internal_error"}


def test_unknown_route_uses_error_schema(client):
    response = client.get("/no-existe")

    assert response.status_code == 404
    assert response.json() == {"error": "not_found", "detail": "Not Found"}


def test_wrong_method_uses_error_schema(client):
    response = client.post("/health")

    assert response.status_code == 405
    assert response.json()["error"] == "method_not_allowed"
