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
