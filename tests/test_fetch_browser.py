from bref.fetch.browser import capture_page


class FakeDriver:
    def __init__(self):
        self.timeout = None
        self.visited = None
        self.page_source = "<html><body>rendered</body></html>"

    def set_page_load_timeout(self, timeout):
        self.timeout = timeout

    def get(self, url):
        self.visited = url
        self.current_url = getattr(self, "redirect_url", url)


class FakeContext:
    def __init__(self, driver):
        self.driver = driver
        self.closed = False

    def __enter__(self):
        return self.driver

    def __exit__(self, exc_type, exc_value, traceback):
        self.closed = True


def test_capture_page_returns_rendered_dom_and_closes_session():
    driver = FakeDriver()
    context = FakeContext(driver)

    html, final_url = capture_page(
        "https://example.com",
        context_factory=lambda **kwargs: context,
    )

    assert driver.timeout == 30
    assert driver.visited == "https://example.com"
    assert html == "<html><body>rendered</body></html>"
    assert final_url == "https://example.com"
    assert context.closed


def test_capture_page_returns_redirected_url():
    driver = FakeDriver()
    driver.redirect_url = "https://example.com/final"
    context = FakeContext(driver)

    _, final_url = capture_page(
        "https://example.com/start",
        context_factory=lambda **kwargs: context,
    )

    assert final_url == "https://example.com/final"
    assert context.closed
