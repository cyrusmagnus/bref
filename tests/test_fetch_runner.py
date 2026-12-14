import time
from collections import Counter
from threading import Lock

from bref.fetch.config import FetchConfig
from bref.fetch.input import FetchJob
from bref.fetch.runner import run_fetch


def _job(url):
    return FetchJob(url=url, html_path="data/html/test.html", sources=[])


def test_runner_retries_failed_pages_and_continues_after_final_failure():
    jobs = [_job("https://example.com/a"), _job("https://example.com/b")]
    calls = Counter()

    def capture(url, timeout_seconds):
        calls[url] += 1
        if url.endswith("/a") and calls[url] < 3:
            raise TimeoutError("slow")
        if url.endswith("/b"):
            raise RuntimeError("failed")
        return "<html>a</html>", url

    results = run_fetch(jobs, FetchConfig(workers=2, attempts=3), capture=capture)

    assert calls == {"https://example.com/a": 3, "https://example.com/b": 3}
    assert results[0].status == "success"
    assert results[0].html == "<html>a</html>"
    assert results[0].attempts == 3
    assert results[1].status == "failed"
    assert results[1].attempts == 3
    assert results[1].error == "RuntimeError"


def test_runner_never_exceeds_worker_limit():
    jobs = [_job(f"https://example.com/{index}") for index in range(6)]
    lock = Lock()
    active = 0
    maximum = 0

    def capture(url, timeout_seconds):
        nonlocal active, maximum
        with lock:
            active += 1
            maximum = max(maximum, active)
        time.sleep(0.02)
        with lock:
            active -= 1
        return "<html></html>", url

    results = run_fetch(jobs, FetchConfig(workers=2, attempts=1), capture=capture)

    assert len(results) == 6
    assert maximum == 2


def test_runner_is_sequential_with_one_worker():
    jobs = [_job(f"https://example.com/{index}") for index in range(3)]
    active = 0
    maximum = 0

    def capture(url, timeout_seconds):
        nonlocal active, maximum
        active += 1
        maximum = max(maximum, active)
        time.sleep(0.01)
        active -= 1
        return "<html></html>", url

    run_fetch(jobs, FetchConfig(workers=1, attempts=1), capture=capture)

    assert maximum == 1
