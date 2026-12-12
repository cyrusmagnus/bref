import json

import pytest

from bref.serp.config import load_config
from bref.serp.output import write_report


def test_writes_json_and_uses_safe_first_query_directory(tmp_path):
    config_path = tmp_path / "config.yml"
    config_path.write_text(
        """\
article: Coffee
clusters:
  - id: test
    queries:
      - text: "best / espresso?"
""",
        encoding="utf-8",
    )
    config = load_config(config_path)

    report_path = write_report(config, {"serpapi_requests": 1}, tmp_path)

    assert report_path == tmp_path / "reports" / "best-espresso"
    assert json.loads((report_path / "serp.json").read_text(encoding="utf-8")) == {
        "serpapi_requests": 1
    }


def test_refuses_to_delete_an_unowned_output_directory(tmp_path):
    config_path = tmp_path / "config.yml"
    config_path.write_text(
        """\
article: Coffee
output: reports/existing
clusters:
  - id: test
    queries:
      - text: espresso
""",
        encoding="utf-8",
    )
    output = tmp_path / "reports" / "existing"
    output.mkdir(parents=True)
    (output / "keep.txt").write_text("user data", encoding="utf-8")

    with pytest.raises(ValueError, match="not a Bref report directory"):
        write_report(load_config(config_path), {"ok": True}, tmp_path)

    assert (output / "keep.txt").read_text(encoding="utf-8") == "user data"


def test_replaces_a_previous_owned_report(tmp_path):
    config_path = tmp_path / "config.yml"
    config_path.write_text(
        """\
article: Coffee
output: reports/existing
clusters:
  - id: test
    queries:
      - text: espresso
""",
        encoding="utf-8",
    )
    config = load_config(config_path)
    output = write_report(config, {"old": True}, tmp_path)
    (output / "stale.json").write_text("{}", encoding="utf-8")

    write_report(config, {"new": True}, tmp_path)

    assert json.loads((output / "serp.json").read_text(encoding="utf-8")) == {"new": True}
    assert not (output / "stale.json").exists()
