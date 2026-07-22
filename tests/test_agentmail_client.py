import base64
import io
import json
import urllib.error

import pytest

from agentmail_client import (
    AgentMailClientError,
    AgentMailError,
    AgentMailNetworkError,
    AgentMailResponseError,
    AgentMailServerError,
    send_epub,
)


class FakeResponse:
    def __init__(self, status, body):
        self._status = status
        self._body = body.encode("utf-8") if isinstance(body, str) else body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def getcode(self):
        return self._status

    def read(self):
        return self._body


def base_kwargs(**overrides):
    kwargs = dict(
        api_key="am_test_key",
        inbox_id="inbox_123",
        to_email="kindle@example.com",
        subject="Morning Brief — 2026-07-22",
        text_body="Your Kindle-ready Morning Brief is attached.",
        filename="morning-brief-2026-07-22.epub",
        content_bytes=b"PK\x03\x04fake-epub-bytes",
        idempotency_key="kindle-morning-brief-epub-2026-07-22",
        sleep_fn=lambda seconds: None,
    )
    kwargs.update(overrides)
    return kwargs


def test_success_returns_message_id_and_sends_expected_request():
    captured = {}

    def fake_urlopen(request, timeout):
        captured["request"] = request
        captured["timeout"] = timeout
        return FakeResponse(200, json.dumps({"message_id": "msg_abc123"}))

    result = send_epub(urlopen_fn=fake_urlopen, **base_kwargs())

    assert result.message_id == "msg_abc123"
    req = captured["request"]
    assert req.full_url == "https://api.agentmail.to/v0/inboxes/inbox_123/messages/send"
    assert req.get_header("Authorization") == "Bearer am_test_key"
    assert req.get_header("Idempotency-key") == "kindle-morning-brief-epub-2026-07-22"

    payload = json.loads(req.data.decode("utf-8"))
    assert payload["to"] == ["kindle@example.com"]
    assert payload["attachments"][0]["content_type"] == "application/epub+zip"
    assert payload["attachments"][0]["filename"] == "morning-brief-2026-07-22.epub"
    assert base64.b64decode(payload["attachments"][0]["content"]) == b"PK\x03\x04fake-epub-bytes"


def test_4xx_raises_immediately_without_retry():
    calls = {"n": 0}

    def fake_urlopen(request, timeout):
        calls["n"] += 1
        raise urllib.error.HTTPError(
            request.full_url, 422, "Unprocessable", {}, io.BytesIO(b'{"error":"bad to"}')
        )

    with pytest.raises(AgentMailClientError) as exc_info:
        send_epub(urlopen_fn=fake_urlopen, **base_kwargs())

    assert calls["n"] == 1
    assert exc_info.value.status == 422


def test_5xx_retries_then_raises_after_exhausting_attempts():
    calls = {"n": 0}

    def fake_urlopen(request, timeout):
        calls["n"] += 1
        raise urllib.error.HTTPError(request.full_url, 503, "Unavailable", {}, io.BytesIO(b"down"))

    sleeps = []
    kwargs = base_kwargs()
    kwargs["sleep_fn"] = sleeps.append

    with pytest.raises(AgentMailServerError) as exc_info:
        send_epub(urlopen_fn=fake_urlopen, max_attempts=3, **kwargs)

    assert calls["n"] == 3
    assert exc_info.value.status == 503
    assert len(sleeps) == 2  # sleeps between attempts only, none after the final failure


def test_5xx_then_success_recovers():
    calls = {"n": 0}

    def fake_urlopen(request, timeout):
        calls["n"] += 1
        if calls["n"] < 3:
            raise urllib.error.HTTPError(request.full_url, 500, "err", {}, io.BytesIO(b"x"))
        return FakeResponse(200, json.dumps({"message_id": "msg_recovered"}))

    result = send_epub(urlopen_fn=fake_urlopen, max_attempts=4, **base_kwargs())
    assert result.message_id == "msg_recovered"
    assert calls["n"] == 3


def test_network_error_retries_then_raises():
    calls = {"n": 0}

    def fake_urlopen(request, timeout):
        calls["n"] += 1
        raise urllib.error.URLError("connection refused")

    with pytest.raises(AgentMailNetworkError):
        send_epub(urlopen_fn=fake_urlopen, max_attempts=2, **base_kwargs())

    assert calls["n"] == 2


def test_backoff_is_bounded_and_increasing():
    def fake_urlopen(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 500, "err", {}, io.BytesIO(b"x"))

    delays = []
    kwargs = base_kwargs()
    kwargs["sleep_fn"] = delays.append

    with pytest.raises(AgentMailServerError):
        send_epub(
            urlopen_fn=fake_urlopen,
            backoff_seconds=1.0,
            backoff_cap_seconds=2.0,
            max_attempts=4,
            **kwargs,
        )

    assert delays == [1.0, 2.0, 2.0]


def test_never_retries_on_4xx_even_with_high_max_attempts():
    calls = {"n": 0}

    def fake_urlopen(request, timeout):
        calls["n"] += 1
        raise urllib.error.HTTPError(request.full_url, 401, "Unauthorized", {}, io.BytesIO(b"nope"))

    with pytest.raises(AgentMailClientError):
        send_epub(urlopen_fn=fake_urlopen, max_attempts=10, **base_kwargs())

    assert calls["n"] == 1


def test_inbox_id_is_url_encoded_in_request_path():
    captured = {}

    def fake_urlopen(request, timeout):
        captured["request"] = request
        return FakeResponse(200, json.dumps({"message_id": "msg_abc123"}))

    send_epub(urlopen_fn=fake_urlopen, **base_kwargs(inbox_id="inbox/needs encoding"))

    assert (
        captured["request"].full_url
        == "https://api.agentmail.to/v0/inboxes/inbox%2Fneeds%20encoding/messages/send"
    )


def test_malformed_json_on_2xx_raises_concise_agentmail_error_not_json_decode_error():
    def fake_urlopen(request, timeout):
        return FakeResponse(200, "not json at all")

    with pytest.raises(AgentMailResponseError) as exc_info:
        send_epub(urlopen_fn=fake_urlopen, **base_kwargs())

    assert isinstance(exc_info.value, AgentMailError)
    assert not isinstance(exc_info.value, json.JSONDecodeError)


def test_non_object_json_on_2xx_raises_concise_agentmail_error():
    def fake_urlopen(request, timeout):
        return FakeResponse(200, json.dumps(["not", "an", "object"]))

    with pytest.raises(AgentMailResponseError):
        send_epub(urlopen_fn=fake_urlopen, **base_kwargs())
