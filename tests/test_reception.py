"""Tests for the staff key gate on /reception (SPEC R3: A9, A10, A18)."""
import os
import re
import subprocess
from pathlib import Path

# Captured at import time, before any test's monkeypatch can change it.
REAL_STAFF_KEY = os.environ.get("STAFF_KEY", "")

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _assert_denied(resp):
    assert resp.status_code == 403
    body = resp.get_data(as_text=True)
    assert "Access denied" in body
    assert "Room 12" not in body
    assert "Towels" not in body


def test_A9_reception_denied_without_right_key(client, staff_key, room_url):
    """
    Given STAFF_KEY is set on the server,
    When someone opens /reception with no key or a wrong key,
    Then access is denied and no requests are shown.
    """
    # Given: STAFF_KEY is set (fixture) and there is a request for room 12.
    resp = client.post(room_url(12), data={"type": "Towels"})
    assert resp.status_code == 302

    # When / Then: no key, wrong key, non-ASCII key are all denied.
    _assert_denied(client.get("/reception"))
    _assert_denied(client.get("/reception?key=wrong-key"))
    _assert_denied(client.get("/reception?key=%C3%A9"))

    # The right key is let in.
    assert client.get("/reception", query_string={"key": staff_key}).status_code == 200


def test_A18_reception_refused_when_staff_key_not_set(client, monkeypatch, room_url):
    """
    Given STAFF_KEY is not set on the server,
    When anyone opens /reception, with or without a key (e.g. /reception?key=anything),
    Then access is refused and no requests are shown.
    """
    # Given: a request exists for room 12.
    assert client.post(room_url(12), data={"type": "Towels"}).status_code == 302

    # Case 1: STAFF_KEY unset.
    monkeypatch.delenv("STAFF_KEY", raising=False)
    _assert_denied(client.get("/reception"))
    _assert_denied(client.get("/reception?key=anything"))

    # Case 2: STAFF_KEY set but empty.
    monkeypatch.setenv("STAFF_KEY", "")
    _assert_denied(client.get("/reception"))
    _assert_denied(client.get("/reception?key=anything"))
    _assert_denied(client.get("/reception?key="))


def _source_files():
    """app.py plus every file under templates/ and static/ on disk."""
    files = [PROJECT_ROOT / "app.py"]
    for folder in ("templates", "static"):
        base = PROJECT_ROOT / folder
        if base.is_dir():
            files.extend(p for p in base.rglob("*") if p.is_file())
    return files


def test_A10_staff_key_not_in_source_only_from_env():
    """
    Given the source code of the project,
    When it is searched for the staff key value,
    Then the key is not found; it is only read from the STAFF_KEY environment variable.
    """
    # Given: the project source.
    app_src = (PROJECT_ROOT / "app.py").read_text(encoding="utf-8")

    # Then: app.py reads STAFF_KEY from the environment.
    assert re.search(r"""os\.environ(\.get\(|\[)\s*["']STAFF_KEY["']""", app_src)

    # When: source is searched for a hard-coded key assignment. Then: none found.
    hardcoded = re.compile(r"""STAFF_KEY\s*=\s*["']""")
    offenders = [
        str(p.relative_to(PROJECT_ROOT))
        for p in _source_files()
        if hardcoded.search(p.read_text(encoding="utf-8", errors="ignore"))
    ]
    assert offenders == [], f"Hard-coded STAFF_KEY assignment in: {offenders}"

    # When: tracked files are searched for the real key value (if one is set).
    if not REAL_STAFF_KEY:
        return  # No real key in this environment; nothing to search for.
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=PROJECT_ROOT, capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    leaks = []
    for name in tracked:
        path = PROJECT_ROOT / name
        if path.is_file():
            if REAL_STAFF_KEY in path.read_text(encoding="utf-8", errors="ignore"):
                leaks.append(name)
    assert leaks == [], f"Real STAFF_KEY value found in tracked files: {leaks}"


# --- R3.2: open request list (A6, A7) ---------------------------------------

import sqlite3  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402

import app as app_module  # noqa: E402


def test_A6_reception_shows_room_and_type(client, staff_key, app, room_url):
    """
    Given room 12 sent "Towels",
    When reception opens /reception with the right key,
    Then it shows "Room 12 – Towels" within 3 seconds.
    """
    # Given: room 12 sent "Towels".
    resp = client.post(room_url(12), data={"type": "Towels"})
    assert resp.status_code == 302

    # When: reception opens /reception with the right key.
    resp = client.get("/reception", query_string={"key": staff_key})

    # Then: the request is listed, and the page is not cached.
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Room 12 – Towels" in body
    assert "no-store" in resp.headers.get("Cache-Control", "")

    # Once the request is Done it is no longer an open request.
    conn = sqlite3.connect(app.config["DATABASE"])
    try:
        conn.execute("UPDATE requests SET status = 'Done' WHERE room = 12")
        conn.commit()
    finally:
        conn.close()
    resp = client.get("/reception", query_string={"key": staff_key})
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Room 12 – Towels" not in body
    assert "No open requests." in body


def test_A7_reception_newest_first_with_note_and_age(client, staff_key, app, room_url):
    """
    Given room 12 sent "Water" and then room 30 sent "Cleaning",
    When reception views /reception,
    Then "Room 30 – Cleaning" is listed above "Room 12 – Water", and each
    shows its note and how long ago it was sent (e.g. "1 min ago").
    """
    # Given: room 12 sent Water, then room 30 sent Cleaning.
    assert client.post(
        room_url(12), data={"type": "Water", "note": "Two bottles please"}
    ).status_code == 302
    assert client.post(
        room_url(30), data={"type": "Cleaning", "note": "<b>after 10</b>"}
    ).status_code == 302

    # Backdate so the age labels are predictable.
    now = datetime.now(timezone.utc)
    conn = sqlite3.connect(app.config["DATABASE"])
    try:
        conn.execute(
            "UPDATE requests SET created_at = ? WHERE room = 12",
            ((now - timedelta(minutes=5)).isoformat(),),
        )
        conn.execute(
            "UPDATE requests SET created_at = ? WHERE room = 30",
            ((now - timedelta(seconds=90)).isoformat(),),
        )
        conn.commit()
    finally:
        conn.close()

    # When: reception views /reception.
    resp = client.get("/reception", query_string={"key": staff_key})
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)

    # Then: newest first.
    pos_30 = body.find("Room 30 – Cleaning")
    pos_12 = body.find("Room 12 – Water")
    assert pos_30 != -1, "Room 30 – Cleaning not listed"
    assert pos_12 != -1, "Room 12 – Water not listed"
    assert pos_30 < pos_12, "Room 30 should be listed above Room 12"

    # Then: each shows its note (HTML in a note is escaped, not rendered).
    assert "Two bottles please" in body
    assert "&lt;b&gt;after 10&lt;/b&gt;" in body
    assert "<b>after 10</b>" not in body

    # Then: each shows how long ago it was sent.
    assert "1 min ago" in body
    assert "5 min ago" in body


def test_time_ago_format():
    """
    Given room 12 sent "Water" and then room 30 sent "Cleaning",
    When reception views /reception,
    Then each shows how long ago it was sent (e.g. "1 min ago").
    (Unit test of the age label helper app.time_ago with a fixed "now".)
    """
    # Given: a fixed "now".
    now = datetime(2026, 1, 15, 12, 0, 0, tzinfo=timezone.utc)

    def ago(seconds):
        # When: the label is computed for a request sent `seconds` ago.
        return app_module.time_ago((now - timedelta(seconds=seconds)).isoformat(), now)

    # Then: labels are rounded down.
    assert ago(0) == "just now"
    assert ago(59) == "just now"
    assert ago(60) == "1 min ago"
    assert ago(119) == "1 min ago"
    assert ago(3600) == "1 h ago"
    assert ago(90000) == "1 d ago"
    assert ago(-30) == "just now"  # future time


# --- R3.3: auto-refresh without reload (A8) ---------------------------------


def _strip_js_comments(src):
    """Remove // line comments and /* */ block comments from JS source."""
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"//[^\n]*", "", src)


def _open_requests_section(body):
    """Return the HTML of the #open-requests block (up to the reception.js script tag)."""
    start = body.find('id="open-requests"')
    assert start != -1, 'id="open-requests" not found in body'
    end = body.find("reception.js", start)
    assert end != -1, "reception.js script tag not found after #open-requests"
    return body[start:end]


def test_A8_reception_updates_without_reload(client, staff_key, room_url):
    """
    Given /reception is open,
    When a guest sends a new request,
    Then it appears on the reception screen within 3 seconds without reloading the page.

    The test client cannot run JS, so this checks both halves: the page and
    script that poll every 3000 ms and swap only #open-requests, and the server
    response that the script fetches, which must list the new request.
    """
    # Given: /reception is open with the right key, and nothing is listed yet.
    resp = client.get("/reception", query_string={"key": staff_key})
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert 'id="open-requests"' in body
    assert "reception.js" in body
    assert "Room 12" not in body

    # The page script polls every 3 seconds and swaps only #open-requests.
    js = (PROJECT_ROOT / "static" / "reception.js").read_text(encoding="utf-8")
    assert "3000" in js
    assert "fetch(" in js
    assert "open-requests" in js
    assert "innerHTML" not in js
    # Only one reload in code (the 403 path); comments are ignored.
    assert _strip_js_comments(js).count("reload") == 1

    # When: a guest in room 12 sends "Towels" with an HTML-looking note.
    resp = client.post(
        room_url(12),
        data={"type": "Towels", "note": "<img src=x onerror=alert(1)>"},
    )
    assert resp.status_code == 302

    # Then: the next poll of /reception returns the request inside #open-requests.
    resp = client.get("/reception", query_string={"key": staff_key})
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    section = _open_requests_section(body)
    assert "Room 12 – Towels" in section
    # The note is escaped, never rendered as HTML.
    assert "&lt;img" in section
    assert "<img src=x" not in body
    # The polled page is not cached and does not leak the key via Referer.
    assert "no-store" in resp.headers.get("Cache-Control", "")
    assert resp.headers.get("Referrer-Policy") == "no-referrer"
