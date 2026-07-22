"""Extract sanitized, semantic content from a morning-brief HTML page.

Selects main/article/body (in that priority order), strips non-content
chrome (script/style/nav/footer/form/button) wherever it appears, strips
every element attribute except a safe http(s) href on links, and drops
images (an EPUB reading edition has no way to fetch remote images, and we
do not embed binaries pulled from the source page).
"""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

STRIP_TAGS = ("script", "style", "nav", "footer", "form", "button")
DROP_TAGS = ("img",)
ALLOWED_LINK_SCHEMES = {"http", "https"}
DEFAULT_TITLE = "Morning Brief"


@dataclass(frozen=True)
class ExtractedContent:
    title: str
    body_html: str
    source: str


def _pick_container(soup: BeautifulSoup):
    for tag_name in ("main", "article", "body"):
        found = soup.find(tag_name)
        if found is not None:
            return found, tag_name
    return soup, "root"


def _sanitize(container) -> None:
    for tag in container.find_all(True):
        if tag.name in DROP_TAGS:
            tag.decompose()
            continue
        if tag.name == "a":
            href = tag.get("href", "")
            scheme = urlsplit(href).scheme.lower()
            tag.attrs = {}
            if scheme in ALLOWED_LINK_SCHEMES:
                tag["href"] = href
            else:
                tag.unwrap()
        else:
            tag.attrs = {}


def _extract_title(soup: BeautifulSoup, container) -> str:
    if soup.title and soup.title.string and soup.title.string.strip():
        return soup.title.string.strip()
    heading = container.find(["h1", "h2"])
    if heading is not None:
        text = heading.get_text(strip=True)
        if text:
            return text
    return DEFAULT_TITLE


def extract_content(html_text: str) -> ExtractedContent:
    soup = BeautifulSoup(html_text, "html.parser")

    for tag_name in STRIP_TAGS:
        for tag in soup.find_all(tag_name):
            tag.decompose()

    container, source = _pick_container(soup)
    title = _extract_title(soup, container)
    _sanitize(container)
    body_html = container.decode_contents()

    return ExtractedContent(title=title, body_html=body_html, source=source)
