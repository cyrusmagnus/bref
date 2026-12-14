import pytest

from bref.fetch.config import FetchConfig, load_config


def test_fetch_defaults_to_two_workers_and_five_attempts(tmp_path):
    path = tmp_path / "config.yml"
    path.write_text("article: Coffee\n", encoding="utf-8")

    assert load_config(path) == FetchConfig(workers=2, attempts=5)


def test_fetch_reads_yaml_settings(tmp_path):
    path = tmp_path / "config.yml"
    path.write_text("fetch:\n  workers: 4\n  attempts: 3\n", encoding="utf-8")

    assert load_config(path) == FetchConfig(workers=4, attempts=3)


def test_yaml_wins_and_warns_when_cli_conflicts(tmp_path):
    path = tmp_path / "config.yml"
    path.write_text("fetch:\n  workers: 3\n", encoding="utf-8")

    with pytest.warns(UserWarning, match="Ignoring --workers"):
        settings = load_config(path, {"workers": 1})

    assert settings.workers == 3


def test_cli_overrides_yaml_default_when_yaml_setting_missing(tmp_path):
    path = tmp_path / "config.yml"
    path.write_text("fetch: {}\n", encoding="utf-8")

    assert load_config(path, {"workers": 1}).workers == 1


@pytest.mark.parametrize("value", [0, -1, True, "2"])
def test_fetch_rejects_non_positive_or_non_integer_settings(tmp_path, value):
    path = tmp_path / "config.yml"
    path.write_text(f"fetch:\n  workers: {value!r}\n", encoding="utf-8")

    with pytest.raises(ValueError, match="workers must be a positive integer"):
        load_config(path)


def test_fetch_rejects_non_mapping_fetch_section(tmp_path):
    path = tmp_path / "config.yml"
    path.write_text("fetch: yes\n", encoding="utf-8")

    with pytest.raises(ValueError, match="fetch must be a YAML mapping"):
        load_config(path)
