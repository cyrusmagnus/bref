import json
from io import BytesIO

import pytest

from bref.serp import client


def test_requires_api_key_without_printing_or_logging_one(monkeypatch):
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    monkeypatch.delenv("SERPAPI_API_KEY", raising=False)

    with pytest.raises(RuntimeError, match="SERPER_API_KEY is not set"):
        client.search_serper_api({"q": "espresso"})


def test_posts_serper_request_with_key_header_and_google_parameters(monkeypatch):
    requests = []

    def fake_urlopen(request, timeout):
        requests.append((request, timeout))
        return BytesIO(b'{"organic": []}')

    monkeypatch.setenv("SERPER_API_KEY", "test-secret")
    monkeypatch.setattr(client, "urlopen", fake_urlopen)

    response = client.search_serper_api({"q": "espresso", "gl": "pl", "hl": "pl", "num": 30})

    request, timeout = requests[0]
    assert request.full_url == "https://google.serper.dev/search"
    assert request.get_header("X-api-key") == "test-secret"
    assert json.loads(request.data) == {"q": "espresso", "gl": "pl", "hl": "pl", "num": 30}
    assert timeout > 0
    assert response == {"organic": []}
    assert len(requests) == 1


def test_uses_legacy_env_name_as_compatibility_fallback(monkeypatch):
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    monkeypatch.setenv("SERPAPI_API_KEY", "existing-key")
    monkeypatch.setattr(client, "urlopen", lambda request, timeout: BytesIO(b'{"organic": []}'))

    assert client.search_serper_api({"q": "espresso"}) == {"organic": []}


def test_reports_http_error_without_retry_or_key_leak(monkeypatch):
    calls = []

    def fail(request, timeout):
        calls.append(request)
        raise client.HTTPError(request.full_url, 401, "Unauthorized", {}, None)

    monkeypatch.setenv("SERPER_API_KEY", "test-secret")
    monkeypatch.setattr(client, "urlopen", fail)

    with pytest.raises(RuntimeError, match="HTTP 401") as error:
        client.search_serper_api({"q": "espresso"})

    assert "test-secret" not in str(error.value)
    assert len(calls) == 1
