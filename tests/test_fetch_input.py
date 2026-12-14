import pytest

from bref.fetch.input import parse_serp_document


def test_parse_deduplicates_exact_urls_and_preserves_every_source():
    report = {
        "searches": [
            {
                "cluster_id": "buying",
                "query": "best espresso machine",
                "geo": "us",
                "language": "en",
                "results": [
                    {"link": "https://example.com/a", "serp_page": 1, "serp_rank": 2},
                    {"link": "https://example.com/a", "serp_page": 2, "serp_rank": 11},
                ],
            },
            {
                "cluster_id": "reviews",
                "query": "espresso reviews",
                "geo": None,
                "language": None,
                "results": [{"link": "https://example.com/b", "serp_page": 1, "serp_rank": 1}],
            },
        ]
    }

    jobs = parse_serp_document(report)

    assert [job.url for job in jobs] == ["https://example.com/a", "https://example.com/b"]
    assert len(jobs[0].sources) == 2
    assert jobs[0].sources[0].cluster_id == "buying"
    assert jobs[0].sources[1].serp_rank == 11
    assert jobs[1].sources[0].query == "espresso reviews"
    assert jobs[0].html_path.startswith("data/html/")
    assert jobs[0].html_path.endswith(".html")
    assert "example.com" not in jobs[0].html_path


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "javascript:alert(1)",
        "http://localhost/admin",
        "http://127.0.0.1/",
        "http://192.168.1.1/",
        "http://[::1]/",
        "https://user:pass@example.com/",
        "http://%31%32%37.0.0.1/",
        "http://printer.internal/",
    ],
)
def test_rejects_unsupported_or_non_public_urls(url):
    report = {
        "searches": [
            {
                "cluster_id": "c",
                "query": "q",
                "results": [{"link": url}],
            }
        ]
    }

    with pytest.raises(ValueError, match="URL"):
        parse_serp_document(report)


@pytest.mark.parametrize("document", [None, [], {"searches": "bad"}, {"searches": [{}]}])
def test_rejects_malformed_serp_documents(document):
    with pytest.raises(ValueError, match="SERP"):
        parse_serp_document(document)
