"""Adaptador para cualquier API compatible con OpenAI: Ollama, vLLM, llama.cpp, LM Studio, LiteLLM o la nube."""

import json
import re
from pathlib import Path

import httpx

from app.domain.ports import ModelProvider, ModelUnavailable
from app.providers.http_errors import http_error

PROMPTS_DIR = Path(__file__).with_name("prompts")
PROMPT_VERSION = "v1"

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")


def load_prompt(name: str) -> str:
    return (PROMPTS_DIR / f"{name}.{PROMPT_VERSION}.txt").read_text(encoding="utf-8")


def parse_json_object(content: str) -> dict:
    """El contenido del mensaje como objeto JSON. Tolera que el modelo lo envuelva en ```json."""
    try:
        parsed = json.loads(_FENCE.sub("", content.strip()))
    except json.JSONDecodeError as exc:
        raise ModelUnavailable(f"El modelo no devolvió JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ModelUnavailable(f"El modelo devolvió {type(parsed).__name__}, no un objeto")
    return parsed


class OpenAICompatibleProvider(ModelProvider):
    name = "openai_compatible"

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str | None,
        timeout_s: float,
        temperature: float | None = 0.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not model:
            raise ValueError("MODEL_NAME es obligatorio con MODEL_PROVIDER=openai_compatible")
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self.model = model
        self.temperature = temperature
        self._client = httpx.AsyncClient(base_url=base_url, timeout=timeout_s, headers=headers, transport=transport)
        self._extract_prompt = load_prompt("extract")
        self._generate_prompt = load_prompt("generate")

    async def _chat(self, system: str, user: str) -> dict:
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_object"},
        }
        if self.temperature is not None:
            payload["temperature"] = self.temperature
        try:
            response = await self._client.post("/chat/completions", json=payload)
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
        except httpx.HTTPError as exc:
            raise http_error("chat/completions", exc) from exc
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ModelUnavailable(f"chat/completions: {exc!r}") from exc
        return parse_json_object(content)

    async def extract(self, text: str) -> dict:
        return await self._chat(self._extract_prompt, f"<documento>\n{text}\n</documento>")

    async def generate(self, question: str, context: list[dict]) -> dict:
        documents = "\n\n".join(f'<documento id="{item["doc_id"]}">\n{item["text"]}\n</documento>' for item in context)
        return await self._chat(self._generate_prompt, f"{documents}\n\nPregunta: {question}")

    async def health(self) -> bool:
        try:
            response = await self._client.get("/models")
            return response.status_code == 200
        except httpx.HTTPError:
            return False

    async def close(self) -> None:
        await self._client.aclose()
