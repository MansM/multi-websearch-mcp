from __future__ import annotations

from multi_websearch.config import Settings, load_settings


def test_brave_primary_env_name(monkeypatch):
    monkeypatch.setenv("BRAVE_API_KEY", "primary")
    assert load_settings().brave_api_key == "primary"


def test_brave_alias_env_name(monkeypatch):
    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "alias")
    assert load_settings().brave_api_key == "alias"


def test_brave_primary_wins_over_alias(monkeypatch):
    monkeypatch.setenv("BRAVE_API_KEY", "primary")
    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "alias")
    assert load_settings().brave_api_key == "primary"


def test_brave_alias_from_dotenv_file(tmp_path):
    """Regression: the alias used to work only for real env vars, not for .env."""
    env_file = tmp_path / ".env"
    env_file.write_text("BRAVE_SEARCH_API_KEY=from-dotenv\n", encoding="utf-8")
    assert Settings(_env_file=env_file).brave_api_key == "from-dotenv"


def test_brave_primary_from_dotenv_file(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("BRAVE_API_KEY=from-dotenv\n", encoding="utf-8")
    assert Settings(_env_file=env_file).brave_api_key == "from-dotenv"


def test_brave_unset_is_none(make_settings):
    assert make_settings().brave_api_key is None


def test_settings_accept_field_names(make_settings):
    s = make_settings(brave_api_key="k", tavily_api_key="t")
    assert s.brave_api_key == "k"
    assert s.tavily_api_key == "t"


def test_provider_order_normalised(make_settings):
    s = make_settings(search_providers=" Tavily, ,BRAVE ,searxng")
    assert s.provider_order() == ["tavily", "brave", "searxng"]


def test_searxng_urls_dedupe_and_order(make_settings):
    s = make_settings(
        searxng_url="https://a/search",
        searxng_fallback_urls="https://b/search, https://a/search ,https://c",
    )
    assert s.searxng_urls() == ["https://a/search", "https://b/search", "https://c"]
