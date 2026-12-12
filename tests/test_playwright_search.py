from packages.core.playwright_search import (
    PlaywrightSearchClient,
    _cite_to_url,
    _unwrap_google_href,
)


def test_unwrap_google_href():
    assert (
        _unwrap_google_href("/url?q=https%3A%2F%2Fexample.com%2Ffa&sa=U")
        == "https://example.com/fa"
    )
    assert _unwrap_google_href("https://example.com/ok") == "https://example.com/ok"
    assert _unwrap_google_href("https://www.google.com/search?q=test") == ""


def test_unwrap_goto_uses_cite():
    href = "/goto?url=CAESZgHEIkXXMQtwHdJAK7WgAl5_vlvgQ"
    cite = "https://www.instagram.com › reel › DgrUDwGMEfD"
    assert _unwrap_google_href(href, cite) == "https://www.instagram.com/reel/DgrUDwGMEfD"
    assert _cite_to_url("https://gfivisa.com › https://gfivisa.com/page/") == "https://gfivisa.com/page"
    assert _cite_to_url("https://namaplan.com › renovationcost") == "https://namaplan.com/renovationcost"


def test_client_unavailable_without_enable():
    client = PlaywrightSearchClient(enabled=False)
    assert client.available is False


def test_default_engine_is_google():
    client = PlaywrightSearchClient()
    assert client.engine == "google"


def test_looks_blocked_ignores_serp_script_noise():
    html = '<html><script>enablejs(); "/sorry/index"</script><div id="rso"><h3>ok</h3></div></html>'
    assert PlaywrightSearchClient._looks_blocked(html, page_url="https://www.google.com/search?q=x") is False
    assert (
        PlaywrightSearchClient._looks_blocked("<html></html>", page_url="https://www.google.com/sorry/index")
        is True
    )
