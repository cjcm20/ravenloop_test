import asyncio

import pytest

from app.core.config import settings
from app.providers.base import ModelProvider, ModelUnavailable
from app.providers.factory import build_provider
from app.providers.resilience import ResilientProvider


class Flaky(ModelProvider):
    """Falla las primeras `failures` llamadas con un error cualquiera y después responde."""

    name = "flaky"

    def __init__(self, failures: int, delay_s: float = 0):
        self.failures = failures
        self.delay_s = delay_s
        self.calls = 0

    async def extract(self, text):
        self.calls += 1
        await asyncio.sleep(self.delay_s)
        if self.calls <= self.failures:
            raise ConnectionError("red caída")
        return {"entities": [], "relations": []}

    async def generate(self, question, context):
        return await self.extract(question)

    async def health(self):
        return True


def test_transient_failure_is_retried_until_success():
    inner = Flaky(failures=1)

    result = asyncio.run(ResilientProvider(inner, timeout_s=1, retries=1, backoff_s=0).extract("x"))

    assert result == {"entities": [], "relations": []}
    assert inner.calls == 2


def test_any_failure_ends_as_model_unavailable():
    inner = Flaky(failures=10)

    with pytest.raises(ModelUnavailable):
        asyncio.run(ResilientProvider(inner, timeout_s=1, retries=2, backoff_s=0).generate("x", []))
    assert inner.calls == 3


def test_slow_model_times_out():
    inner = Flaky(failures=0, delay_s=1)

    with pytest.raises(ModelUnavailable):
        asyncio.run(ResilientProvider(inner, timeout_s=0.05, retries=0).extract("x"))


def test_factory_wraps_the_configured_adapter():
    provider = build_provider(settings)

    assert isinstance(provider, ResilientProvider)
    assert provider.name == settings.model_provider
