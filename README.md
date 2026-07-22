# Kindle Morning Brief

Converts the existing `/var/www/briefs/YYYY-MM-DD.html` morning brief into a
Kindle-safe EPUB and, when explicitly asked to, delivers it as an email
attachment through [AgentMail](https://docs.agentmail.to/) so it lands on a
Kindle's `@kindle.com` (or "Send to Kindle") address.

The existing HTML page and the Telegram voice pipeline
(`morning_brief_voice.py` / `morning_brief_voice_deliver.py`) are untouched —
this is a new, independent delivery path that reads the same source HTML.

## Requirements

- Python 3.11
- [EbookLib](https://github.com/aerkalov/ebooklib) — EPUB3 packaging (metadata, nav, spine, manifest)
- [BeautifulSoup4](https://www.crummy.com/software/BeautifulSoup/) — HTML sanitization/extraction
- No third-party HTTP client: the AgentMail call is direct stdlib
  `urllib.request` HTTPS, so there's no extra runtime attack surface beyond
  the two libraries above.

```bash
pip install -r requirements.txt
```

## Layout

| File | Purpose |
|---|---|
| `src/brief_html.py` | Extracts sanitized, semantic HTML from the source brief (main/article/body priority, strips chrome/attributes/images, keeps only safe `http(s)` links). |
| `src/epub_builder.py` | Builds a valid EPUB3 (metadata, nav, spine, CSS) from the extracted content, entirely in memory. |
| `src/agentmail_client.py` | Minimal stdlib HTTPS client for `POST /v0/inboxes/{inbox_id}/messages/send`. Retries network errors and 5xx only, with bounded backoff; never retries 4xx. |
| `src/hermes_env.py` | Loads only the three required keys from `/root/.hermes/.env`. Never logs values. |
| `src/morning_brief_epub_deliver.py` | The CLI entry point tying the above together. |

## Commands

```bash
python3 -m pytest -q

# Build the EPUB only (no network, no send) — writes /var/www/briefs/2026-07-22.epub
python3 src/morning_brief_epub_deliver.py 2026-07-22 --build-only

# Build (if needed) and explicitly send via AgentMail
python3 src/morning_brief_epub_deliver.py 2026-07-22 --send
```

`--build-only` and `--send` are mutually exclusive and one is required.
Sending is never implicit — plain `--build-only` runs never touch the network.

## Behavior

- **Idempotent / clean no-op:** if `<date>.epub.delivered` already exists, or
  the source `<date>.html` is missing, the script exits `0` immediately and
  makes no changes — the same convention `morning_brief_voice_deliver.py`
  uses for its own marker.
- **Atomic EPUB output:** the EPUB is built fully in memory, then written to
  a temp file in the same directory (`/var/www/briefs`) and `os.replace`d
  into place — readers never see a partial file.
- **Deterministic identifier:** `dc:identifier` is `urn:kindle-morning-brief:<date>`,
  so rebuilding the same date byte-for-byte reproduces the same OPF metadata.
- **Sanitization:** `script`/`style`/`nav`/`footer`/`form`/`button` are
  stripped everywhere; every remaining tag has all attributes removed except
  a safe `http(s)` `href` on links; images are dropped (an EPUB reading
  edition has no way to fetch remote images and we don't embed binaries
  pulled from the source page).
- **Config:** `AGENTMAIL_API_KEY`, `AGENTMAIL_INBOX_ID`, `KINDLE_SEND_TO_EMAIL`
  are read from `/root/.hermes/.env` only at send time (never during
  `--build-only`) and are never printed or logged.
- **Delivery:** POSTs a JSON body to the AgentMail v0 inbox send endpoint
  with the EPUB attached as base64 `application/epub+zip`, and a
  deterministic `Idempotency-Key: kindle-morning-brief-epub-<date>` header
  so a retried send for the same date can't double-send.
- **Retries:** network errors and `5xx` responses are retried with bounded
  exponential backoff (default 4 attempts, capped delay); any `4xx` response
  fails immediately with no retry.
- **Delivery marker:** on a `2xx` response, `<date>.epub.delivered` is
  written atomically and contains only `{"message_id": ..., "timestamp": ...}`
  — no secrets, no recipient address.
- **Failure reporting:** all failures print a concise, single-line message to
  stderr and exit non-zero. No secret values are ever included.

## Testing approach

All tests run through public interfaces (`extract_content`, `build_epub`,
`send_epub`, and the CLI's `main()`), with the network boundary mocked:

- `agentmail_client.send_epub` accepts an injectable `urlopen_fn`, so
  `tests/test_agentmail_client.py` exercises the real retry/backoff/
  idempotency-header logic against fake responses — no sockets opened.
- `tests/test_morning_brief_epub_deliver.py` drives the CLI end-to-end
  against a `tmp_path` standing in for `/var/www/briefs`, with `send_epub`
  monkeypatched at the CLI's call site to verify marker writing, no-op
  behavior, and that secrets never appear in stdout/stderr/marker content —
  no production send is ever performed in tests.
- `tests/test_epub_builder.py` opens the built EPUB with `zipfile` and
  validates the mimetype-first/uncompressed rule, OPF metadata, spine,
  nav, and CSS linkage.

## Deployment / cron recommendation

Production target (per operating constraints):
`/root/.hermes/scripts/morning_brief_epub_deliver.py`

Deploy by copying `src/*.py` there (or symlinking) after `pip install -r
requirements.txt` into the environment `/usr/bin/python3` resolves to on the
host. Do not overwrite `morning_brief_voice.py` or
`morning_brief_voice_deliver.py` — this is an additional, independent job.

The existing brief pipeline runs weekdays at `11:45 UTC` (HTML) and
`11:50 UTC` (voice, +5 min). Recommend adding a third cron job at
`11:55 UTC` (+10 min after the brief, +5 min after voice) in
`/root/.hermes/cron/jobs.json`, following the same fire-and-forget daemon
pattern as job `2328baab7b6f` ("Morning Brief — Voice Delivery"):

```json
{
  "name": "Morning Brief — EPUB/Kindle Delivery (+10min after brief)",
  "schedule": { "kind": "cron", "expr": "55 11 * * 1-5" },
  "prompt": "You are a delivery daemon for the morning brief Kindle EPUB. You MUST emit exactly one of:\n- `[SILENT]` if today's brief is missing or already delivered\n- `[OK]` if the EPUB was successfully sent\n\nRun this script and report its exit code:\n\n```bash\n/usr/bin/python3 /root/.hermes/scripts/morning_brief_epub_deliver.py {{ today_iso }} --send\n```\n\nIf the script exits 0, emit `[OK]` or `[SILENT]` based on whether a marker existed before the run. If the script exits non-zero, emit a SHORT plain-text alert (≤ 60 words) describing the failure. NEVER echo secret values. This is a fire-and-forget daemon. No opinions, no commentary."
}
```

This recommendation is intentionally not applied automatically — creating or
modifying cron entries is outside the scope of this change; add it via the
normal jobs.json workflow once the production copy has been verified.
