from packages.core.models import SearchResult
from packages.core.search import select_top_results


def test_select_top_results_dedupes_domains():
    results = [
        SearchResult(title="a", url="https://www.a.com/1", rank=1, lang="fa"),
        SearchResult(title="a2", url="https://a.com/2", rank=2, lang="fa"),
        SearchResult(title="b", url="https://b.com/1", rank=3, lang="fa"),
        SearchResult(title="c", url="https://c.com/1", rank=4, lang="fa"),
        SearchResult(title="d", url="https://d.com/1", rank=5, lang="fa"),
        SearchResult(title="e", url="https://e.com/1", rank=6, lang="fa"),
        SearchResult(title="f", url="https://f.com/1", rank=7, lang="fa"),
    ]
    selected = select_top_results(results, lang="fa", limit=5)
    assert len(selected) == 5
    assert [item.rank for item in selected] == [1, 2, 3, 4, 5]
    domains = {item.url.split("/")[2].removeprefix("www.") for item in selected}
    assert domains == {"a.com", "b.com", "c.com", "d.com", "e.com"}
