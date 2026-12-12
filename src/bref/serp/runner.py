from collections.abc import Callable

from bref.serp.config import SerpConfig

SearchFunction = Callable[[dict[str, object]], dict[str, object]]
_PAGE_SIZE = 10


def run_searches(config: SerpConfig, search: SearchFunction) -> dict[str, object]:
    searches = []
    request_count = 0
    for query in config.queries:
        results = []
        pages = []
        page_count = (query.num_results + _PAGE_SIZE - 1) // _PAGE_SIZE
        for page in range(1, page_count + 1):
            page_size = min(_PAGE_SIZE, query.num_results)
            params: dict[str, object] = {
                "q": query.text,
                "num": page_size,
                "page": page,
            }
            if query.geo:
                params["gl"] = query.geo
            if query.language:
                params["hl"] = query.language

            response = search(params)
            request_count += 1
            if not isinstance(response, dict):
                raise RuntimeError("Serper.dev request failed: invalid response.")
            if response.get("error"):
                raise RuntimeError(f"Serper.dev request failed: {response['error']}")
            organic = response.get("organic", [])
            if not isinstance(organic, list):
                organic = []
            pages.append(
                {
                    "page": page,
                    "response": {key: value for key, value in response.items() if key != "organic"},
                }
            )
            if not organic:
                break
            for index, result in enumerate(organic, start=1):
                if isinstance(result, dict):
                    position = result.get("position", index)
                    rank = (page - 1) * page_size + (position if isinstance(position, int) else index)
                    results.append({**result, "serp_page": page, "serp_rank": rank})
                else:
                    results.append({"value": result, "serp_page": page})

        searches.append(
            {
                "cluster_id": query.cluster_id,
                "query": query.text,
                "geo": query.geo,
                "language": query.language,
                "num_results_requested": query.num_results,
                "results": results[: query.num_results],
                "pages": pages,
            }
        )

    return {
        "article": config.article,
        "serper_requests": request_count,
        "searches": searches,
    }
