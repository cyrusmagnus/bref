from collections.abc import Callable

from bref.serp.config import SerpConfig

SearchFunction = Callable[[dict[str, object]], dict[str, object]]


def run_searches(config: SerpConfig, search: SearchFunction) -> dict[str, object]:
    searches = []
    for query in config.queries:
        params: dict[str, object] = {
            "engine": "google",
            "q": query.text,
            "num": query.num_results,
        }
        if query.geo:
            params["location"] = query.geo
        if query.language:
            params["hl"] = query.language

        response = search(params)
        if not isinstance(response, dict):
            raise RuntimeError("SerpApi request failed: invalid response.")
        if response.get("error"):
            raise RuntimeError(f"SerpApi request failed: {response['error']}")
        results = response.get("organic_results", [])
        if not isinstance(results, list):
            results = []
        searches.append(
            {
                "cluster_id": query.cluster_id,
                "query": query.text,
                "geo": query.geo,
                "language": query.language,
                "num_results_requested": query.num_results,
                "results": results,
            }
        )

    return {
        "article": config.article,
        "serpapi_requests": len(searches),
        "searches": searches,
    }
