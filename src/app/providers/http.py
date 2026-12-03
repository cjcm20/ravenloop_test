import httpx

from app.domain.ports import ModelProvider, ModelUnavailable
from app.providers.http_errors import http_error


class HttpProvider(ModelProvider):
    """Cualquier servicio con el contrato HTTP del mock: /v1/extract, /v1/generate y /v1/health."""

    name = "http"

    def __init__(self, base_url: str, timeout_s: float) -> None:
        self._client = httpx.AsyncClient(base_url=base_url, timeout=timeout_s)

    async def _post(self, path: str, payload: dict) -> dict:
        try:
            response = await self._client.post(path, json=payload)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as exc:
            raise http_error(path, exc) from exc
        except ValueError as exc:
            raise ModelUnavailable(f"{path}: respuesta no JSON: {exc}") from exc

    async def extract(self, text: str) -> dict:
        return await self._post("/v1/extract", {"text": text})

    async def generate(self, question: str, context: list[dict]) -> dict:
        return await self._post("/v1/generate", {"question": question, "context": context})

    async def health(self) -> bool:
        try:
            response = await self._client.get("/v1/health")
            return response.status_code == 200 and response.json().get("ok") is True
        except (httpx.HTTPError, ValueError):
            return False

    async def close(self) -> None:
        await self._client.aclose()
