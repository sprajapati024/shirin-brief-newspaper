import io
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from cover_image import CoverImageError
from newspaper_epub_builder import build_epub
from newspaper_fixtures import sample_issue_dict
from newspaper_schema import parse_issue

PROTOTYPE_COVER = (
    Path(__file__).resolve().parent.parent
    / "prototypes"
    / "private-newspaper"
    / "shirins-brief-cover-kindle.jpg"
)
COVER_BYTES = PROTOTYPE_COVER.read_bytes()


def _issue():
    return parse_issue(sample_issue_dict())


def _build():
    data = build_epub(_issue(), COVER_BYTES)
    return data, zipfile.ZipFile(io.BytesIO(data))


def test_mimetype_is_first_entry_and_stored_uncompressed():
    _, zf = _build()
    names = zf.namelist()
    assert names[0] == "mimetype"
    info = zf.getinfo("mimetype")
    assert info.compress_type == zipfile.ZIP_STORED
    assert zf.read("mimetype") == b"application/epub+zip"


def test_zip_is_internally_consistent():
    _, zf = _build()
    assert zf.testzip() is None


def test_container_points_at_opf():
    _, zf = _build()
    container = zf.read("META-INF/container.xml").decode("utf-8")
    assert "content.opf" in container
    assert "application/oebps-package+xml" in container


def test_opf_has_deterministic_identifier_and_metadata():
    _, zf = _build()
    opf_name = next(n for n in zf.namelist() if n.endswith("content.opf"))
    opf = zf.read(opf_name).decode("utf-8")
    assert "urn:shirins-brief:2026-07-22" in opf
    assert "<dc:language>en</dc:language>" in opf


def test_identifier_is_deterministic_across_builds():
    data1, _ = _build()
    data2, _ = _build()
    zf1 = zipfile.ZipFile(io.BytesIO(data1))
    zf2 = zipfile.ZipFile(io.BytesIO(data2))
    opf_name = next(n for n in zf1.namelist() if n.endswith("content.opf"))
    assert zf1.read(opf_name) == zf2.read(opf_name)


def test_cover_is_embedded_as_jpeg_under_size_budget():
    _, zf = _build()
    names = zf.namelist()
    cover_name = next(n for n in names if n.endswith("cover.jpg"))
    cover_bytes = zf.read(cover_name)
    assert cover_bytes == COVER_BYTES
    assert len(cover_bytes) <= 250 * 1024
    im = Image.open(io.BytesIO(cover_bytes))
    assert im.format == "JPEG"


def test_no_png_ever_embedded():
    _, zf = _build()
    for name in zf.namelist():
        assert not name.lower().endswith(".png")


def test_cover_metadata_present_in_opf():
    _, zf = _build()
    opf_name = next(n for n in zf.namelist() if n.endswith("content.opf"))
    opf = zf.read(opf_name).decode("utf-8")
    assert 'name="cover"' in opf


def test_spine_and_nav_and_ncx_present():
    _, zf = _build()
    names = zf.namelist()
    assert any(n.endswith("nav.xhtml") for n in names)
    assert any(n.endswith("toc.ncx") for n in names)
    opf_name = next(n for n in names if n.endswith("content.opf"))
    opf = zf.read(opf_name).decode("utf-8")
    assert "<spine" in opf


def test_one_chapter_file_per_desk():
    _, zf = _build()
    names = zf.namelist()
    for expected in [
        "page-one.xhtml",
        "briefing.xhtml",
        "research.xhtml",
        "wildcard.xhtml",
        "signals.xhtml",
        "for-shirin.xhtml",
        "sources.xhtml",
    ]:
        assert any(n.endswith(expected) for n in names), f"missing chapter {expected}"


def test_stylesheet_is_linked_and_present():
    _, zf = _build()
    names = zf.namelist()
    css_name = next(n for n in names if n.endswith("newspaper.css"))
    css = zf.read(css_name).decode("utf-8")
    assert "font-family" in css
    chapter_name = next(n for n in names if n.endswith("page-one.xhtml"))
    chapter = zf.read(chapter_name).decode("utf-8")
    assert "newspaper.css" in chapter


def test_direct_links_preserved_in_built_epub():
    _, zf = _build()
    research_name = next(n for n in zf.namelist() if n.endswith("research.xhtml"))
    text = zf.read(research_name).decode("utf-8")
    for url in [
        "https://arxiv.org/abs/2607.19321",
        "https://arxiv.org/pdf/2607.19321",
        "https://doi.org/10.1126/scirobotics.aed6267",
    ]:
        assert url in text


def test_build_hard_fails_on_oversized_cover():
    huge_cover = b"\xff\xd8" + (b"\x00" * 260 * 1024)
    with pytest.raises(CoverImageError):
        build_epub(_issue(), huge_cover)


def test_build_hard_fails_on_png_cover():
    buf = io.BytesIO()
    Image.new("L", (600, 800), 128).save(buf, format="PNG")
    with pytest.raises(CoverImageError):
        build_epub(_issue(), buf.getvalue())


def test_build_hard_fails_on_colored_cover():
    im = Image.new("RGB", (600, 800), (10, 200, 30))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=85)
    with pytest.raises(CoverImageError):
        build_epub(_issue(), buf.getvalue())


@pytest.mark.skipif(shutil.which("epubcheck") is None, reason="epubcheck not installed")
def test_official_epubcheck_reports_no_errors_or_warnings(tmp_path):
    data, _ = _build()
    epub_path = tmp_path / "issue.epub"
    epub_path.write_bytes(data)
    proc = subprocess.run(
        ["epubcheck", "--failonwarnings", str(epub_path)],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
