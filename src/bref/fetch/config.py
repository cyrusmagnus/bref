import warnings
from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class FetchConfig:
    workers: int = 2
    attempts: int = 5


def load_config(path: Path, cli_overrides: dict[str, object] | None = None) -> FetchConfig:
    overrides = cli_overrides or {}
    with path.open(encoding="utf-8") as file:
        raw = yaml.safe_load(file)

    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ValueError("Configuration must be a YAML mapping.")

    configured = raw.get("fetch", {})
    if not isinstance(configured, dict):
        raise ValueError("fetch must be a YAML mapping.")

    workers = _positive_int(_setting(configured, "workers", overrides, 2), "workers")
    attempts = _positive_int(_setting(configured, "attempts", overrides, 5), "attempts")
    return FetchConfig(workers=workers, attempts=attempts)


def _setting(
    configured: dict[str, object],
    key: str,
    overrides: dict[str, object],
    default: object,
) -> object:
    yaml_value = configured.get(key)
    cli_value = overrides.get(key)
    if yaml_value is not None:
        if cli_value is not None and cli_value != yaml_value:
            warnings.warn(
                f"Ignoring --{key}={cli_value!r}; configuration sets fetch.{key}={yaml_value!r}.",
                stacklevel=2,
            )
        return yaml_value
    return cli_value if cli_value is not None else default


def _positive_int(value: object, key: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{key} must be a positive integer.")
    return value
