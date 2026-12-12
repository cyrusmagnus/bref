import pytest

from bref.serp.config import load_config
from bref.serp.runner import run_searches


def test_runs_one_search_per_query_and_preserves_serp_provenance(tmp_path):
    config_path = tmp_path / "config.yml"
    config_path.write_text(
        """\
article: Coffee machines
geo: us
language: en
num_results: 1
clusters:
  - id: buying
    queries:
      - text: best espresso machine
      - text: espresso machine reviews
""",
        encoding="utf-8",
    )
    config = load_config(config_path)
    calls = []

    def search(params):
        calls.append(params)
        return {"organic": [{"position": 1, "title": "Result", "link": "https://example.com"}]}

    report = run_searches(config, search)

    assert len(calls) == 2
    assert calls == [
        {"q": "best espresso machine", "num": 1, "page": 1, "gl": "us", "hl": "en"},
        {"q": "espresso machine reviews", "num": 1, "page": 1, "gl": "us", "hl": "en"},
    ]
    assert [item["query"] for item in report["searches"]] == [
        "best espresso machine",
        "espresso machine reviews",
    ]
    assert all(item["cluster_id"] == "buying" for item in report["searches"])
    assert report["searches"][0]["results"][0]["link"] == "https://example.com"
    assert report["serper_requests"] == 2


def test_fetches_all_pages_to_reach_requested_result_count(tmp_path):
    config_path = tmp_path / "config.yml"
    config_path.write_text(
        """\
article: Coffee machines
num_results: 30
clusters:
  - id: buying
    queries:
      - text: best espresso machine
""",
        encoding="utf-8",
    )
    calls = []

    def search(params):
        calls.append(params)
        page = params["page"]
        return {
            "searchParameters": {"page": page, "num": params["num"]},
            "organic": [
                {"position": index, "title": f"Result {page}-{index}", "link": f"https://example.com/{page}/{index}"}
                for index in range(1, 11)
            ],
            "credits": 1,
        }

    report = run_searches(load_config(config_path), search)

    assert calls == [
        {"q": "best espresso machine", "num": 10, "page": 1},
        {"q": "best espresso machine", "num": 10, "page": 2},
        {"q": "best espresso machine", "num": 10, "page": 3},
    ]
    assert report["serper_requests"] == 3
    assert len(report["searches"][0]["results"]) == 30
    assert [report["searches"][0]["results"][index]["serp_rank"] for index in (0, 10, 20)] == [1, 11, 21]
    assert len(report["searches"][0]["pages"]) == 3


def test_stops_after_first_serpapi_error_without_retry(tmp_path):
    config_path = tmp_path / "config.yml"
    config_path.write_text(
        """\
article: Coffee machines
clusters:
  - id: buying
    queries:
      - text: first query
      - text: second query
""",
        encoding="utf-8",
    )
    calls = []

    def search(params):
        calls.append(params)
        return {"error": "Invalid API key"}

    with pytest.raises(RuntimeError, match="Serper.dev request failed"):
        run_searches(load_config(config_path), search)

    assert len(calls) == 1
