import json
import os
from collections.abc import Mapping
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

_ENDPOINT = "https://google.serper.dev/search"


def search_serper_api(params: Mapping[str, object]) -> dict[str, object]:
    api_key = os.environ.get("SERPER_API_KEY") or os.environ.get("SERPAPI_API_KEY")
    if not api_key:
        raise RuntimeError("SERPER_API_KEY is not set.")

    request = Request(
        _ENDPOINT,
        data=json.dumps(dict(params)).encode("utf-8"),
        headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=30) as response:
            data = json.loads(response.read())
    except HTTPError as error:
        raise RuntimeError(f"Serper.dev request failed: HTTP {error.code}.") from None
    except (URLError, TimeoutError, OSError):
        raise RuntimeError("Serper.dev request failed. Check connectivity.") from None
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise RuntimeError("Serper.dev returned an invalid JSON response.") from None

    if not isinstance(data, dict):
        raise RuntimeError("Serper.dev returned an invalid response.")
    return data
