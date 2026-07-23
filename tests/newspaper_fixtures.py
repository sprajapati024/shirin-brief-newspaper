"""Shared newspaper-issue fixture helpers for the vertical TDD test suite.

``SAMPLE_ISSUE_DICT`` is the approved sample content from
``prototypes/private-newspaper/build_and_send_sample_v1_1.py``, restructured
into the production JSON schema (see ``tests/fixtures/2026-07-22.newspaper.json``).
Tests that need to mutate a field start from :func:`sample_issue_dict` (a
fresh deep copy) rather than the shared module-level constant.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
SAMPLE_ISSUE_PATH = FIXTURES_DIR / "2026-07-22.newspaper.json"
SAMPLE_ISSUE_DICT = json.loads(SAMPLE_ISSUE_PATH.read_text(encoding="utf-8"))


def sample_issue_dict() -> dict:
    """Return a fresh, independently-mutable copy of the sample issue dict."""
    return copy.deepcopy(SAMPLE_ISSUE_DICT)
