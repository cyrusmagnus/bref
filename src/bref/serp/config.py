from dataclasses import dataclass
from pathlib import Path
import warnings

import yaml


@dataclass(frozen=True)
class SearchQuery:
    cluster_id: str
    text: str
    geo: str | None
    language: str | None
    num_results: int


@dataclass(frozen=True)
class SerpConfig:
    article: str
    queries: list[SearchQuery]
    output: Path | None = None


def load_config(path: Path, cli_overrides: dict[str, object] | None = None) -> SerpConfig:
    overrides = cli_overrides or {}
    with path.open(encoding="utf-8") as file:
        raw = yaml.safe_load(file)

    if not isinstance(raw, dict):
        raise ValueError("Configuration must be a YAML mapping.")

    article = _required_text(raw, "article", "Configuration")
    clusters = raw.get("clusters")
    if not isinstance(clusters, list) or not clusters:
        raise ValueError("Configuration must contain at least one cluster.")

    geo = _setting(raw, "geo", "location", overrides)
    language = _setting(raw, "language", "hl", overrides)
    num_results = _positive_int(
        _setting(raw, "num_results", "num", overrides, default=30),
        "num_results",
    )
    output_value = _setting(raw, "output", "output", overrides)
    queries: list[SearchQuery] = []

    for cluster in clusters:
        if not isinstance(cluster, dict):
            raise ValueError("Each cluster must be a mapping.")
        cluster_id = _required_text(cluster, "id", "Cluster")
        cluster_queries = cluster.get("queries")
        if not isinstance(cluster_queries, list) or not cluster_queries:
            raise ValueError(f"Cluster {cluster_id!r} must contain at least one query.")
        for query in cluster_queries:
            if not isinstance(query, dict):
                raise ValueError(f"Queries in cluster {cluster_id!r} must be mappings.")
            query_text = _required_text(query, "text", "Query")
            query_geo = query.get("geo", geo)
            query_language = query.get("language", language)
            _warn_query_conflict(query, "geo", "location", overrides)
            _warn_query_conflict(query, "language", "hl", overrides)
            queries.append(
                SearchQuery(
                    cluster_id=cluster_id,
                    text=query_text,
                    geo=_optional_text(query_geo, "geo"),
                    language=_optional_text(query_language, "language"),
                    num_results=num_results,
                )
            )

    return SerpConfig(article=article, queries=queries, output=Path(output_value) if output_value else None)


def _setting(
    config: dict[str, object],
    config_key: str,
    cli_key: str,
    overrides: dict[str, object],
    default: object | None = None,
) -> object | None:
    configured = config.get(config_key)
    cli_value = overrides.get(cli_key)
    if configured is not None:
        values_match = cli_value == configured
        if config_key == "output" and cli_value is not None:
            values_match = Path(str(cli_value)) == Path(str(configured))
        if cli_value is not None and not values_match:
            warnings.warn(
                f"Ignoring --{cli_key}={cli_value!r}; configuration sets {config_key}={configured!r}.",
                stacklevel=2,
            )
        return configured
    return cli_value if cli_value is not None else default


def _warn_query_conflict(
    query: dict[str, object],
    config_key: str,
    cli_key: str,
    overrides: dict[str, object],
) -> None:
    configured = query.get(config_key)
    cli_value = overrides.get(cli_key)
    if configured is not None and cli_value is not None and str(configured) != str(cli_value):
        warnings.warn(
            f"Ignoring --{cli_key}={cli_value!r}; query configuration sets {config_key}={configured!r}.",
            stacklevel=2,
        )


def _required_text(mapping: dict[str, object], key: str, owner: str) -> str:
    value = mapping.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{owner} field {key!r} must be a non-empty string.")
    return value.strip()


def _optional_text(value: object, key: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} must be a non-empty string when specified.")
    return value.strip()


def _positive_int(value: object, key: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{key} must be a positive integer.")
    return value
