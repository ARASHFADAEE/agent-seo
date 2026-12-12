from packages.core.models import SearchResult
from packages.core.playwright_search import (
    PlaywrightSearchClient,
    _cite_to_url,
    _fa_serp_polluted,
    _filter_fa_serp_results,
    _unwrap_google_href,
    parse_proxy_url,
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


def test_cite_truncation_stops_at_ellipsis():
    assert (
        _cite_to_url("https://digimaverix.com › how-much-does-it-cost-to-desi...")
        == "https://digimaverix.com"
    )
    assert _cite_to_url("https://www.digify.ir › ... › راه‌اندازی") == "https://www.digify.ir"
    assert _cite_to_url("https://7span.com › Blog") == "https://7span.com/Blog"


def test_filter_fa_serp_drops_english_junk():
    results = [
        SearchResult(title="64 Important Numbers", url="https://br.pinterest.com/pin/1", snippet="x", rank=1, lang="fa"),
        SearchResult(
            title="هزینه بازسازی خانه در سال 1405",
            url="https://atnasr.ir/articles/x",
            snippet="برآورد قیمت",
            rank=2,
            lang="fa",
        ),
        SearchResult(
            title="محاسبه آنلاین هزینه بازسازی",
            url="https://namaplan.com/renovationcost",
            snippet="نماپلان",
            rank=3,
            lang="fa",
        ),
    ]
    kept = _filter_fa_serp_results(results, "هزینه بازسازی خانه")
    assert [item.url for item in kept] == [
        "https://atnasr.ir/articles/x",
        "https://namaplan.com/renovationcost",
    ]
    assert _fa_serp_polluted(results) is False
    assert _fa_serp_polluted(results[:1]) is True


def test_client_unavailable_without_enable():
    client = PlaywrightSearchClient(enabled=False)
    assert client.available is False


def test_default_engine_is_google():
    client = PlaywrightSearchClient()
    assert client.engine == "google"


def test_parse_proxy_url():
    proxy = parse_proxy_url("socks5://alice:s3cret@proxy.example:443")
    assert proxy == {
        "server": "socks5://proxy.example:443",
        "username": "alice",
        "password": "s3cret",
    }
    assert parse_proxy_url("") is None


def test_looks_blocked_ignores_serp_script_noise():
    html = '<html><script>enablejs(); "/sorry/index"</script><div id="rso"><h3>ok</h3></div></html>'
    assert PlaywrightSearchClient._looks_blocked(html, page_url="https://www.google.com/search?q=x") is False
    assert (
        PlaywrightSearchClient._looks_blocked("<html></html>", page_url="https://www.google.com/sorry/index")
        is True
    )
