"""Build a Kindle-safe EPUB from extracted morning-brief content.

Produces a minimal, valid EPUB3 (metadata + nav + spine + CSS) entirely
in memory so callers can write it to disk atomically and reuse the same
bytes for email delivery without re-reading from disk.
"""
from __future__ import annotations

import io
from html import escape

from ebooklib import epub

from brief_html import ExtractedContent

CSS_CONTENT = """
body { font-family: Georgia, "Iowan Old Style", serif; line-height: 1.5; margin: 1em; }
h1 { font-size: 1.4em; line-height: 1.2; margin-bottom: 0.6em; }
h2 { font-size: 1.15em; line-height: 1.2; margin-top: 1.2em; margin-bottom: 0.3em; }
p { margin: 0 0 0.8em; }
blockquote { margin: 0.8em 1.2em; font-style: italic; }
ul, ol { margin: 0 0 0.8em 1.4em; }
a { color: inherit; }
""".strip()

CHAPTER_FILE_NAME = "brief.xhtml"
CSS_FILE_NAME = "style/brief.css"
LANGUAGE = "en"
AUTHOR = "Hermes"


def _identifier(iso_date: str) -> str:
    return f"urn:kindle-morning-brief:{iso_date}"


def build_epub(content: ExtractedContent, iso_date: str) -> bytes:
    """Build the EPUB and return its raw bytes (no disk I/O)."""
    book = epub.EpubBook()
    book.set_identifier(_identifier(iso_date))
    book.set_title(content.title)
    book.set_language(LANGUAGE)
    book.add_author(AUTHOR)
    book.add_metadata("DC", "date", iso_date)

    style = epub.EpubItem(
        uid="style",
        file_name=CSS_FILE_NAME,
        media_type="text/css",
        content=CSS_CONTENT,
    )
    book.add_item(style)

    chapter = epub.EpubHtml(
        title=content.title,
        file_name=CHAPTER_FILE_NAME,
        lang=LANGUAGE,
    )
    chapter.content = f"<h1>{escape(content.title)}</h1>\n{content.body_html}"
    chapter.add_item(style)
    book.add_item(chapter)

    book.toc = (chapter,)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", chapter]

    buffer = io.BytesIO()
    epub.write_epub(buffer, book)
    return buffer.getvalue()
