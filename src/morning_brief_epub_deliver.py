#!/usr/bin/env python3
"""Kindle Morning Brief EPUB delivery.

Converts /var/www/briefs/<date>.html into a Kindle-safe EPUB and, when
--send is passed, delivers it as an email attachment via AgentMail.

Usage:
    morning_brief_epub_deliver.py <iso-date> --build-only
    morning_brief_epub_deliver.py <iso-date> --send

Idempotent: if <date>.epub.delivered already exists, or the source HTML
is missing, this exits 0 with no changes (clean no-op) -- mirrors the
marker convention used by morning_brief_voice_deliver.py.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agentmail_client import AgentMailClientError, AgentMailError, send_epub
from brief_html import extract_content
from epub_builder import build_epub
from hermes_env import load_env_keys

BRIEFS_DIR = Path(os.getenv("MORNING_BRIEFS_DIR", "/var/www/briefs"))
DELIVERED_MARKER_SUFFIX = ".epub.delivered"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CONTENT_TYPE = "application/epub+zip"
ENV_KEYS = ("AGENTMAIL_API_KEY", "AGENTMAIL_INBOX_ID", "KINDLE_SEND_TO_EMAIL")


def _fail(message: str) -> int:
    print(f"morning_brief_epub_deliver: {message}", file=sys.stderr)
    return 1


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


def _build(iso_date: str, html_path: Path, epub_path: Path) -> None:
    html_text = html_path.read_text(encoding="utf-8")
    content = extract_content(html_text)
    epub_bytes = build_epub(content, iso_date)
    _atomic_write(epub_path, epub_bytes)


def _send(iso_date: str, epub_path: Path, marker_path: Path) -> int:
    env = load_env_keys(ENV_KEYS)
    missing = [k for k in ENV_KEYS if not env.get(k)]
    if missing:
        return _fail(f"missing required config in /root/.hermes/.env: {', '.join(missing)}")

    epub_bytes = epub_path.read_bytes()
    filename = f"morning-brief-{iso_date}.epub"
    idempotency_key = f"kindle-morning-brief-epub-{iso_date}"

    try:
        result = send_epub(
            api_key=env["AGENTMAIL_API_KEY"],
            inbox_id=env["AGENTMAIL_INBOX_ID"],
            to_email=env["KINDLE_SEND_TO_EMAIL"],
            subject=f"Morning Brief — {iso_date}",
            text_body="Your Kindle-ready Morning Brief is attached.",
            filename=filename,
            content_bytes=epub_bytes,
            content_type=CONTENT_TYPE,
            idempotency_key=idempotency_key,
        )
    except AgentMailClientError as exc:
        return _fail(f"AgentMail rejected the send (http {exc.status}); not retrying")
    except AgentMailError as exc:
        return _fail(f"AgentMail send failed after retries: {exc}")

    marker = {
        "message_id": result.message_id,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    _atomic_write(marker_path, json.dumps(marker, indent=2).encode("utf-8"))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build and optionally deliver the Kindle Morning Brief EPUB."
    )
    parser.add_argument("date", help="ISO date of the brief, e.g. 2026-07-22")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--build-only", action="store_true", help="Build the EPUB only; do not send")
    mode.add_argument("--send", action="store_true", help="Build the EPUB and send it via AgentMail")
    args = parser.parse_args(argv)

    iso_date = args.date
    if not DATE_RE.match(iso_date):
        return _fail(f"bad iso date: {iso_date!r}")

    html_path = BRIEFS_DIR / f"{iso_date}.html"
    epub_path = BRIEFS_DIR / f"{iso_date}.epub"
    marker_path = BRIEFS_DIR / f"{iso_date}{DELIVERED_MARKER_SUFFIX}"

    if marker_path.exists():
        return 0
    if not html_path.exists():
        return 0

    try:
        _build(iso_date, html_path, epub_path)
    except OSError as exc:
        return _fail(f"failed to write EPUB: {exc}")
    except Exception as exc:
        return _fail(f"failed to build EPUB: {exc}")

    if args.build_only:
        return 0

    return _send(iso_date, epub_path, marker_path)


if __name__ == "__main__":
    sys.exit(main())
