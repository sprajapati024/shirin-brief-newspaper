import json
import zipfile
from pathlib import Path

import pytest

import hermes_env
import newspaper_deliver as cli
from agentmail_client import AgentMailClientError, AgentMailNetworkError, SendResult
from newspaper_fixtures import sample_issue_dict

ISO_DATE = "2026-07-22"
PROTOTYPE_COVER = (
    Path(__file__).resolve().parent.parent
    / "prototypes"
    / "private-newspaper"
    / "shirins-brief-cover-kindle.jpg"
)
COVER_BYTES = PROTOTYPE_COVER.read_bytes()


@pytest.fixture(autouse=True)
def briefs_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "BRIEFS_DIR", tmp_path)
    return tmp_path


@pytest.fixture(autouse=True)
def fast_epubcheck(monkeypatch):
    """Skip the real (slow, JVM-cold-start) epubcheck for most CLI tests;
    dedicated integration coverage lives in test_newspaper_epub_builder.py
    and the no-send fixture build.
    """
    monkeypatch.setattr(cli, "_run_epubcheck", lambda epub_path: None)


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


def write_issue(briefs_dir, iso_date=ISO_DATE, issue_dict=None, cover_bytes=COVER_BYTES):
    data = issue_dict if issue_dict is not None else sample_issue_dict()
    (briefs_dir / f"{iso_date}.newspaper.json").write_text(json.dumps(data), encoding="utf-8")
    (briefs_dir / data["cover_image"]).write_bytes(cover_bytes)


def test_build_only_creates_valid_epub(briefs_dir, capsys):
    write_issue(briefs_dir)

    rc = cli.main([ISO_DATE, "--build-only"])

    assert rc == 0
    epub_path = briefs_dir / f"{ISO_DATE}.shirins-brief.epub"
    assert epub_path.exists()
    zf = zipfile.ZipFile(str(epub_path))
    assert zf.namelist()[0] == "mimetype"
    assert not (briefs_dir / f"{ISO_DATE}.newspaper.delivered").exists()
    captured = capsys.readouterr()
    assert captured.err == ""


def test_build_only_leaves_no_temp_files(briefs_dir):
    write_issue(briefs_dir)
    cli.main([ISO_DATE, "--build-only"])
    leftovers = [p for p in briefs_dir.iterdir() if p.name.endswith(".tmp")]
    assert leftovers == []


def test_missing_json_is_clean_noop(briefs_dir, capsys):
    rc = cli.main([ISO_DATE, "--build-only"])

    assert rc == 0
    assert not (briefs_dir / f"{ISO_DATE}.shirins-brief.epub").exists()
    captured = capsys.readouterr()
    assert captured.err == ""
    assert captured.out == ""


def test_existing_marker_is_clean_noop_and_skips_rebuild(briefs_dir):
    write_issue(briefs_dir)
    marker = briefs_dir / f"{ISO_DATE}.newspaper.delivered"
    marker.write_text('{"message_id": "already-sent", "timestamp": "2026-07-22T11:45:00Z"}')

    rc = cli.main([ISO_DATE, "--build-only"])

    assert rc == 0
    assert not (briefs_dir / f"{ISO_DATE}.shirins-brief.epub").exists()


def test_bad_date_format_fails_with_nonzero_and_stderr(briefs_dir, capsys):
    rc = cli.main(["not-a-date", "--build-only"])

    assert rc != 0
    captured = capsys.readouterr()
    assert "bad iso date" in captured.err


def test_requires_build_only_or_send(briefs_dir):
    with pytest.raises(SystemExit):
        cli.main([ISO_DATE])


def test_invalid_schema_fails_build_with_nonzero(briefs_dir, capsys):
    data = sample_issue_dict()
    del data["research_desk"]
    write_issue(briefs_dir, issue_dict=data)

    rc = cli.main([ISO_DATE, "--build-only"])

    assert rc != 0
    assert not (briefs_dir / f"{ISO_DATE}.shirins-brief.epub").exists()
    captured = capsys.readouterr()
    assert "failed to build newspaper EPUB" in captured.err


def test_metadata_date_mismatch_fails_build(briefs_dir, capsys):
    data = sample_issue_dict()
    write_issue(briefs_dir, iso_date="2026-07-23", issue_dict=data)  # metadata.date stays 2026-07-22

    rc = cli.main(["2026-07-23", "--build-only"])

    assert rc != 0
    captured = capsys.readouterr()
    assert "does not match" in captured.err


def test_missing_cover_file_fails_build(briefs_dir, capsys):
    data = sample_issue_dict()
    (briefs_dir / f"{ISO_DATE}.newspaper.json").write_text(json.dumps(data), encoding="utf-8")
    # deliberately do not write the cover file

    rc = cli.main([ISO_DATE, "--build-only"])

    assert rc != 0
    captured = capsys.readouterr()
    assert "cover" in captured.err.lower()


def test_invalid_cover_hard_fails_build(briefs_dir, capsys):
    data = sample_issue_dict()
    (briefs_dir / f"{ISO_DATE}.newspaper.json").write_text(json.dumps(data), encoding="utf-8")
    (briefs_dir / data["cover_image"]).write_bytes(b"not a real jpeg")

    rc = cli.main([ISO_DATE, "--build-only"])

    assert rc != 0
    assert not (briefs_dir / f"{ISO_DATE}.shirins-brief.epub").exists()


def test_epubcheck_failure_fails_the_build(briefs_dir, capsys, monkeypatch):
    write_issue(briefs_dir)

    def broken_epubcheck(epub_path):
        raise cli.BuildError("epubcheck failed (exit 1): FATAL(RSC-005): bad thing")

    monkeypatch.setattr(cli, "_run_epubcheck", broken_epubcheck)

    rc = cli.main([ISO_DATE, "--build-only"])

    assert rc != 0
    captured = capsys.readouterr()
    assert "epubcheck failed" in captured.err


def test_send_happy_path_writes_marker_without_leaking_secrets(briefs_dir, env_file, monkeypatch, capsys):
    write_issue(briefs_dir)
    captured_call = {}

    def fake_send_epub(**kwargs):
        captured_call.update(kwargs)
        return SendResult(message_id="msg_delivered_1", raw={"message_id": "msg_delivered_1"})

    monkeypatch.setattr(cli, "send_epub", fake_send_epub)

    rc = cli.main([ISO_DATE, "--send"])

    assert rc == 0
    marker_path = briefs_dir / f"{ISO_DATE}.newspaper.delivered"
    assert marker_path.exists()
    marker = json.loads(marker_path.read_text())
    assert marker["message_id"] == "msg_delivered_1"
    assert set(marker.keys()) == {"message_id", "timestamp"}

    captured = capsys.readouterr()
    marker_text = marker_path.read_text()
    for secret in ("am_fake_secret_value", "kindle-fake@example.com"):
        assert secret not in captured.out
        assert secret not in captured.err
        assert secret not in marker_text

    assert captured_call["idempotency_key"] == f"shirins-brief-newspaper-{ISO_DATE}"
    assert captured_call["content_type"] == "application/epub+zip"
    assert captured_call["to_email"] == "kindle-fake@example.com"
    assert captured_call["api_key"] == "am_fake_secret_value"


def test_send_missing_config_fails_without_leaking_partial_state(briefs_dir, tmp_path, monkeypatch, capsys):
    write_issue(briefs_dir)
    empty_env = tmp_path / "empty.env"
    empty_env.write_text("")
    monkeypatch.setattr(hermes_env, "HERMES_ENV_PATH", empty_env)

    rc = cli.main([ISO_DATE, "--send"])

    assert rc != 0
    captured = capsys.readouterr()
    assert "AGENTMAIL_API_KEY" in captured.err
    assert "AGENTMAIL_INBOX_ID" in captured.err
    assert "KINDLE_SEND_TO_EMAIL" in captured.err
    assert not (briefs_dir / f"{ISO_DATE}.newspaper.delivered").exists()
    # epub itself is still built (build always happens before send-time config check)
    assert (briefs_dir / f"{ISO_DATE}.shirins-brief.epub").exists()


def test_send_4xx_failure_is_not_retried_and_no_marker_written(briefs_dir, env_file, monkeypatch, capsys):
    write_issue(briefs_dir)

    def fake_send_epub(**kwargs):
        raise AgentMailClientError(422, '{"error":"bad recipient"}')

    monkeypatch.setattr(cli, "send_epub", fake_send_epub)

    rc = cli.main([ISO_DATE, "--send"])

    assert rc != 0
    assert not (briefs_dir / f"{ISO_DATE}.newspaper.delivered").exists()
    captured = capsys.readouterr()
    assert "422" in captured.err
    assert "not retrying" in captured.err


def test_send_exhausted_retries_failure_is_nonzero_no_marker(briefs_dir, env_file, monkeypatch, capsys):
    write_issue(briefs_dir)

    def fake_send_epub(**kwargs):
        raise AgentMailNetworkError("connection refused")

    monkeypatch.setattr(cli, "send_epub", fake_send_epub)

    rc = cli.main([ISO_DATE, "--send"])

    assert rc != 0
    assert not (briefs_dir / f"{ISO_DATE}.newspaper.delivered").exists()
    captured = capsys.readouterr()
    assert captured.err != ""


def test_send_rebuilds_epub_before_sending(briefs_dir, env_file, monkeypatch):
    write_issue(briefs_dir)

    def fake_send_epub(**kwargs):
        return SendResult(message_id="msg_1", raw={})

    monkeypatch.setattr(cli, "send_epub", fake_send_epub)

    rc = cli.main([ISO_DATE, "--send"])

    assert rc == 0
    assert (briefs_dir / f"{ISO_DATE}.shirins-brief.epub").exists()


def test_no_network_call_ever_happens_in_build_only_mode(briefs_dir, monkeypatch):
    write_issue(briefs_dir)

    def boom(**kwargs):
        raise AssertionError("send_epub must never be called in --build-only mode")

    monkeypatch.setattr(cli, "send_epub", boom)

    rc = cli.main([ISO_DATE, "--build-only"])
    assert rc == 0
