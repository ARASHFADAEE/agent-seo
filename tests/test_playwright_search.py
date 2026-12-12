from packages.core.playwright_search import PlaywrightSearchClient, _unwrap_google_href


def test_unwrap_google_href():
    assert (
        _unwrap_google_href("/url?q=https%3A%2F%2Fexample.com%2Ffa&sa=U")
        == "https://example.com/fa"
    )
    assert _unwrap_google_href("https://example.com/ok") == "https://example.com/ok"
    assert _unwrap_google_href("https://www.google.com/search?q=test") == ""


def test_client_unavailable_without_enable():
    client = PlaywrightSearchClient(enabled=False)
    assert client.available is False


def test_default_engine_is_google():
    client = PlaywrightSearchClient()
    assert client.engine == "google"
