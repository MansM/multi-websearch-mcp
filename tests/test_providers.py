"""Provider behaviour against a mocked HTTP transport (no network)."""

from __future__ import annotations

import json

import httpx
import pytest

from multi_websearch.exceptions import AuthError, ProviderError, RateLimitError, TemporaryError
from multi_websearch.providers.base import get_provider

KEYED = ["ollama", "tavily", "brave"]


def _provider(make_settings, name, **extra):
    keys = {"ollama_api_key": "k", "tavily_api_key": "k", "brave_api_key": "k"}
    return get_provider(name, settings=make_settings(**keys, **extra))


def _ok_body(name: str) -> dict:
    item = {"title": "T", "url": "https://e.com", "content": "C", "description": "D"}
    return {"results": [item, item, item]} if name != "brave" else {"web": {"results": [item] * 3}}


@pytest.mark.parametrize("name", KEYED)
def test_unavailable_without_key(make_settings, name):
    p = get_provider(name, settings=make_settings())
    assert p.is_available() is False
    with pytest.raises(AuthError):
        p.search("q")


@pytest.mark.parametrize("name", KEYED)
def test_success_maps_and_truncates(make_settings, mock_http, name):
    mock_http(lambda req: httpx.Response(200, json=_ok_body(name)))
    results = _provider(make_settings, name).search("q", max_results=2)
    assert len(results) == 2
    assert results[0].title == "T"
    assert results[0].url == "https://e.com"
    assert results[0].provider == name
    assert results[0].content in {"C", "D"}


@pytest.mark.parametrize("name", KEYED)
@pytest.mark.parametrize(
    "status,exc",
    [
        (401, AuthError),
        (403, AuthError),
        (429, RateLimitError),
        (500, TemporaryError),
        (503, TemporaryError),
        (418, ProviderError),
    ],
)
def test_status_mapping(make_settings, mock_http, name, status, exc):
    mock_http(lambda req: httpx.Response(status, text="nope"))
    with pytest.raises(exc) as info:
        _provider(make_settings, name).search("q")
    assert type(info.value) is exc
    assert info.value.provider == name


@pytest.mark.parametrize("name", ["tavily", "brave"])
def test_quota_text_on_other_status_is_rate_limit(make_settings, mock_http, name):
    mock_http(lambda req: httpx.Response(400, text="Quota exceeded"))
    with pytest.raises(RateLimitError):
        _provider(make_settings, name).search("q")


@pytest.mark.parametrize("name", KEYED)
@pytest.mark.parametrize("exc", [httpx.ConnectError("down"), httpx.ReadTimeout("slow")])
def test_network_errors_are_temporary(make_settings, mock_http, name, exc):
    def handler(req):
        raise exc

    mock_http(handler)
    with pytest.raises(TemporaryError):
        _provider(make_settings, name).search("q")


@pytest.mark.parametrize("name", KEYED)
def test_empty_results(make_settings, mock_http, name):
    mock_http(lambda req: httpx.Response(200, json={}))
    assert _provider(make_settings, name).search("q") == []


def test_auth_headers_and_params(make_settings, mock_http):
    calls = mock_http(lambda req: httpx.Response(200, json={"web": {"results": []}}))
    _provider(make_settings, "brave").search("hello world", max_results=50)
    req = calls[0]
    assert req.headers["X-Subscription-Token"] == "k"
    assert req.url.params["q"] == "hello world"
    assert req.url.params["count"] == "20"  # capped


def test_ollama_request_shape(make_settings, mock_http):
    calls = mock_http(lambda req: httpx.Response(200, json={"results": []}))
    _provider(make_settings, "ollama").search("q", max_results=99)
    req = calls[0]
    assert req.headers["Authorization"] == "Bearer k"
    assert json.loads(req.content) == {"query": "q", "max_results": 10}


def test_tavily_keeps_score(make_settings, mock_http):
    body = {"results": [{"title": "T", "url": "u", "content": "c", "score": 0.9}]}
    mock_http(lambda req: httpx.Response(200, json=body))
    assert _provider(make_settings, "tavily").search("q")[0].score == 0.9


def test_brave_falls_back_to_extra_snippet(make_settings, mock_http):
    item = {"title": "T", "url": "u", "description": "", "extra_snippets": ["extra"]}
    mock_http(lambda req: httpx.Response(200, json={"web": {"results": [item]}}))
    assert _provider(make_settings, "brave").search("q")[0].content == "extra"


# --- SearXNG (keyless) ------------------------------------------------------


def _searx(make_settings, **kw):
    return get_provider("searxng", settings=make_settings(**kw))


def test_searxng_always_available(make_settings):
    assert _searx(make_settings).is_available() is True


def test_searxng_maps_results_and_normalises_url(make_settings, mock_http):
    body = {"results": [{"title": "T", "url": "https://e.com", "content": "C"}] * 3}
    calls = mock_http(lambda req: httpx.Response(200, json=body))
    out = _searx(make_settings, searxng_url="https://s.example/").search("q", max_results=2)
    assert len(out) == 2
    assert out[0].provider == "searxng"
    assert calls[0].url.path == "/search"
    assert calls[0].url.params["format"] == "json"


def test_searxng_tries_fallback_url_on_error(make_settings, mock_http):
    def handler(req):
        if req.url.host == "primary.example":
            return httpx.Response(403)
        return httpx.Response(200, json={"results": [{"title": "T", "url": "u", "content": "c"}]})

    calls = mock_http(handler)
    p = _searx(
        make_settings,
        searxng_url="https://primary.example",
        searxng_fallback_urls="https://backup.example",
    )
    assert len(p.search("q")) == 1
    assert [c.url.host for c in calls] == ["primary.example", "backup.example"]


def test_searxng_raises_last_error_when_all_fail(make_settings, mock_http):
    mock_http(lambda req: httpx.Response(429))
    p = _searx(make_settings, searxng_url="https://a.example", searxng_fallback_urls="https://b")
    with pytest.raises(RateLimitError):
        p.search("q")


@pytest.mark.parametrize(
    "resp,exc",
    [
        (httpx.Response(403), ProviderError),
        (httpx.Response(500), TemporaryError),
        (httpx.Response(200, text="<html>"), ProviderError),
    ],
)
def test_searxng_error_mapping(make_settings, mock_http, resp, exc):
    mock_http(lambda req: resp)
    with pytest.raises(exc):
        _searx(make_settings).search("q")
