"""Prerender the long-form articles in ``docs/articles/`` to static pages.

The articles are the project's write-ups (calibration, ops retro, ...). They are
authored as Markdown in the repository so they review like code; this module turns
each ``docs/articles/NN-slug.md`` into ``/articles/<slug>.html`` plus an
``/articles/`` index, in the site chrome from ``decision_pages``, every daily cycle.

There is deliberately no Markdown dependency: the articles use a small, known subset
(headings, paragraphs, pipe tables, blockquotes, bullet lists, rules, and inline
bold / italic / code / links), and a hundred lines of converter is cheaper than a
package the daily runner would have to install for one page. Anything outside that
subset renders as a paragraph, visibly, rather than failing the export.

Front matter is optional: a leading ``---`` block of ``key: value`` lines may set
``title``, ``description``, ``date`` and ``slug``. Files whose name contains
``launch-notes`` are not pages (they hold the posting copy for a piece).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html import escape
from pathlib import Path

from src.reporting.decision_pages import PUBLIC_DIR, SITE, _fmt_date, _shell
from src.utils.logger import get_logger

logger = get_logger(__name__)

ARTICLES_DIR = Path("docs") / "articles"

_FRONT_MATTER_RE = re.compile(r"\A---\n(.*?)\n---\n", re.S)
_HEADING_RE = re.compile(r"^(#{1,3})\s+(.*)$")
_TABLE_SEP_RE = re.compile(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?$")
_BULLET_RE = re.compile(r"^[-*]\s+(.*)$")
_INLINE_CODE_RE = re.compile(r"`([^`]+)`")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
_ITALIC_RE = re.compile(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])")
_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")


@dataclass
class Article:
    slug: str
    title: str
    description: str
    date: str
    body_md: str
    meta: dict[str, str] = field(default_factory=dict)


def _inline(text: str) -> str:
    """Escape, then apply the inline subset. Code spans are protected first so their
    contents are not read as emphasis."""
    text = escape(text, quote=False)
    codes: list[str] = []

    def _stash(m: re.Match) -> str:
        codes.append(f"<code>{m.group(1)}</code>")
        return f"\x00{len(codes) - 1}\x00"

    text = _INLINE_CODE_RE.sub(_stash, text)
    text = _LINK_RE.sub(lambda m: f'<a href="{m.group(2)}">{m.group(1)}</a>', text)
    text = _BOLD_RE.sub(r"<strong>\1</strong>", text)
    text = _ITALIC_RE.sub(r"<em>\1</em>", text)
    return re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], text)


def _cells(line: str) -> list[str]:
    inner = line.strip()
    if inner.startswith("|"):
        inner = inner[1:]
    if inner.endswith("|"):
        inner = inner[:-1]
    return [c.strip() for c in inner.split("|")]


def _table(lines: list[str]) -> str:
    header = _cells(lines[0])
    rows = [_cells(line) for line in lines[2:]]
    thead = "".join(f"<th>{_inline(c)}</th>" for c in header)
    tbody = "".join(
        "<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in row) + "</tr>" for row in rows
    )
    return f"<table><thead><tr>{thead}</tr></thead><tbody>{tbody}</tbody></table>"


def markdown_to_html(md: str) -> str:
    """Convert the article Markdown subset to HTML. Block-level: headings (h1-h3),
    pipe tables, blockquotes, bullet lists, horizontal rules, paragraphs."""
    out: list[str] = []
    lines = md.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        if stripped in {"---", "***"}:
            out.append("<hr />")
            i += 1
            continue
        if m := _HEADING_RE.match(stripped):
            level = len(m.group(1))
            out.append(f"<h{level}>{_inline(m.group(2).strip())}</h{level}>")
            i += 1
            continue
        if stripped.startswith("|") and i + 1 < len(lines) and _TABLE_SEP_RE.match(lines[i + 1].strip()):
            block = [stripped, lines[i + 1].strip()]
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                block.append(lines[i].strip())
                i += 1
            out.append(_table(block))
            continue
        if stripped.startswith(">"):
            quote: list[str] = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quote.append(lines[i].strip()[1:].strip())
                i += 1
            out.append(f"<blockquote><p>{_inline(' '.join(q for q in quote if q))}</p></blockquote>")
            continue
        if _BULLET_RE.match(stripped):
            items: list[str] = []
            while i < len(lines) and (m := _BULLET_RE.match(lines[i].strip())):
                item = [m.group(1)]
                i += 1
                # continuation lines of the same bullet are indented
                while i < len(lines) and lines[i].startswith("  ") and lines[i].strip() and not _BULLET_RE.match(lines[i].strip()):
                    item.append(lines[i].strip())
                    i += 1
                items.append(f"<li>{_inline(' '.join(item))}</li>")
            out.append("<ul>" + "".join(items) + "</ul>")
            continue
        para: list[str] = [stripped]
        i += 1
        while i < len(lines):
            nxt = lines[i].strip()
            if (
                not nxt
                or nxt in {"---", "***"}
                or _HEADING_RE.match(nxt)
                or nxt.startswith(">")
                or nxt.startswith("|")
                or _BULLET_RE.match(nxt)
            ):
                break
            para.append(nxt)
            i += 1
        out.append(f"<p>{_inline(' '.join(para))}</p>")
    return "\n".join(out)


def _slug_from_name(name: str) -> str:
    stem = Path(name).stem
    return re.sub(r"^\d+-", "", stem)


def parse_article(path: Path) -> Article:
    text = path.read_text(encoding="utf-8")
    meta: dict[str, str] = {}
    if m := _FRONT_MATTER_RE.match(text):
        for raw in m.group(1).splitlines():
            if ":" in raw:
                k, v = raw.split(":", 1)
                meta[k.strip()] = v.strip()
        text = text[m.end():]
    title = meta.get("title")
    if not title:
        for line in text.splitlines():
            if hm := _HEADING_RE.match(line.strip()):
                if len(hm.group(1)) == 1:
                    title = hm.group(2).strip()
                    break
    title = title or path.stem
    description = meta.get("description") or ""
    if not description:
        for block in text.split("\n\n"):
            b = block.strip()
            if b and not b.startswith(("#", ">", "|", "-", "*")):
                description = " ".join(b.split())[:300]
                break
    return Article(
        slug=meta.get("slug") or _slug_from_name(path.name),
        title=title,
        description=description,
        date=meta.get("date", ""),
        body_md=text,
        meta=meta,
    )


def load_articles(articles_dir: Path | None = None) -> list[Article]:
    """All renderable articles, in filename order (the numeric prefix is the series
    order). Launch-notes files are companions, not pages."""
    directory = articles_dir or ARTICLES_DIR
    if not directory.exists():
        return []
    paths = sorted(p for p in directory.glob("*.md") if "launch-notes" not in p.name)
    return [parse_article(p) for p in paths]


def render_article_page(article: Article) -> str:
    html = markdown_to_html(article.body_md)
    dated = f"<p class=\"lede\">{escape(_fmt_date(article.date))}</p>" if article.date else ""
    body = f"""    <div class="eyebrow">Writing</div>
{dated}
    <article class="prose">
{html}
    </article>
    <div class="pager">
      <span><a href="./">← All writing</a></span>
      <span><a href="../predictions.html">Prediction accuracy →</a></span>
    </div>
"""
    return _shell(
        title=f"{article.title} | Glasshouse Fund",
        description=article.description or article.title,
        canonical=f"{SITE}/articles/{article.slug}.html",
        body=body,
        active="articles/",
    )


def render_index(articles: list[Article]) -> str:
    items = []
    for a in reversed(articles):  # newest (highest number) first
        sub = _fmt_date(a.date) if a.date else ""
        items.append(
            f'<li><a href="{a.slug}.html">{escape(a.title)}</a>'
            f'<div class="sub">{escape(sub)}{" · " if sub and a.description else ""}{escape(a.description)}</div></li>'
        )
    count = len(articles)
    body = f"""    <div class="eyebrow">Writing</div>
    <h1>What running this fund taught me</h1>
    <p class="lede">Long-form write-ups from the project: what the scored predictions
    actually show, what broke in production, and how the system is built.
    {count} piece{"" if count == 1 else "s"} published.</p>
    <ul class="dlist">{"".join(items)}</ul>
"""
    return _shell(
        title="Writing | Glasshouse Fund",
        description=(
            "Essays from an autonomous AI fund that scores its own predictions: "
            "calibration results, production incidents, and architecture."
        ),
        canonical=f"{SITE}/articles/",
        body=body,
        active="articles/",
    )


def export(
    articles: list[Article] | None = None,
    public_dir: Path | None = None,
) -> list[str]:
    """Write /articles/<slug>.html and /articles/index.html. Returns the slugs.

    The index is always written so ``/articles/`` never 404s."""
    public_dir = public_dir or PUBLIC_DIR
    entries = articles if articles is not None else load_articles()

    out_dir = public_dir / "articles"
    out_dir.mkdir(parents=True, exist_ok=True)
    for article in entries:
        (out_dir / f"{article.slug}.html").write_text(render_article_page(article), encoding="utf-8")
    (out_dir / "index.html").write_text(render_index(entries), encoding="utf-8")
    logger.info("Prerendered %d article pages", len(entries))
    return [a.slug for a in entries]
