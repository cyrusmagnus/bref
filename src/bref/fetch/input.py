import hashlib
import ipaddress
import re
from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class SerpSource:
    cluster_id: str
    query: str
    geo: str | None
    language: str | None
    serp_page: int | None
    serp_rank: int | None


@dataclass
class FetchJob:
    url: str
    html_path: str
    sources: list[SerpSource]


def parse_serp_document(document: object) -> list[FetchJob]:
    if not isinstance(document, dict) or not isinstance(document.get("searches"), list):
        raise ValueError("SERP JSON must contain a searches list.")

    jobs_by_url: dict[str, FetchJob] = {}
    for search_index, search in enumerate(document["searches"], start=1):
        if not isinstance(search, dict):
            raise ValueError(f"SERP search {search_index} must be a mapping.")
        cluster_id = _required_text(search, "cluster_id", search_index)
        query = _required_text(search, "query", search_index)
        results = search.get("results")
        if not isinstance(results, list):
            raise ValueError(f"SERP search {search_index} must contain a results list.")

        for result_index, result in enumerate(results, start=1):
            if not isinstance(result, dict):
                raise ValueError(f"SERP result {search_index}:{result_index} must be a mapping.")
            url = result.get("link")
            _validate_url(url)
            job = jobs_by_url.get(url)
            if job is None:
                digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
                job = FetchJob(url=url, html_path=f"data/html/{digest}.html", sources=[])
                jobs_by_url[url] = job
            job.sources.append(
                SerpSource(
                    cluster_id=cluster_id,
                    query=query,
                    geo=_optional_text(search.get("geo")),
                    language=_optional_text(search.get("language")),
                    serp_page=_optional_int(result.get("serp_page")),
                    serp_rank=_optional_int(result.get("serp_rank")),
                )
            )
    return list(jobs_by_url.values())


def _required_text(mapping: dict[str, object], key: str, search_index: int) -> str:
    value = mapping.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"SERP search {search_index} requires a non-empty {key}.")
    return value.strip()


def _optional_text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _optional_int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _validate_url(value: object) -> None:
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError("SERP URL must be a non-empty, whitespace-free string.")
    if any(ord(char) < 32 or char.isspace() for char in value):
        raise ValueError("SERP URL must not contain whitespace or control characters.")
    try:
        parsed = urlsplit(value)
        host = parsed.hostname
        _ = parsed.port
    except ValueError as error:
        raise ValueError(f"Invalid SERP URL: {value!r}.") from error
    if parsed.scheme.lower() not in {"http", "https"} or not host:
        raise ValueError(f"SERP URL must use http or https and include a host: {value!r}.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("SERP URL must not contain credentials.")

    normalized_host = host.rstrip(".").lower()
    if "%" in normalized_host:
        raise ValueError(f"SERP URL host must not contain percent-encoding: {value!r}.")
    if normalized_host == "localhost" or normalized_host.endswith(
        (".localhost", ".local", ".test", ".invalid", ".example", ".internal", ".home.arpa")
    ):
        raise ValueError(f"SERP URL must not target a local or reserved host: {value!r}.")
    try:
        address = ipaddress.ip_address(normalized_host)
    except ValueError:
        if re.fullmatch(r"[0-9.]+", normalized_host):
            raise ValueError(f"SERP URL contains a non-public IP address: {value!r}.") from None
    else:
        if not address.is_global:
            raise ValueError(f"SERP URL must not target a non-public IP address: {value!r}.")
