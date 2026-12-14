from collections.abc import Callable

ContextFactory = Callable[..., object]


def capture_page(
    url: str,
    timeout_seconds: int = 30,
    context_factory: ContextFactory | None = None,
) -> tuple[str, str]:
    if timeout_seconds < 1:
        raise ValueError("timeout_seconds must be a positive integer.")
    if context_factory is None:
        from seleniumbase import DriverContext

        context_factory = DriverContext

    with context_factory(browser="chrome", headless=True) as driver:
        driver.set_page_load_timeout(timeout_seconds)
        driver.get(url)
        html = driver.page_source
        final_url = driver.current_url
    if not isinstance(html, str) or not isinstance(final_url, str):
        raise RuntimeError("SeleniumBase returned invalid page data.")
    return html, final_url
