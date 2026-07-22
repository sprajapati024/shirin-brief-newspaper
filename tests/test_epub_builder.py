import io
import zipfile

from brief_html import extract_content
from epub_builder import build_epub


def _fixture_content():
    html = (
        "<html><head><title>Morning Brief — Wednesday July 22 2026</title></head>"
        "<body><main><h1>Reliability Is Becoming the Real AI Product</h1>"
        '<p>Body text with a <a href="https://arxiv.org/abs/2607.19345">link</a>.</p>'
        "</main></body></html>"
    )
    return extract_content(html)


def _build_zip(iso_date="2026-07-22"):
    data = build_epub(_fixture_content(), iso_date)
    return data, zipfile.ZipFile(io.BytesIO(data))


def test_mimetype_is_first_entry_and_stored_uncompressed():
    data, zf = _build_zip()
    names = zf.namelist()
    assert names[0] == "mimetype"
    info = zf.getinfo("mimetype")
    assert info.compress_type == zipfile.ZIP_STORED
    assert zf.read("mimetype") == b"application/epub+zip"


def test_container_points_at_opf():
    _, zf = _build_zip()
    container = zf.read("META-INF/container.xml").decode("utf-8")
    assert "content.opf" in container
    assert "application/oebps-package+xml" in container


def test_opf_has_deterministic_identifier_and_metadata():
    _, zf = _build_zip("2026-07-22")
    opf_name = next(n for n in zf.namelist() if n.endswith("content.opf"))
    opf = zf.read(opf_name).decode("utf-8")
    assert "urn:kindle-morning-brief:2026-07-22" in opf
    assert "Morning Brief — Wednesday July 22 2026" in opf
    assert "<dc:language>en</dc:language>" in opf


def test_identifier_is_deterministic_across_builds():
    data1 = build_epub(_fixture_content(), "2026-07-22")
    data2 = build_epub(_fixture_content(), "2026-07-22")
    zf1 = zipfile.ZipFile(io.BytesIO(data1))
    zf2 = zipfile.ZipFile(io.BytesIO(data2))
    opf_name = next(n for n in zf1.namelist() if n.endswith("content.opf"))
    assert zf1.read(opf_name) == zf2.read(opf_name)


def test_identifier_differs_by_date():
    data1 = build_epub(_fixture_content(), "2026-07-22")
    data2 = build_epub(_fixture_content(), "2026-07-23")
    zf1 = zipfile.ZipFile(io.BytesIO(data1))
    zf2 = zipfile.ZipFile(io.BytesIO(data2))
    opf_name = next(n for n in zf1.namelist() if n.endswith("content.opf"))
    assert zf1.read(opf_name) != zf2.read(opf_name)


def test_spine_and_nav_present():
    _, zf = _build_zip()
    names = zf.namelist()
    assert any(n.endswith("nav.xhtml") for n in names)
    assert any(n.endswith("toc.ncx") for n in names)
    opf_name = next(n for n in names if n.endswith("content.opf"))
    opf = zf.read(opf_name).decode("utf-8")
    assert "<spine" in opf
    assert "brief.xhtml" in opf


def test_css_is_linked_and_present():
    _, zf = _build_zip()
    names = zf.namelist()
    css_name = next(n for n in names if n.endswith("brief.css"))
    css = zf.read(css_name).decode("utf-8")
    assert "font-family" in css
    chapter_name = next(n for n in names if n.endswith("brief.xhtml"))
    chapter = zf.read(chapter_name).decode("utf-8")
    assert "brief.css" in chapter


def test_chapter_contains_title_and_safe_link():
    _, zf = _build_zip()
    chapter_name = next(n for n in zf.namelist() if n.endswith("brief.xhtml"))
    chapter = zf.read(chapter_name).decode("utf-8")
    assert "Reliability Is Becoming the Real AI Product" in chapter
    assert 'href="https://arxiv.org/abs/2607.19345"' in chapter


def test_no_images_embedded():
    _, zf = _build_zip()
    for name in zf.namelist():
        assert not name.lower().endswith((".png", ".jpg", ".jpeg", ".gif"))
