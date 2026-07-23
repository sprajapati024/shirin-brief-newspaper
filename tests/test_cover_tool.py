import io

import pytest
from PIL import Image

from cover_image import CoverImageError, MAX_COVER_BYTES, validate_cover_jpeg
from cover_tool import render_cover


def _synthetic_art_bytes(size=(900, 1100)) -> bytes:
    im = Image.new("RGB", size)
    # Simple deterministic gradient so PIL has real image data to work with.
    pixels = im.load()
    for x in range(size[0]):
        for y in range(0, size[1], 37):  # sparse fill keeps the test fast
            pixels[x, y] = (x % 256, (x + y) % 256, y % 256)
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


ART_BYTES = _synthetic_art_bytes()


def test_render_cover_produces_kindle_safe_jpeg():
    cover = render_cover(ART_BYTES, day_label="Wednesday, July 22, 2026", volume="Vol. I", edition="Sample Edition")
    validate_cover_jpeg(cover)  # does not raise
    im = Image.open(io.BytesIO(cover))
    assert im.format == "JPEG"
    assert im.size == (600, 800)
    assert len(cover) <= MAX_COVER_BYTES


def test_render_cover_is_deterministic():
    kwargs = dict(day_label="Wednesday, July 22, 2026", volume="Vol. I", edition="Sample Edition")
    first = render_cover(ART_BYTES, **kwargs)
    second = render_cover(ART_BYTES, **kwargs)
    assert first == second


def test_render_cover_changes_with_edition_metadata():
    a = render_cover(ART_BYTES, day_label="Wednesday, July 22, 2026", volume="Vol. I", edition="Sample Edition")
    b = render_cover(ART_BYTES, day_label="Thursday, July 23, 2026", volume="Vol. I", edition="Sample Edition")
    assert a != b


def test_render_cover_rejects_undecodable_input():
    with pytest.raises(Exception):
        render_cover(b"not an image at all", day_label="d", volume="v", edition="e")
