"""Static pages for the long-form articles in docs/articles/.

The articles are the launch artifact, so they must render without a Markdown
dependency, survive the subset they actually use (tables, quotes, lists, inline
emphasis), be escaped, and appear in the sitemap. The committed article doubles as a
fixture: the renderer must handle every construct it contains.
"""

import xml.etree.ElementTree as ET
from pathlib import Path

from src.reporting import article_pages, decision_pages
from src.reporting.article_pages import Article, markdown_to_html, parse_article

SITEMAP_NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
ROOT = Path(__file__).resolve().parent.parent


# --- the converter -----------------------------------------------------------------


def test_headings_paragraphs_and_inline_marks():
    html = markdown_to_html("# Title\n\nA **bold** and *italic* line with `int(0.7 / 0.1)`.\n\n## Next\n")

    assert "<h1>Title</h1>" in html
    assert "<p>A <strong>bold</strong> and <em>italic</em> line with <code>int(0.7 / 0.1)</code>.</p>" in html
    assert "<h2>Next</h2>" in html


def test_pipe_table_with_empty_header_cells():
    html = markdown_to_html("| | |\n|---|---|\n| Graded calls | 857 |\n| Hit rate | 54.3% |\n")

    assert html.count("<tr>") == 3  # header row + two body rows
    assert "<td>Graded calls</td><td>857</td>" in html
    assert "<th></th><th></th>" in html


def test_blockquote_bullets_rule_and_links():
    md = "> Numbers are from `x.jsonl`.\n> Updated daily.\n\n---\n\n- **2026-08-10, SNDK.** Wrong by 44 points.\n  Continued line.\n- Second item\n\nSee the [page](../predictions.html).\n"
    html = markdown_to_html(md)

    assert "<blockquote><p>Numbers are from <code>x.jsonl</code>. Updated daily.</p></blockquote>" in html
    assert "<hr />" in html
    assert "<li><strong>2026-08-10, SNDK.</strong> Wrong by 44 points. Continued line.</li>" in html
    assert "<li>Second item</li>" in html
    assert '<a href="../predictions.html">page</a>' in html


def test_html_in_source_is_escaped_and_asterisks_in_math_survive():
    html = markdown_to_html("x < y and <script>alert(1)</script>\n\n2 * 3 * 4\n")

    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "<p>2 * 3 * 4</p>" in html


# --- parsing + rendering ------------------------------------------------------------


def test_parse_article_reads_front_matter_and_slug(tmp_path):
    path = tmp_path / "01-some-piece.md"
    path.write_text("---\ntitle: A title\ndescription: One line.\ndate: 2026-12-05\n---\n\n# A title\n\nBody.\n")

    article = parse_article(path)

    assert article.slug == "some-piece"
    assert article.title == "A title"
    assert article.description == "One line."
    assert article.date == "2026-12-05"
    assert article.body_md.lstrip().startswith("# A title")


def test_parse_article_falls_back_to_heading_and_first_paragraph(tmp_path):
    path = tmp_path / "02-no-front-matter.md"
    path.write_text("# Heading here\n\n*Subtitle.*\n\nFirst real paragraph.\n")

    article = parse_article(path)

    assert article.title == "Heading here"
    assert article.description == "First real paragraph."
    assert article.date == ""


def test_render_article_page_has_chrome_canonical_and_body():
    article = Article(slug="piece", title="A piece", description="Desc", date="2026-12-05", body_md="# A piece\n\nHello **world**.\n")

    page = article_pages.render_article_page(article)

    assert "<title>A piece | Glasshouse Fund</title>" in page
    assert '<link rel="canonical" href="https://glasshousefund.com/articles/piece.html"' in page
    assert "<p>Hello <strong>world</strong>.</p>" in page
    assert 'href="../predictions.html"' in page  # nav is one level up
    assert 'class="active" href="../articles/"' in page


def test_export_writes_pages_and_index_and_skips_launch_notes(tmp_path):
    src = tmp_path / "docs"
    src.mkdir()
    (src / "01-first.md").write_text("---\ntitle: First\ndate: 2026-12-05\n---\n\n# First\n\nBody one.\n")
    (src / "01-launch-notes.md").write_text("# not a page\n")
    (src / "02-second.md").write_text("# Second\n\nBody two.\n")
    public = tmp_path / "public"

    slugs = article_pages.export(articles=article_pages.load_articles(src), public_dir=public)

    assert slugs == ["first", "second"]
    assert (public / "articles" / "first.html").exists()
    assert (public / "articles" / "second.html").exists()
    assert not (public / "articles" / "launch-notes.html").exists()
    index = (public / "articles" / "index.html").read_text()
    assert "2 pieces published" in index
    assert index.index('href="second.html"') < index.index('href="first.html"')  # newest first


def test_export_writes_index_even_with_no_articles(tmp_path):
    assert article_pages.export(articles=[], public_dir=tmp_path) == []
    assert (tmp_path / "articles" / "index.html").exists()


def test_the_committed_article_renders_every_construct_it_uses():
    """docs/articles/ is the fixture. Every table must survive as a table and nothing
    may fall through as a raw pipe or stray asterisk."""
    articles = article_pages.load_articles(ROOT / "docs" / "articles")
    assert articles, "no articles found"
    for a in articles:
        html = markdown_to_html(a.body_md)
        expected_tables = sum(1 for i, line in enumerate(a.body_md.splitlines()[:-1]) if line.startswith("|") and set(a.body_md.splitlines()[i + 1].replace("|", "").replace(":", "").strip()) <= {"-", " "} and a.body_md.splitlines()[i + 1].strip())
        assert html.count("<table>") == expected_tables, a.slug
        assert "<p>|" not in html, a.slug
        assert "**" not in html, a.slug
        assert "{{" not in html, a.slug


# --- sitemap -----------------------------------------------------------------------


def test_sitemap_includes_article_pages():
    entries = [
        {"date": "2026-07-10", "raw_decision": {"market_calls": [{"symbol": "AAPL"}]},
         "approved_trades": [], "executed_trades": []},
    ]
    xml = decision_pages.build_sitemap(entries, symbols=[], letters=None, articles=["first", "second"])
    root = ET.fromstring(xml)
    locs = {u.find("s:loc", SITEMAP_NS).text for u in root.findall("s:url", SITEMAP_NS)}

    assert "https://glasshousefund.com/articles/" in locs
    assert "https://glasshousefund.com/articles/first.html" in locs
    assert "https://glasshousefund.com/articles/second.html" in locs


def test_sitemap_omits_articles_when_none():
    entries = [
        {"date": "2026-07-10", "raw_decision": {"market_calls": [{"symbol": "AAPL"}]},
         "approved_trades": [], "executed_trades": []},
    ]
    assert "/articles/" not in decision_pages.build_sitemap(entries, symbols=[], letters=None, articles=None)
