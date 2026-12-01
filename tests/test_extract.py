from packages.core.extract import extract_article_structure


def test_extract_title_description_and_headings():
    html = """
    <html>
      <head>
        <title>Sample Title</title>
        <meta name="description" content="Sample description" />
      </head>
      <body>
        <h1>Main</h1>
        <h2>Section A</h2>
        <h2>Section B</h2>
        <h3>Detail</h3>
      </body>
    </html>
    """
    article = extract_article_structure(html, url="https://example.com", lang="en", rank=1)
    assert article.title == "Sample Title"
    assert article.description == "Sample description"
    assert article.headings.h1 == ["Main"]
    assert article.headings.h2 == ["Section A", "Section B"]
    assert article.headings.h3 == ["Detail"]
