import io
from pathlib import Path

import pytest
from PIL import Image

from cover_image import CoverImageError, MAX_COVER_BYTES, is_baseline_jpeg, validate_cover_jpeg

PROTOTYPE_COVER = (
    Path(__file__).resolve().parent.parent
    / "prototypes"
    / "private-newspaper"
    / "shirins-brief-cover-kindle.jpg"
)


def _grayscale_rgb_jpeg(size=(600, 800), *, progressive=False, quality=85) -> bytes:
    gray = Image.new("L", size, 128)
    rgb = Image.merge("RGB", (gray, gray, gray))
    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", quality=quality, progressive=progressive)
    return buf.getvalue()


def _color_jpeg(size=(600, 800)) -> bytes:
    im = Image.new("RGB", size, (200, 50, 10))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def test_approved_prototype_cover_is_valid():
    validate_cover_jpeg(PROTOTYPE_COVER.read_bytes())


def test_synthetic_grayscale_jpeg_is_valid():
    validate_cover_jpeg(_grayscale_rgb_jpeg())


def test_rejects_non_jpeg_bytes():
    buf = io.BytesIO()
    Image.new("L", (600, 800), 128).save(buf, format="PNG")
    with pytest.raises(CoverImageError, match="JPEG"):
        validate_cover_jpeg(buf.getvalue())


def test_rejects_png_masquerading_as_jpeg_extension():
    # Even if someone hands us PNG bytes, the SOI-marker + format checks catch it.
    png_bytes = io.BytesIO()
    Image.new("L", (600, 800), 128).save(png_bytes, format="PNG")
    with pytest.raises(CoverImageError):
        validate_cover_jpeg(png_bytes.getvalue())


def test_rejects_progressive_jpeg():
    data = _grayscale_rgb_jpeg(progressive=True)
    assert not is_baseline_jpeg(data)
    with pytest.raises(CoverImageError, match="baseline"):
        validate_cover_jpeg(data)


def test_rejects_colored_jpeg():
    with pytest.raises(CoverImageError, match="grayscale"):
        validate_cover_jpeg(_color_jpeg())


@pytest.mark.parametrize("size", [(300, 400), (1200, 1600), (600, 400), (100, 800)])
def test_rejects_wrong_dimensions(size):
    with pytest.raises(CoverImageError, match="600x800"):
        validate_cover_jpeg(_grayscale_rgb_jpeg(size=size))


def test_accepts_dimensions_within_ish_tolerance():
    validate_cover_jpeg(_grayscale_rgb_jpeg(size=(620, 820)))


def test_rejects_oversized_cover():
    # Force an oversized file by using max quality on a large, noisy image.
    import random

    random.seed(0)
    size = (600, 800)
    noisy = Image.new("L", size)
    noisy.putdata([random.randrange(256) for _ in range(size[0] * size[1])])
    rgb = Image.merge("RGB", (noisy, noisy, noisy))
    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", quality=100)
    data = buf.getvalue()
    assert len(data) > MAX_COVER_BYTES
    with pytest.raises(CoverImageError, match="250"):
        validate_cover_jpeg(data)


def test_rejects_truncated_garbage_bytes():
    with pytest.raises(CoverImageError):
        validate_cover_jpeg(b"\xff\xd8not a real jpeg")
