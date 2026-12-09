"""Open WebUI contract tests for the FastAPI app (no network)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from multi_websearch import server
from multi_websearch.models import SearchResult


class FakeEngine:
    def __init__(self, results=None, error=None):
        self.results = results or []
        self.error = error
        self.calls: list[tuple[str, int]] = []
        self.active_providers = ["fake"]
        self.skipped_providers: list[str] = []

    def search(self, query, max_results=None):
        self.calls.append((query, max_results))
        if self.error:
            raise self.error
        return self.results

    def status(self):
        return {"active": ["fake"]}


@pytest.fixture
def client_factory(monkeypatch):
    def make(engine, api_key=None):
        monkeypatch.setattr(server, "engine", engine)
        monkeypatch.setattr(server.settings, "external_api_key", api_key)
        return TestClient(server.app)

    return make


RESULT = SearchResult(title="T", url="https://e.com", content="S", provider="p")


def test_search_response_shape(client_factory):
    engine = FakeEngine([RESULT])
    r = client_factory(engine).post("/search", json={"query": "q", "count": 3})
    assert r.status_code == 200
    assert r.json() == [{"link": "https://e.com", "title": "T", "snippet": "S"}]
    assert engine.calls == [("q", 3)]


def test_search_default_count(client_factory):
    engine = FakeEngine()
    client_factory(engine).post("/search", json={"query": "q"})
    assert engine.calls == [("q", 5)]


def test_search_internal_error_returns_empty_list(client_factory):
    r = client_factory(FakeEngine(error=RuntimeError("x"))).post("/search", json={"query": "q"})
    assert r.status_code == 200
    assert r.json() == []


@pytest.mark.parametrize("body", [{"query": ""}, {}, {"query": "q", "count": 0}, {"query": "q", "count": 51}])
def test_search_validation(client_factory, body):
    assert client_factory(FakeEngine()).post("/search", json=body).status_code == 422


def test_auth_not_enforced_without_key(client_factory):
    assert client_factory(FakeEngine()).post("/search", json={"query": "q"}).status_code == 200


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Basic abc"}, {"Authorization": "Bearer wrong"}, {"Authorization": "secret"}],
)
def test_auth_rejects_bad_credentials(client_factory, headers):
    c = client_factory(FakeEngine([RESULT]), api_key="secret")
    assert c.post("/search", json={"query": "q"}, headers=headers).status_code == 401


def test_auth_accepts_valid_token(client_factory):
    c = client_factory(FakeEngine([RESULT]), api_key="secret")
    r = c.post("/search", json={"query": "q"}, headers={"Authorization": "Bearer secret"})
    assert r.status_code == 200
    assert len(r.json()) == 1


def test_health_and_status(client_factory):
    c = client_factory(FakeEngine())
    assert c.get("/health").json()["status"] == "ok"
    assert c.get("/status").json() == {"active": ["fake"]}
