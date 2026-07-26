#!/usr/bin/env python3
"""Build the Shirin's Brief v2 EPUB3 from the v2 sample HTML.

Front-page layout matches the approved v2 PDF (monochrome cover image,
centred title block, no breaking of the locked layout). Body content is
split into one chapter per section to keep Kindle navigation clean.
"""
from __future__ import annotations

import io
import re
import sys
from pathlib import Path

from ebooklib import epub

SAMPLE_DIR = Path("/root/projects/active/kindle-morning-brief/sample-v2")
HTML_PATH = SAMPLE_DIR / "brief-v2.html"
COVER_PATH = SAMPLE_DIR / "cover_001.jpg"
OUT_PATH = SAMPLE_DIR / "shirins-brief-v2-sample.epub"
DATE = "2026-07-24"
TITLE = "Shirin's Brief — Friday, July 24, 2026"
IDENTIFIER = f"urn:shirins-brief:v2:{DATE}"

CSS = """
body { font-family: Georgia, "Iowan Old Style", serif; line-height: 1.6; margin: 5%; color: #1a1a1a; background: #fbf9f4; }
h1, h2, h3 { letter-spacing: -.01em; }
.masthead { text-align:center; padding: 1.5em 0; border-top: 2px solid #1a1a1a; border-bottom: 4px solid #1a1a1a; }
.masthead h1 { font-size: 2.2em; margin: 0 0 .15em; line-height: 1.05; }
.masthead .sub { font-style: italic; color: #6b6657; font-size: 1em; }
.masthead .time { font-size: .8em; letter-spacing: .08em; text-transform: uppercase; color: #6b6657; margin-top: .5em; }
.kicker { font-size: .8em; font-weight: bold; letter-spacing: .12em; text-transform: uppercase; color: #a83232; margin-bottom: .4em; }
h2 { font-size: 1.5em; line-height: 1.15; margin: 1.2em 0 .4em; }
h3 { font-size: 1.1em; line-height: 1.2; margin: 1em 0 .25em; }
p { margin: 0 0 .85em; }
.take, .honest { border-left: 3px solid #a83232; padding: .4em .8em; background: #faf6ec; margin: .8em 0; font-size: .95em; }
.honest { border-left-color: #3a4a3a; background: #f3f5f1; }
.throughline { background: #1a1a1a; color: #fbf9f4; padding: 1.4em 1.5em; margin: 1.4em 0; border-radius: 2px; }
.throughline .label { font-size: .8em; letter-spacing: .14em; text-transform: uppercase; color: #cbb87a; margin-bottom: .6em; }
.throughline p { font-size: 1.05em; line-height: 1.5; margin: 0 0 .55em; }
.concept { background: #f3eee2; border: 1px solid #d8d2c4; padding: 1.2em 1.4em; margin: 1.4em 0; }
.concept .label { font-size: .75em; letter-spacing: .14em; text-transform: uppercase; color: #a83232; margin-bottom: .4em; font-weight: bold; }
.divider { font-weight: bold; letter-spacing: .12em; text-transform: uppercase; border-top: 2px solid #1a1a1a; border-bottom: 1px solid #d8d2c4; padding: .8em 0 .3em; margin: 1.6em 0 .4em; display: flex; justify-content: space-between; }
.divider .num { color: #6b6657; font-weight: normal; font-size: .85em; }
.source { font-size: .85em; color: #6b6657; margin-top: .4em; }
a { color: #a83232; text-decoration: none; border-bottom: 1px solid #d8d2c4; }
section.item { margin: 1em 0; padding-bottom: 1em; border-bottom: 1px solid #d8d2c4; }
section.item:last-of-type { border-bottom: 0; }
"""


def _chapter_html(title: str, body: str) -> str:
    return f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" lang="en">
<head><title>{title}</title><link rel="stylesheet" type="text/css" href="style/main.css" /></head>
<body><h1 class="chapter">{title}</h1>{body}</body>
</html>"""


def _split_sections(html: str) -> list[tuple[str, str]]:
    """Split the v2 body into (section_title, section_html) pairs.

    Boundaries are the `.divider` elements + the cover/masthead front matter.
    """
    sections: list[tuple[str, str]] = []

    # Find the cover div — match the outermost <div class="cover">...</div>
    # by finding its start and the matching closing div (greedy balanced would
    # be ideal, but our cover has nested divs so we do a positional cut: from
    # <div class="cover"> up to its last </div> before the <header class="site">.
    cover_start = html.find('<div class="cover">')
    header_start = html.find('<header class="site">')
    if cover_start != -1 and header_start != -1 and cover_start < header_start:
        cover_html = html[cover_start:header_start]
        # Drop any inline img (the ePub uses the built-in cover image)
        cover_html = re.sub(r'<img\s+[^>]*>', '', cover_html)
        sections.append(("__COVER__", cover_html))

    # Masthead + site header together
    if header_start != -1:
        body_start = html.find('<div class="masthead">', header_start)
        if body_start != -1:
            mast_end = html.find('</div>', body_start)
            # Walk through closing divs to find the right one for masthead
            # Masthead is the outermost <div class="masthead">...</div>
            depth = 0
            pos = body_start
            while pos < len(html):
                next_open = html.find('<div', pos + 1)
                next_close = html.find('</div>', pos + 1)
                if next_close == -1:
                    break
                if next_open != -1 and next_open < next_close:
                    depth += 1
                    pos = next_open
                else:
                    if depth == 0:
                        mast_end = next_close + len('</div>')
                        break
                    depth -= 1
                    pos = next_close
            mast_html = html[header_start:mast_end]
            sections.append(("__MASTHEAD__", mast_html))
            body_after_mast = html[mast_end:]
        else:
            body_after_mast = html[header_start:]
    else:
        body_after_mast = html[cover_start:]

    # Split by .divider elements
    parts = re.split(r'(<div class="divider">.*?</div>)', body_after_mast, flags=re.DOTALL)
    current_title = None
    current_body: list[str] = []
    for part in parts:
        if not part.strip():
            continue
        m = re.match(r'<div class="divider">(.*?)</div>', part, re.DOTALL)
        if m:
            if current_title is not None:
                sections.append((current_title, "\n".join(current_body)))
            raw = m.group(1)
            raw = re.sub(r'<span class="num">.*?</span>', '', raw).strip()
            current_title = raw
            current_body = []
        else:
            if current_title is not None:
                current_body.append(part)
    if current_title is not None and current_body:
        joined = "\n".join(current_body).strip()
        if joined:
            sections.append((current_title, joined))

    return sections


def build() -> None:
    if not HTML_PATH.exists():
        print(f"missing {HTML_PATH}", file=sys.stderr)
        sys.exit(1)
    if not COVER_PATH.exists():
        print(f"missing {COVER_PATH}", file=sys.stderr)
        sys.exit(1)

    html = HTML_PATH.read_text(encoding="utf-8")
    cover_bytes = COVER_PATH.read_bytes()

    book = epub.EpubBook()
    book.set_identifier(IDENTIFIER)
    book.set_title(TITLE)
    book.set_language("en")
    book.add_author("Hermy")
    book.add_metadata("DC", "date", DATE)
    book.add_metadata("DC", "description", "Shirin's Brief v2 sample — pre-lock-in edition for Kindle preview.")

    # Set the cover
    book.set_cover("cover.jpg", cover_bytes)

    # Stylesheet
    css_item = epub.EpubItem(uid="style", file_name="style/main.css", media_type="text/css", content=CSS.encode("utf-8"))
    book.add_item(css_item)

    # Split body into sections
    sections = _split_sections(html)

    chapters = []
    # Skip the __COVER__ section — book.set_cover() already provides the cover image
    # as the ePub's native cover page (matches production pipeline behaviour).
    for idx, (title, body) in enumerate(sections):
        if title == "__COVER__":
            continue
        if title == "__MASTHEAD__":
            item = epub.EpubHtml(
                title="Shirin's Brief",
                file_name="masthead.xhtml",
                lang="en",
                content=body,
            )
        else:
            safe_title = re.sub(r"[^\w\s\-]", "", title).strip() or f"Section {idx}"
            item = epub.EpubHtml(
                title=safe_title,
                file_name=f"section_{idx:02d}.xhtml",
                lang="en",
                content=body,
            )

        item.add_item(css_item)
        book.add_item(item)
        chapters.append(item)

    book.toc = list(chapters)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    # Spine: nav first, then cover, then content chapters
    book.spine = ["nav"] + chapters

    buf = io.BytesIO()
    epub.write_epub(buf, book)
    OUT_PATH.write_bytes(buf.getvalue())

    size_kb = OUT_PATH.stat().st_size / 1024
    print(f"ePub: {OUT_PATH}")
    print(f"Size: {size_kb:.1f} KB")
    print(f"Chapters: {len(chapters)}")
    for c in chapters:
        print(f"  - {c.title}  ({c.file_name})")


if __name__ == "__main__":
    build()
