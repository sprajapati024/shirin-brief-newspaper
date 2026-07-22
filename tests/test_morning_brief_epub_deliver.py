import json
import zipfile
import io

import pytest

import hermes_env
import morning_brief_epub_deliver as cli
from agentmail_client import AgentMailClientError, AgentMailNetworkError, SendResult

ISO_DATE = "2026-07-22"
SAMPLE_HTML = """
<html><head><title>Morning Brief — Wednesday July 22 2026</title></head>
<body><main><h1>Reliability Is Becoming the Real AI Product</h1>
<p>Body text with a <a href="https://arxiv.org/abs/2607.19345">link</a>.</p>
</main></body></html>
"""


@pytest.fixture(autouse=True)
def briefs_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "BRIEFS_DIR", tmp_path)
    return tmp_path


@pytest.fixture
def env_file(tmp_path, monkeypatch):
    path = tmp_path / "fake.env"
    path.write_text(
        "AGENTMAIL_API_KEY=am_fake_secret_value\n"
        "AGENTMAIL_INBOX_ID=inbox_fake_123\n"
        "KINDLE_SEND_TO_EMAIL=kindle-fake@example.com\n"
    )
    monkeypatch.setattr(hermes_env, "HERMES_ENV_PATH", path)
    return path


def write_html(briefs_dir, iso_date=ISO_DATE, text=SAMPLE_HTML):
    (briefs_dir / f"{iso_date}.html").write_text(text, encoding="utf-8")


def test_build_only_creates_valid_epub(briefs_dir, capsys):
    write_html(briefs_dir)

    rc = cli.main([ISO_DATE, "--build-only"])

    assert rc == 0
    epub_path = briefs_dir / f"{ISO_DATE}.epub"
    assert epub_path.exists()
    zf = zipfile.ZipFile(io.BytesIO(epub_path.read_bytes()))
    assert zf.namelist()[0] == "mimetype"
    assert not (briefs_dir / f"{ISO_DATE}.epub.delivered").exists()
    captured = capsys.readouterr()
    assert captured.err == ""


def test_build_only_leaves_no_temp_files(briefs_dir):
    write_html(briefs_dir)
    cli.main([ISO_DATE, "--build-only"])
    leftovers = [p for p in briefs_dir.iterdir() if p.suffix == ".tmp" or p.name.endswith(".tmp")]
    assert leftovers == []


def test_missing_html_is_clean_noop(briefs_dir, capsys):
    rc = cli.main([ISO_DATE, "--build-only"])

    assert rc == 0
    assert not (briefs_dir / f"{ISO_DATE}.epub").exists()
    captured = capsys.readouterr()
    assert captured.err == ""
    assert captured.out == ""


def test_existing_marker_is_clean_noop_and_skips_rebuild(briefs_dir, capsys):
    write_html(briefs_dir)
    marker = briefs_dir / f"{ISO_DATE}.epub.delivered"
    marker.write_text('{"message_id": "already-sent", "timestamp": "2026-07-22T11:45:00Z"}')

    rc = cli.main([ISO_DATE, "--build-only"])

    assert rc == 0
    assert not (briefs_dir / f"{ISO_DATE}.epub").exists()  # never rebuilt
    captured = capsys.readouterr()
    assert captured.err == ""


def test_bad_date_format_fails_with_nonzero_and_stderr(briefs_dir, capsys):
    rc = cli.main(["not-a-date", "--build-only"])

    assert rc != 0
    captured = capsys.readouterr()
    assert "bad iso date" in captured.err


def test_requires_build_only_or_send(briefs_dir):
    with pytest.raises(SystemExit):
        cli.main([ISO_DATE])


def test_send_happy_path_writes_marker_without_leaking_secrets(
    briefs_dir, env_file, monkeypatch, capsys
):
    write_html(briefs_dir)
    captured_call = {}

    def fake_send_epub(**kwargs):
        captured_call.update(kwargs)
        return SendResult(message_id="msg_delivered_1", raw={"message_id": "msg_delivered_1"})

    monkeypatch.setattr(cli, "send_epub", fake_send_epub)

    rc = cli.main([ISO_DATE, "--send"])

    assert rc == 0
    marker_path = briefs_dir / f"{ISO_DATE}.epub.delivered"
    assert marker_path.exists()
    marker = json.loads(marker_path.read_text())
    assert marker["message_id"] == "msg_delivered_1"
    assert "timestamp" in marker
    assert set(marker.keys()) == {"message_id", "timestamp"}

    # secrets must never appear on stdout/stderr or in the marker file
    captured = capsys.readouterr()
    marker_text = marker_path.read_text()
    for secret in ("am_fake_secret_value", "kindle-fake@example.com"):
        assert secret not in captured.out
        assert secret not in captured.err
        assert secret not in marker_text

    assert captured_call["idempotency_key"] == f"kindle-morning-brief-epub-{ISO_DATE}"
    assert captured_call["content_type"] == "application/epub+zip"
    assert captured_call["to_email"] == "kindle-fake@example.com"
    assert captured_call["api_key"] == "am_fake_secret_value"


def test_send_missing_config_fails_without_leaking_partial_state(briefs_dir, tmp_path, monkeypatch, capsys):
    write_html(briefs_dir)
    empty_env = tmp_path / "empty.env"
    empty_env.write_text("")
    monkeypatch.setattr(hermes_env, "HERMES_ENV_PATH", empty_env)

    rc = cli.main([ISO_DATE, "--send"])

    assert rc != 0
    captured = capsys.readouterr()
    assert "AGENTMAIL_API_KEY" in captured.err
    assert "AGENTMAIL_INBOX_ID" in captured.err
    assert "KINDLE_SEND_TO_EMAIL" in captured.err
    assert not (briefs_dir / f"{ISO_DATE}.epub.delivered").exists()
    # epub itself is still built (build always happens before send-time config check)
    assert (briefs_dir / f"{ISO_DATE}.epub").exists()


def test_send_4xx_failure_is_not_retried_and_no_marker_written(
    briefs_dir, env_file, monkeypatch, capsys
):
    write_html(briefs_dir)

    def fake_send_epub(**kwargs):
        raise AgentMailClientError(422, '{"error":"bad recipient"}')

    monkeypatch.setattr(cli, "send_epub", fake_send_epub)

    rc = cli.main([ISO_DATE, "--send"])

    assert rc != 0
    assert not (briefs_dir / f"{ISO_DATE}.epub.delivered").exists()
    captured = capsys.readouterr()
    assert "422" in captured.err
    assert "not retrying" in captured.err


def test_send_exhausted_retries_failure_is_nonzero_no_marker(
    briefs_dir, env_file, monkeypatch, capsys
):
    write_html(briefs_dir)

    def fake_send_epub(**kwargs):
        raise AgentMailNetworkError("connection refused")

    monkeypatch.setattr(cli, "send_epub", fake_send_epub)

    rc = cli.main([ISO_DATE, "--send"])

    assert rc != 0
    assert not (briefs_dir / f"{ISO_DATE}.epub.delivered").exists()
    captured = capsys.readouterr()
    assert captured.err != ""


def test_build_failure_from_non_oserror_exception_is_caught(briefs_dir, capsys, monkeypatch):
    write_html(briefs_dir)

    def broken_extract_content(html_text):
        raise ValueError("malformed brief markup")

    monkeypatch.setattr(cli, "extract_content", broken_extract_content)

    rc = cli.main([ISO_DATE, "--build-only"])

    assert rc != 0
    assert not (briefs_dir / f"{ISO_DATE}.epub").exists()
    captured = capsys.readouterr()
    assert "failed to build EPUB" in captured.err
    assert "malformed brief markup" in captured.err


def test_send_rebuilds_epub_before_sending(briefs_dir, env_file, monkeypatch):
    write_html(briefs_dir)

    def fake_send_epub(**kwargs):
        return SendResult(message_id="msg_1", raw={})

    monkeypatch.setattr(cli, "send_epub", fake_send_epub)

    rc = cli.main([ISO_DATE, "--send"])

    assert rc == 0
    assert (briefs_dir / f"{ISO_DATE}.epub").exists()
