from __future__ import annotations

import pytest

from multi_websearch.exceptions import AuthError, ProviderError, RateLimitError, TemporaryError
from multi_websearch.models import SearchResult
from multi_websearch.providers import base
from multi_websearch.providers.base import SearchProvider, register
from multi_websearch.search import WebSearch


def _result(provider: str) -> SearchResult:
    return SearchResult(title="t", url="https://x", content="c", provider=provider)


@pytest.fixture
def fake_registry(monkeypatch):
    """Isolated registry so fake providers never leak into other tests."""
    monkeypatch.setattr(base, "_REGISTRY", dict(base._REGISTRY))

    def add(name, *, outcome, available=True):
        calls: list[str] = []

        @register
        class Fake(SearchProvider):
            def __init__(self, settings=None):
                self.calls = calls

            def is_available(self):
                return available

            def search(self, query, max_results=5):
                calls.append(query)
                if isinstance(outcome, Exception):
                    raise outcome
                return outcome

        Fake.name = name
        base._REGISTRY[name] = Fake
        return calls

    return add


def test_first_non_empty_wins(fake_registry, make_settings):
    a = fake_registry("fa", outcome=[_result("fa")])
    b = fake_registry("fb", outcome=[_result("fb")])
    engine = WebSearch(make_settings(), providers=["fa", "fb"])
    assert [r.provider for r in engine.search("q")] == ["fa"]
    assert a == ["q"]
    assert b == []


@pytest.mark.parametrize(
    "error",
    [
        AuthError("fa", "bad key"),
        RateLimitError("fa", "429"),
        TemporaryError("fa", "timeout"),
        ProviderError("fa", "other"),
        RuntimeError("boom"),
    ],
)
def test_falls_back_on_every_error_type(fake_registry, make_settings, error):
    fake_registry("fa", outcome=error)
    fake_registry("fb", outcome=[_result("fb")])
    engine = WebSearch(make_settings(), providers=["fa", "fb"])
    assert [r.provider for r in engine.search("q")] == ["fb"]


def test_falls_back_on_empty_results(fake_registry, make_settings):
    fake_registry("fa", outcome=[])
    fake_registry("fb", outcome=[_result("fb")])
    engine = WebSearch(make_settings(), providers=["fa", "fb"])
    assert [r.provider for r in engine.search("q")] == ["fb"]


def test_all_fail_returns_empty_by_default(fake_registry, make_settings):
    fake_registry("fa", outcome=TemporaryError("fa"))
    fake_registry("fb", outcome=[])
    engine = WebSearch(make_settings(), providers=["fa", "fb"])
    assert engine.search("q") == []


def test_raise_on_empty_reraises_last_error(fake_registry, make_settings):
    fake_registry("fa", outcome=TemporaryError("fa", "first"))
    fake_registry("fb", outcome=RateLimitError("fb", "last"))
    engine = WebSearch(make_settings(), providers=["fa", "fb"], raise_on_empty=True)
    with pytest.raises(RateLimitError):
        engine.search("q")


def test_raise_on_empty_without_error_returns_empty(fake_registry, make_settings):
    fake_registry("fa", outcome=[])
    engine = WebSearch(make_settings(), providers=["fa"], raise_on_empty=True)
    assert engine.search("q") == []


@pytest.mark.parametrize("query", ["", "   ", "\n\t"])
def test_blank_query_skips_providers(fake_registry, make_settings, query):
    calls = fake_registry("fa", outcome=[_result("fa")])
    engine = WebSearch(make_settings(), providers=["fa"])
    assert engine.search(query) == []
    assert calls == []


def test_query_is_stripped(fake_registry, make_settings):
    calls = fake_registry("fa", outcome=[_result("fa")])
    WebSearch(make_settings(), providers=["fa"]).search("  hello  ")
    assert calls == ["hello"]


def test_unknown_and_unavailable_providers_are_skipped(fake_registry, make_settings):
    fake_registry("fa", outcome=[_result("fa")], available=False)
    fake_registry("fb", outcome=[_result("fb")])
    engine = WebSearch(make_settings(), providers=["nope", "fa", "fb"])
    assert engine.active_providers == ["fb"]
    assert engine.skipped_providers == ["nope", "fa"]


def test_order_comes_from_settings(fake_registry, make_settings):
    fake_registry("fa", outcome=[_result("fa")])
    fake_registry("fb", outcome=[_result("fb")])
    engine = WebSearch(make_settings(search_providers="fb,fa"))
    assert engine.active_providers == ["fb", "fa"]
    assert engine.status()["configured_order"] == ["fb", "fa"]


def test_default_max_results_from_settings(make_settings, monkeypatch):
    seen: list[int] = []

    class Capture(SearchProvider):
        name = "cap"

        def is_available(self):
            return True

        def search(self, query, max_results=5):
            seen.append(max_results)
            return [_result("cap")]

    engine = WebSearch(make_settings(search_providers="", default_max_results=7), providers=[])
    engine._providers = [Capture()]
    engine.search("q")
    engine.search("q", max_results=2)
    assert seen == [7, 2]


def test_no_providers_returns_empty(make_settings):
    engine = WebSearch(make_settings(search_providers=""))
    assert engine.active_providers == []
    assert engine.search("q") == []
