import os
from collections.abc import Mapping

from serpapi import GoogleSearch


def search_serp_api(params: Mapping[str, object]) -> dict[str, object]:
    api_key = os.environ.get("SERPAPI_API_KEY")
    if not api_key:
        raise RuntimeError("SERPAPI_API_KEY is not set.")

    try:
        response = GoogleSearch({**params, "api_key": api_key}).get_dict()
    except Exception:
        raise RuntimeError("SerpApi request failed. Check connectivity and API configuration.") from None
    if not isinstance(response, dict):
        raise RuntimeError("SerpApi request failed: invalid response.")
    if response.get("error"):
        raise RuntimeError(f"SerpApi request failed: {response['error']}")
    return response
