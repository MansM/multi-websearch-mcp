"""Shared fixtures. Tests must never touch the network or a developer's real .env."""

from __future__ import annotations

import httpx
import pytest

from multi_websearch.config import Settings

_ENV_KEYS = (
    "SEARCH_PROVIDERS",
    "OLLAMA_API_KEY",
    "TAVILY_API_KEY",
    "BRAVE_API_KEY",
    "BRAVE_SEARCH_API_KEY",
    "SEARXNG_URL",
    "SEARXNG_FALLBACK_URLS",
    "SEARCH_MAX_RESULTS",
    "SEARCH_TIMEOUT",
    "EXTERNAL_SEARCH_API_KEY",
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch, tmp_path):
    """Strip provider env vars and run from an empty dir so a local .env is ignored."""
    for key in _ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def make_settings():
    def _make(**kwargs) -> Settings:
        return Settings(_env_file=None, **kwargs)

    return _make


@pytest.fixture
def mock_http(monkeypatch):
    """Route every httpx.Client created by providers through a MockTransport handler."""
    real_client = httpx.Client

    def install(handler):
        calls: list[httpx.Request] = []

        def wrapped(request: httpx.Request) -> httpx.Response:
            calls.append(request)
            return handler(request)

        def factory(*args, **kwargs):
            kwargs["transport"] = httpx.MockTransport(wrapped)
            return real_client(*args, **kwargs)

        monkeypatch.setattr(httpx, "Client", factory)
        return calls

    return install
