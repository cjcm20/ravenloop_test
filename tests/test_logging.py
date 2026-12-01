import json
import logging

from app.core.logging import JsonFormatter, request_id_var


def test_response_carries_generated_request_id(client):
    response = client.get("/health")

    assert len(response.headers["X-Request-ID"]) == 32


def test_valid_client_request_id_is_kept(client):
    response = client.get("/health", headers={"X-Request-ID": "trace-123"})

    assert response.headers["X-Request-ID"] == "trace-123"


def test_unsafe_client_request_id_is_replaced(client):
    response = client.get("/health", headers={"X-Request-ID": 'x" , "level": "falso'})

    assert response.headers["X-Request-ID"] != 'x" , "level": "falso'
    assert len(response.headers["X-Request-ID"]) == 32


def test_formatter_writes_one_json_line_with_context_and_extra_fields():
    record = logging.makeLogRecord(
        {"name": "app.test", "levelname": "INFO", "msg": "Consulta %s", "args": ("respondida",), "doc_ids": ["D12"]}
    )
    token = request_id_var.set("abc")
    try:
        line = JsonFormatter().format(record)
    finally:
        request_id_var.reset(token)

    entry = json.loads(line)
    assert "\n" not in line
    assert entry["message"] == "Consulta respondida"
    assert entry["request_id"] == "abc"
    assert entry["doc_ids"] == ["D12"]
