import warnings
from pathlib import Path

import pytest

from bref.serp.config import load_config


def test_queries_inherit_global_settings_and_apply_local_overrides(tmp_path):
    config_path = tmp_path / "config.yml"
    config_path.write_text(
        """\
article: Coffee machines
geo: US
language: en
clusters:
  - id: guide
    queries:
      - text: best espresso machine
      - text: espresso machines
        geo: CA
""",
        encoding="utf-8",
    )

    config = load_config(config_path)

    assert config.article == "Coffee machines"
    assert [query.geo for query in config.queries] == ["US", "CA"]
    assert [query.language for query in config.queries] == ["en", "en"]
    assert all(query.num_results == 30 for query in config.queries)
    assert [query.cluster_id for query in config.queries] == ["guide", "guide"]


def test_config_wins_over_conflicting_cli_values_and_warns(tmp_path):
    config_path = tmp_path / "config.yml"
    config_path.write_text(
        """\
article: Coffee machines
geo: US
num_results: 20
clusters:
  - id: guide
    queries:
      - text: best espresso machine
""",
        encoding="utf-8",
    )

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        config = load_config(config_path, {"location": "CA", "num": 10})

    assert config.queries[0].geo == "US"
    assert config.queries[0].num_results == 20
    assert len(caught) == 2
    assert all("config" in str(item.message).lower() for item in caught)


def test_matching_output_path_does_not_warn(tmp_path):
    config_path = tmp_path / "config.yml"
    config_path.write_text(
        """\
article: Coffee
output: reports/test
clusters:
  - id: guide
    queries:
      - text: espresso
""",
        encoding="utf-8",
    )

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        config = load_config(config_path, {"output": Path("reports/test")})

    assert config.output == Path("reports/test")
    assert caught == []


def test_query_level_config_wins_over_cli_and_warns(tmp_path):
    config_path = tmp_path / "config.yml"
    config_path.write_text(
        """\
article: Coffee machines
clusters:
  - id: guide
    queries:
      - text: best espresso machine
        geo: CA
""",
        encoding="utf-8",
    )

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        config = load_config(config_path, {"location": "US"})

    assert config.queries[0].geo == "CA"
    assert len(caught) == 1
    assert "location" in str(caught[0].message)


def test_cli_values_fill_settings_missing_from_config(tmp_path):
    config_path = tmp_path / "config.yml"
    config_path.write_text(
        """\
article: Coffee machines
clusters:
  - id: guide
    queries:
      - text: best espresso machine
""",
        encoding="utf-8",
    )

    config = load_config(config_path, {"location": "US", "hl": "en", "num": 10})

    query = config.queries[0]
    assert (query.geo, query.language, query.num_results) == ("US", "en", 10)


@pytest.mark.parametrize(
    "contents",
    [
        "article: Coffee\nclusters: []\n",
        "article: Coffee\nclusters:\n  - id: guide\n    queries:\n      - text: '   '\n",
    ],
)
def test_rejects_configs_without_searchable_queries(tmp_path, contents):
    config_path = tmp_path / "config.yml"
    config_path.write_text(contents, encoding="utf-8")

    with pytest.raises(ValueError):
        load_config(config_path)
