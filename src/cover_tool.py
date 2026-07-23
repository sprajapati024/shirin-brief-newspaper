#!/usr/bin/env python3
"""Deterministic Kindle-safe cover generator for Shirin's Brief.

Takes a piece of artwork that has *already* been generated elsewhere (the
scheduled agent runs `mmx image generate` with a fresh prompt and passes its
output file to this tool) and lays a fixed masthead, edition strip and
footer imprint on top of it. The result is converted to a Kindle-safe cover:
baseline JPEG, visually grayscale, ~600x800, under 250KB.

This tool never calls mmx itself -- it only takes an existing image path as
input.

Usage:
    cover_tool.py <input-image> --day-label "Wednesday, July 22, 2026" \\
        --volume "Vol. I" --edition "Sample Edition" \\
        --out /var/www/briefs/2026-07-22.cover.jpg
"""
from __future__ import annotations

import argparse
import io
import os
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from cover_image import MAX_COVER_BYTES, TARGET_HEIGHT, TARGET_WIDTH, validate_cover_jpeg

MASTHEAD_TITLE = "SHIRIN’S BRIEF"
DEFAULT_TAGLINE = "A PRIVATE MORNING NEWSPAPER"
DEFAULT_FOOTER = "SELECTED, WRITTEN AND DELIVERED FOR SHIRIN BY HERMY"

# Working canvas resolution before the final downscale to the Kindle target size.
CANVAS_W, CANVAS_H = 1200, 1600

FONT_SERIF_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
FONT_SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"
FONT_SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_SANS_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

JPEG_QUALITY_LADDER = (90, 85, 80, 75, 70, 65, 60, 55, 50, 45, 40, 35, 30)


def _draw_centered(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, canvas_width: int, y: int, *, fill: int) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    x = (canvas_width - (bbox[2] - bbox[0])) / 2
    draw.text((x, y), text, font=font, fill=fill)


def _encode_under_budget(rgb: Image.Image) -> bytes:
    """Baseline (non-progressive) JPEG-encode ``rgb``, stepping quality down
    until the result fits under :data:`MAX_COVER_BYTES`. Returns the smallest
    attempt even if none fit -- the caller's ``validate_cover_jpeg`` call
    will hard-fail with a precise size in that case.
    """
    data = b""
    for quality in JPEG_QUALITY_LADDER:
        buf = io.BytesIO()
        rgb.save(buf, format="JPEG", quality=quality, optimize=True, progressive=False)
        data = buf.getvalue()
        if len(data) <= MAX_COVER_BYTES:
            return data
    return data


def render_cover(
    art_bytes: bytes,
    *,
    day_label: str,
    volume: str,
    edition: str,
    tagline: str = DEFAULT_TAGLINE,
    footer: str = DEFAULT_FOOTER,
) -> bytes:
    """Render Kindle-safe cover JPEG bytes from artwork + edition typography.

    Deterministic: identical inputs always produce identical output bytes.
    Raises :class:`cover_image.CoverImageError` if the result can't be made
    to satisfy the Kindle-safety contract (e.g. can't fit under 250KB).
    """
    canvas = Image.new("L", (CANVAS_W, CANVAS_H), 245)
    art = Image.open(io.BytesIO(art_bytes)).convert("L")
    art = ImageEnhance.Contrast(art).enhance(1.35)
    art = ImageOps.fit(art, (1080, 1180), method=Image.Resampling.LANCZOS, centering=(0.5, 0.55))
    canvas.paste(art, (60, 350))

    d = ImageDraw.Draw(canvas)
    f_name = ImageFont.truetype(FONT_SERIF_BOLD, 112)
    f_tag = ImageFont.truetype(FONT_SERIF, 32)
    f_meta = ImageFont.truetype(FONT_SANS_BOLD, 24)
    f_small = ImageFont.truetype(FONT_SANS, 21)

    d.rectangle((60, 54, 1140, 1530), outline=20, width=3)
    d.line((82, 94, 1118, 94), fill=20, width=2)

    _draw_centered(d, MASTHEAD_TITLE, f_name, CANVAS_W, 118, fill=12)
    _draw_centered(d, tagline.upper(), f_tag, CANVAS_W, 250, fill=35)
    d.line((82, 316, 1118, 316), fill=20, width=5)

    d.rectangle((60, 330, 1140, 385), fill=235)
    d.text((88, 343), day_label.upper(), font=f_meta, fill=20)
    right = f"{volume.upper()}  ·  {edition.upper()}"
    rbox = d.textbbox((0, 0), right, font=f_small)
    d.text((1112 - (rbox[2] - rbox[0]), 346), right, font=f_small, fill=20)

    d.rectangle((60, 1480, 1140, 1530), fill=18)
    _draw_centered(d, footer.upper(), f_small, CANVAS_W, 1491, fill=245)

    final_l = canvas.resize((TARGET_WIDTH, TARGET_HEIGHT), Image.Resampling.LANCZOS)
    rgb = Image.merge("RGB", (final_l, final_l, final_l))

    jpeg_bytes = _encode_under_budget(rgb)
    validate_cover_jpeg(jpeg_bytes)
    return jpeg_bytes


def _atomic_write(path: Path, data: bytes) -> None:
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render a Kindle-safe Shirin's Brief cover from existing artwork.")
    parser.add_argument("input_image", help="Path to source artwork (e.g. the output of `mmx image generate`)")
    parser.add_argument("--day-label", required=True, help='e.g. "Wednesday, July 22, 2026"')
    parser.add_argument("--volume", required=True, help='e.g. "Vol. I"')
    parser.add_argument("--edition", required=True, help='e.g. "Sample Edition"')
    parser.add_argument("--tagline", default=DEFAULT_TAGLINE)
    parser.add_argument("--footer", default=DEFAULT_FOOTER)
    parser.add_argument("--out", required=True, help="Output cover JPEG path")
    args = parser.parse_args(argv)

    input_path = Path(args.input_image)
    try:
        art_bytes = input_path.read_bytes()
    except OSError as exc:
        print(f"cover_tool: failed to read input image: {exc}", file=sys.stderr)
        return 1

    try:
        cover_bytes = render_cover(
            art_bytes,
            day_label=args.day_label,
            volume=args.volume,
            edition=args.edition,
            tagline=args.tagline,
            footer=args.footer,
        )
    except Exception as exc:  # noqa: BLE001 - reported concisely, not swallowed
        print(f"cover_tool: failed to render Kindle-safe cover: {exc}", file=sys.stderr)
        return 1

    out_path = Path(args.out)
    try:
        _atomic_write(out_path, cover_bytes)
    except OSError as exc:
        print(f"cover_tool: failed to write cover: {exc}", file=sys.stderr)
        return 1

    print(f"cover_written={out_path} bytes={len(cover_bytes)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
