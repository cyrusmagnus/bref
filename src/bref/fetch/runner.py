from collections.abc import Callable, Iterable
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass
from itertools import repeat

from bref.fetch.browser import capture_page
from bref.fetch.config import FetchConfig
from bref.fetch.input import FetchJob, SerpSource

CaptureFunction = Callable[..., tuple[str, str]]
_DEFAULT_TIMEOUT_SECONDS = 30


@dataclass(frozen=True)
class FetchResult:
    url: str
    html_path: str
    sources: list[SerpSource]
    status: str
    attempts: int
    final_url: str | None
    error: str | None
    html: str | None


def run_fetch(
    jobs: Iterable[FetchJob],
    config: FetchConfig,
    capture: CaptureFunction | None = None,
    timeout_seconds: int = _DEFAULT_TIMEOUT_SECONDS,
) -> list[FetchResult]:
    job_list = list(jobs)
    if not job_list:
        return []
    if timeout_seconds < 1:
        raise ValueError("timeout_seconds must be a positive integer.")

    worker = capture or _capture_page
    executor_type = ThreadPoolExecutor if capture is not None else ProcessPoolExecutor
    with executor_type(max_workers=config.workers) as executor:
        return list(
            executor.map(
                _fetch_one,
                job_list,
                repeat(config.attempts),
                repeat(timeout_seconds),
                repeat(worker),
            )
        )


def _capture_page(url: str, timeout_seconds: int) -> tuple[str, str]:
    return capture_page(url, timeout_seconds=timeout_seconds)


def _fetch_one(
    job: FetchJob,
    attempts_limit: int,
    timeout_seconds: int,
    capture: CaptureFunction,
) -> FetchResult:
    last_error: str | None = None
    for attempt in range(1, attempts_limit + 1):
        try:
            html, final_url = capture(job.url, timeout_seconds)
        except Exception as error:  # noqa: BLE001 - retry each ordinary per-page browser failure
            last_error = type(error).__name__
            continue
        return FetchResult(
            url=job.url,
            html_path=job.html_path,
            sources=job.sources,
            status="success",
            attempts=attempt,
            final_url=final_url,
            error=None,
            html=html,
        )
    return FetchResult(
        url=job.url,
        html_path=job.html_path,
        sources=job.sources,
        status="failed",
        attempts=attempts_limit,
        final_url=None,
        error=last_error,
        html=None,
    )
