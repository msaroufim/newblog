#!/usr/bin/env python3
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
import html
from pathlib import Path
import re
import shutil
from typing import Any

from jinja2 import Environment, select_autoescape
import markdown
import yaml


ROOT = Path(__file__).parent
OUT = ROOT / "_site"

SITE_TITLE = "Mark Saroufim"
SITE_DESCRIPTION = "Cofounder at Core Automation, cofounder of GPU MODE, and PyTorch maintainer."
MARKDOWN_EXTENSIONS = ["extra", "codehilite"]

NAV_LINKS = (
    ("Home", "/"),
    ("Writing", "/blog/"),
    ("Talks", "/talks/"),
    ("Bookshelf", "/bookshelf/"),
)

SOCIAL_LINKS = (
    ("GitHub", "https://github.com/msaroufim"),
    ("X", "https://x.com/marksaroufim"),
    ("YouTube", "https://youtube.com/marksaroufim"),
    ("Substack", "https://marksaroufim.substack.com/"),
)

POST_FILENAME_RE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})-(.+)\.md$")
LEADING_H1_RE = re.compile(r"^\s*<h1[^>]*>(.*?)</h1>\s*", re.S | re.I)
STANDALONE_PAGES = ("optimizer.html", "gpu-scheduling.html")


def parse_link_item(line: str) -> LinkItem | None:
    s = line.lstrip()
    if not (s.startswith("- [") or s.startswith("* [")):
        return None
    # Walk balanced [...] for the link title.
    depth = 0
    title_end = -1
    for i in range(2, len(s)):
        ch = s[i]
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                title_end = i
                break
    if title_end == -1 or title_end + 1 >= len(s) or s[title_end + 1] != "(":
        return None
    # Walk balanced (...) for the URL.
    p_depth = 0
    url_end = -1
    for i in range(title_end + 1, len(s)):
        ch = s[i]
        if ch == "(":
            p_depth += 1
        elif ch == ")":
            p_depth -= 1
            if p_depth == 0:
                url_end = i
                break
    if url_end == -1:
        return None
    return LinkItem(
        title=s[3:title_end].strip(),
        url=s[title_end + 2 : url_end].strip(),
        tail=s[url_end + 1 :].strip(),
    )


@dataclass(frozen=True)
class Post:
    title: str
    slug: str
    published_at: date
    url: str
    output_path: Path
    raw_body: str
    body_html: str
    description: str
    has_math: bool
    has_code: bool


@dataclass(frozen=True)
class LinkItem:
    title: str
    url: str
    tail: str


BASE_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{{ page_title }}</title>
  <meta name="description" content="{{ description }}">
  <link rel="icon" type="image/png" sizes="32x32" href="/assets/images/favicon-32x32.png">
  <link rel="icon" type="image/png" sizes="16x16" href="/assets/images/favicon-16x16.png">
  <link rel="shortcut icon" href="/assets/images/favicon.ico">
  <script>(()=>{try{const t=localStorage.getItem('theme');if(t==='dark'||t==='light')document.documentElement.dataset.theme=t;}catch{}})();</script>
  <link rel="stylesheet" href="/assets/css/main.css">
  {%- if has_code %}
  <link rel="stylesheet" href="/assets/css/syntax.css">
  {%- endif %}
  {%- if has_math %}
  <script defer src="https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-chtml.js"></script>
  {%- endif %}
</head>
<body>
  <div class="site">
    <header class="site-header">
      <a class="site-brand" href="/">
        <img class="site-avatar" src="/assets/images/logo.png" alt="" width="26" height="26">
        <span>{{ site_title }}</span>
      </a>
      <nav class="site-nav" aria-label="Primary">
        {%- for label, href in nav_links %}
        <a href="{{ href }}"{% if href == active_nav %} aria-current="page"{% endif %}>{{ label }}</a>
        {%- endfor %}
        <button class="theme-toggle" id="theme-toggle" type="button" aria-label="Toggle color theme" title="Toggle light/dark mode">
          <svg class="icon-sun" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>
          <svg class="icon-moon" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>
        </button>
      </nav>
    </header>
    <main class="site-main">
{{ content | safe }}
    </main>
    <footer class="site-footer">
      <span>{{ site_title }}</span>
      <nav class="footer-links" aria-label="Social">
        {%- for label, href in social_links %}
        <a href="{{ href }}"{% if href.startswith('http') %} target="_blank" rel="noopener noreferrer"{% endif %}>{{ label }}</a>
        {%- endfor %}
      </nav>
    </footer>
  </div>
  <script>(()=>{const b=document.getElementById('theme-toggle');if(!b)return;b.addEventListener('click',()=>{const r=document.documentElement;const dark=r.dataset.theme==='dark'||(!r.dataset.theme&&matchMedia('(prefers-color-scheme: dark)').matches);const next=dark?'light':'dark';r.dataset.theme=next;try{localStorage.setItem('theme',next);}catch{}});})();</script>
</body>
</html>
"""

BOOKSHELF_SCRIPT = """<script>
(() => {
  const input = document.getElementById('bookshelf-search');
  const countEl = document.getElementById('bookshelf-count');
  const emptyEl = document.getElementById('bookshelf-empty');
  if (!input || !countEl) return;

  const sections = Array.from(document.querySelectorAll('.alpha-section')).map((section) => ({
    section,
    items: Array.from(section.querySelectorAll('li')).map((li) => ({
      li,
      key: (li.textContent || '').toLowerCase(),
    })),
  }));
  const total = sections.reduce((sum, group) => sum + group.items.length, 0);

  input.addEventListener('input', () => {
    const q = input.value.trim().toLowerCase();
    let visible = 0;
    for (let i = 0; i < sections.length; i++) {
      const group = sections[i];
      let groupVisible = 0;
      for (let j = 0; j < group.items.length; j++) {
        const item = group.items[j];
        const match = q === '' || item.key.includes(q);
        item.li.classList.toggle('is-hidden', !match);
        if (match) groupVisible++;
      }
      group.section.classList.toggle('is-hidden', groupVisible === 0);
      visible += groupVisible;
    }
    countEl.textContent = q === '' ? `${total} books` : `${visible} of ${total}`;
    if (emptyEl) emptyEl.classList.toggle('is-hidden', visible > 0);
  });
})();
</script>"""


JINJA_ENV = Environment(autoescape=select_autoescape(["html", "xml"]))
TEMPLATE = JINJA_ENV.from_string(BASE_TEMPLATE)


def e(text: str) -> str:
    return html.escape(text, quote=True)


def split_front_matter(text: str) -> tuple[dict[str, Any], str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return {}, text
    meta = yaml.safe_load(text[4:end]) or {}
    return meta, text[end + 5 :]


def render_markdown(text: str) -> str:
    return markdown.markdown(text, extensions=MARKDOWN_EXTENSIONS)


def strip_html(raw_html: str) -> str:
    plain = re.sub(r"<[^>]+>", " ", raw_html)
    return re.sub(r"\s+", " ", html.unescape(plain)).strip()


def summarize(raw_html: str, limit: int = 160) -> str:
    plain = strip_html(raw_html)
    if len(plain) <= limit:
        return plain
    return plain[:limit].rsplit(" ", 1)[0] + "..."


def has_latex_math(raw_md: str) -> bool:
    return any(tok in raw_md for tok in ("\\\\(", "\\(", "$$", "\\\\[", "\\["))


def normalize_heading(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", strip_html(text).lower())


def clean_post_body(body_html: str, post_title: str) -> str:
    match = LEADING_H1_RE.match(body_html)
    if match:
        h1_inner = match.group(1)
        if normalize_heading(h1_inner) == normalize_heading(post_title):
            body_html = body_html[match.end() :]
    # Demote any remaining body <h1> so every page keeps strictly one <h1>.
    body_html = re.sub(r"<h1([^>]*)>", r"<h2\1>", body_html, flags=re.I)
    body_html = re.sub(r"</h1>", "</h2>", body_html, flags=re.I)
    return body_html


def parse_sections(body: str) -> tuple[str, list[tuple[str, list[LinkItem]]]]:
    intro_lines: list[str] = []
    sections: list[tuple[str, list[LinkItem]]] = []
    current_heading: str | None = None
    current_items: list[LinkItem] = []

    for line in body.splitlines():
        if line.startswith("## "):
            if current_heading is not None:
                sections.append((current_heading, current_items))
            current_heading = line[3:].strip()
            current_items = []
            continue

        if current_heading is None:
            intro_lines.append(line)
        else:
            item = parse_link_item(line)
            if item is not None:
                current_items.append(item)

    if current_heading is not None:
        sections.append((current_heading, current_items))

    return "\n".join(intro_lines).strip(), sections


def link_attrs(url: str) -> str:
    if url.startswith("http://") or url.startswith("https://"):
        return f'href="{e(url)}" target="_blank" rel="noopener noreferrer"'
    return f'href="{e(url)}"'


def render_page(
    *,
    title: str | None,
    content: str,
    active_nav: str,
    description: str = SITE_DESCRIPTION,
    has_code: bool = False,
    has_math: bool = False,
) -> str:
    page_title = f"{title} · {SITE_TITLE}" if title else SITE_TITLE
    return TEMPLATE.render(
        page_title=page_title,
        site_title=SITE_TITLE,
        description=description,
        nav_links=NAV_LINKS,
        social_links=SOCIAL_LINKS,
        active_nav=active_nav,
        content=content,
        has_code=has_code,
        has_math=has_math,
    )


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def load_posts() -> list[Post]:
    posts: list[Post] = []
    for path in sorted((ROOT / "_posts").glob("*.md")):
        match = POST_FILENAME_RE.match(path.name)
        if not match:
            continue
        year, month, day, slug = match.groups()
        published_at = date(int(year), int(month), int(day))
        meta, raw_body = split_front_matter(path.read_text(encoding="utf-8"))
        title = str(meta.get("title") or slug.replace("-", " "))
        raw_html = render_markdown(raw_body)
        cleaned_html = clean_post_body(raw_html, title)
        url = f"/{published_at:%Y}/{published_at:%m}/{published_at:%d}/{slug}.html"
        posts.append(
            Post(
                title=title,
                slug=slug,
                published_at=published_at,
                url=url,
                output_path=OUT / f"{published_at:%Y}" / f"{published_at:%m}" / f"{published_at:%d}" / f"{slug}.html",
                raw_body=raw_body,
                body_html=cleaned_html,
                description=summarize(cleaned_html) or SITE_DESCRIPTION,
                has_math=has_latex_math(raw_body),
                has_code='class="codehilite"' in cleaned_html,
            )
        )
    posts.sort(key=lambda post: (post.published_at, post.slug), reverse=True)
    return posts


def build_home() -> None:
    _, body = split_front_matter((ROOT / "index.md").read_text(encoding="utf-8"))
    intro_md, sections = parse_sections(body)
    intro_html = render_markdown(intro_md)
    # Attach hero-lead class to the opening paragraph.
    intro_html = re.sub(r"^<p>", '<p class="hero-lead">', intro_html, count=1)

    social_row = "".join(
        f'<a {link_attrs(href)}>{e(label)}</a>' for label, href in SOCIAL_LINKS
    )

    parts: list[str] = [
        f'      <section class="hero">\n'
        f'        <h1 class="hero-title">{e(SITE_TITLE)}</h1>\n'
        f'        {intro_html}\n'
        f'        <div class="hero-links">{social_row}</div>\n'
        f'      </section>'
    ]

    for heading, items in sections:
        rows = []
        for item in items:
            desc = item.tail.lstrip("—–- ").strip()
            desc_html = f'<span class="entry-desc">{e(desc)}</span>' if desc else ""
            rows.append(
                f'          <li class="entry-row">'
                f'<span class="entry-main"><a class="entry-title" {link_attrs(item.url)}>{e(item.title)}</a>{desc_html}</span>'
                f'</li>'
            )
        parts.append(
            '      <section>\n'
            f'        <h2 class="section-label"><span>{e(heading)}</span></h2>\n'
            '        <ul class="entry-list">\n' + "\n".join(rows) + "\n        </ul>\n      </section>"
        )

    write_text(
        OUT / "index.html",
        render_page(title=None, content="\n".join(parts), active_nav="/"),
    )


def build_blog(posts_by_url: dict[str, Post]) -> None:
    meta, body = split_front_matter((ROOT / "blog.md").read_text(encoding="utf-8"))
    title = str(meta.get("title") or "Writing")
    intro_md, sections = parse_sections(body)
    intro_html = re.sub(r"^<p>", '<p class="page-lead">', render_markdown(intro_md), count=1)

    grouped: dict[str, list[tuple[str, str, str, str]]] = defaultdict(list)
    year_order: list[str] = []

    for _, items in sections:
        for item in items:
            post = posts_by_url.get(item.url)
            if post is not None:
                year_key = str(post.published_at.year)
                date_label = post.published_at.strftime("%b %d")
                tag = ""
                display_title = item.title
            elif item.url == "/optimizer/":
                year_key = "2026"
                date_label = "Interactive"
                tag = "AI" if "[AI]" in item.title else ""
                display_title = item.title.replace(" [AI]", "").strip()
            else:
                year_key = "Other"
                date_label = ""
                tag = ""
                display_title = item.title

            if year_key not in grouped:
                year_order.append(year_key)
            grouped[year_key].append((display_title, item.url, date_label, tag))

    groups_html: list[str] = []
    for year_key in year_order:
        rows = []
        for display_title, url, date_label, tag in grouped[year_key]:
            tag_html = f'<span class="entry-tag">{e(tag)}</span>' if tag else ""
            meta_html = f'<span class="entry-meta">{e(date_label)}</span>' if date_label else ""
            rows.append(
                f'            <li class="entry-row">'
                f'<span class="entry-main"><a class="entry-title" {link_attrs(url)}>{e(display_title)}</a>{tag_html}</span>'
                f'{meta_html}</li>'
            )
        groups_html.append(
            '        <div class="year-group">\n'
            f'          <div class="year-label">{e(year_key)}</div>\n'
            '          <ul class="year-entries">\n' + "\n".join(rows) + "\n          </ul>\n        </div>"
        )

    content = (
        f'      <header class="page-intro">\n        <h1>{e(title)}</h1>\n        {intro_html}\n      </header>\n'
        '      <section aria-label="Archive">\n' + "\n".join(groups_html) + "\n      </section>"
    )
    write_text(
        OUT / "blog" / "index.html",
        render_page(title=title, content=content, active_nav="/blog/"),
    )


def build_talks() -> None:
    meta, body = split_front_matter((ROOT / "talks.md").read_text(encoding="utf-8"))
    title = str(meta.get("title") or "Talks")
    intro_md, sections = parse_sections(body)
    intro_html = re.sub(r"^<p>", '<p class="page-lead">', render_markdown(intro_md), count=1)

    parts: list[str] = [
        f'      <header class="page-intro">\n        <h1>{e(title)}</h1>\n        {intro_html}\n      </header>'
    ]

    for heading, items in sections:
        rows = []
        for item in items:
            if heading == "Channels":
                desc = item.tail.lstrip("—–- ").strip()
                desc_html = f'<span class="entry-desc">{e(desc)}</span>' if desc else ""
                rows.append(
                    f'          <li class="entry-row">'
                    f'<span class="entry-main"><a class="entry-title" {link_attrs(item.url)}>{e(item.title)}</a>{desc_html}</span>'
                    f'</li>'
                )
            else:
                venue = item.tail.lstrip("·—–- ").strip()
                meta_html = f'<span class="entry-meta">{e(venue)}</span>' if venue else ""
                rows.append(
                    f'          <li class="entry-row">'
                    f'<span class="entry-main"><a class="entry-title" {link_attrs(item.url)}>{e(item.title)}</a></span>'
                    f'{meta_html}</li>'
                )
        parts.append(
            '      <section>\n'
            f'        <h2 class="section-label"><span>{e(heading)}</span></h2>\n'
            '        <ul class="entry-list">\n' + "\n".join(rows) + "\n        </ul>\n      </section>"
        )

    write_text(
        OUT / "talks" / "index.html",
        render_page(title=title, content="\n".join(parts), active_nav="/talks/"),
    )


def build_bookshelf() -> None:
    meta, body = split_front_matter((ROOT / "bookshelf.md").read_text(encoding="utf-8"))
    title = str(meta.get("title") or "Bookshelf")

    intro_lines: list[str] = []
    books: list[LinkItem] = []
    for line in body.splitlines():
        item = parse_link_item(line)
        if item is not None:
            books.append(LinkItem(title=item.title, url=item.url, tail=""))
        elif not books:
            intro_lines.append(line)

    intro_html = re.sub(r"^<p>", '<p class="page-lead">', render_markdown("\n".join(intro_lines).strip()), count=1)

    books.sort(key=lambda b: b.title.casefold())
    grouped: dict[str, list[LinkItem]] = defaultdict(list)
    for book in books:
        first = book.title[0].upper() if book.title else "#"
        letter = first if "A" <= first <= "Z" else "#"
        grouped[letter].append(book)

    letters = (["#"] if "#" in grouped else []) + [ch for ch in sorted(grouped) if ch != "#"]
    alpha_nav = "".join(f'<a href="#letter-{("num" if ch == "#" else ch)}">{e(ch)}</a>' for ch in letters)

    sections_html: list[str] = []
    for ch in letters:
        anchor = "letter-num" if ch == "#" else f"letter-{ch}"
        items_html = "\n".join(
            f'            <li><a {link_attrs(b.url)}>{e(b.title)}</a></li>'
            for b in grouped[ch]
        )
        sections_html.append(
            f'        <section class="alpha-section">\n'
            f'          <div class="alpha-letter" id="{anchor}">{e(ch)}</div>\n'
            f'          <ul class="book-list">\n{items_html}\n          </ul>\n'
            f'        </section>'
        )

    content = (
        f'      <header class="page-intro">\n        <h1>{e(title)}</h1>\n        {intro_html}\n      </header>\n'
        f'      <div class="bookshelf-controls">\n'
        f'        <input id="bookshelf-search" class="bookshelf-search" type="search" '
        f'placeholder="Filter {len(books)} books by title..." aria-label="Filter books by title" autocomplete="off">\n'
        f'        <span id="bookshelf-count" class="bookshelf-count">{len(books)} books</span>\n'
        f'      </div>\n'
        f'      <nav class="alpha-nav" aria-label="Jump to letter">{alpha_nav}</nav>\n'
        f'      <div id="bookshelf-list">\n' + "\n".join(sections_html) + "\n      </div>\n"
        f'      <p id="bookshelf-empty" class="bookshelf-empty is-hidden">No matching books.</p>\n'
        f'      {BOOKSHELF_SCRIPT}'
    )

    write_text(
        OUT / "bookshelf" / "index.html",
        render_page(title=title, content=content, active_nav="/bookshelf/"),
    )


def build_posts(posts: list[Post]) -> None:
    # Chronological list of real blog posts (exclude the 1984 about-me stub from pager).
    blog_posts = [p for p in posts if p.slug != "about-me"]
    idx_by_url = {p.url: i for i, p in enumerate(blog_posts)}

    for post in posts:
        date_html = ""
        if post.slug != "about-me":
            date_html = (
                f'<time class="post-date" datetime="{post.published_at.isoformat()}">'
                f'{post.published_at.strftime("%B %-d, %Y")}</time>'
            )

        pager_html = ""
        idx = idx_by_url.get(post.url)
        if idx is not None:
            newer = blog_posts[idx - 1] if idx > 0 else None
            older = blog_posts[idx + 1] if idx + 1 < len(blog_posts) else None
            left = (
                f'<a class="pager-prev" href="{e(older.url)}">'
                f'<span class="pager-dir">&larr; Older</span>'
                f'<span class="pager-title">{e(older.title)}</span></a>'
                if older
                else "<span></span>"
            )
            right = (
                f'<a class="pager-next" href="{e(newer.url)}">'
                f'<span class="pager-dir">Newer &rarr;</span>'
                f'<span class="pager-title">{e(newer.title)}</span></a>'
                if newer
                else "<span></span>"
            )
            pager_html = f'\n      <nav class="post-pager" aria-label="Post navigation">{left}{right}</nav>'

        content = (
            '      <article class="post">\n'
            '        <a class="back-link" href="/blog/">&larr; Writing</a>\n'
            '        <header class="post-header">\n'
            f'          <h1>{e(post.title)}</h1>\n'
            f'          {date_html}\n'
            '        </header>\n'
            f'        <div class="post-body">\n{post.body_html}\n        </div>'
            f'{pager_html}\n'
            '      </article>'
        )

        write_text(
            post.output_path,
            render_page(
                title=post.title,
                content=content,
                active_nav="/blog/",
                description=post.description,
                has_code=post.has_code,
                has_math=post.has_math,
            ),
        )


def build_404() -> None:
    content = (
        '      <section class="not-found">\n'
        '        <h1>404</h1>\n'
        '        <p>This page doesn&rsquo;t exist or has moved.</p>\n'
        '        <a href="/">&larr; Back home</a>\n'
        '      </section>'
    )
    write_text(
        OUT / "404.html",
        render_page(title="Not Found", content=content, active_nav=""),
    )


def copy_assets() -> None:
    shutil.copytree(ROOT / "assets", OUT / "assets")
    for filename in STANDALONE_PAGES:
        src = ROOT / filename
        if src.exists():
            dst = OUT / src.stem / "index.html"
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    cname = ROOT / "CNAME"
    if cname.exists():
        shutil.copy2(cname, OUT / "CNAME")


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True, exist_ok=True)

    copy_assets()
    posts = load_posts()
    posts_by_url = {p.url: p for p in posts}

    build_home()
    build_blog(posts_by_url)
    build_talks()
    build_bookshelf()
    build_posts(posts)
    build_404()


if __name__ == "__main__":
    main()
