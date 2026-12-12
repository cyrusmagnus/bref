import pytest

from bref.serp import client


def test_requires_api_key_without_printing_or_logging_one(monkeypatch):
    monkeypatch.delenv("SERPAPI_API_KEY", raising=False)

    with pytest.raises(RuntimeError, match="SERPAPI_API_KEY is not set"):
        client.search_serp_api({"q": "espresso"})


def test_uses_env_key_for_single_serpapi_call(monkeypatch):
    calls = []

    class FakeSearch:
        def __init__(self, params):
            calls.append(params)

        def get_dict(self):
            return {"organic_results": []}

    monkeypatch.setenv("SERPAPI_API_KEY", "test-secret")
    monkeypatch.setattr(client, "GoogleSearch", FakeSearch)

    response = client.search_serp_api({"q": "espresso"})

    assert calls == [{"q": "espresso", "api_key": "test-secret"}]
    assert response == {"organic_results": []}
