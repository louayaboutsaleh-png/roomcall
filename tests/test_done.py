"""Tests for marking a request Done (SPEC R4: A11, A12)."""
import re
import sqlite3
from pathlib import Path
from urllib.parse import parse_qs, urlparse

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _statuses(app):
    """Return {id: (room, status)} for every row in the test database."""
    conn = sqlite3.connect(app.config["DATABASE"])
    try:
        rows = conn.execute("SELECT id, room, status FROM requests").fetchall()
    finally:
        conn.close()
    return {r[0]: (r[1], r[2]) for r in rows}


def _assert_redirects_to_reception(resp, key):
    assert resp.status_code == 303
    loc = urlparse(resp.headers["Location"])
    assert loc.path == "/reception"
    assert parse_qs(loc.query) == {"key": [key]}


def _send(client, room, req_type):
    """Send a request from a room page and return its new ID."""
    resp = client.post("/room/%d" % room, data={"type": req_type})
    assert resp.status_code == 302
    return int(parse_qs(urlparse(resp.headers["Location"]).query)["sent"][0])


def _start(client, key, request_id):
    """Reception taps "Start" on a Waiting request."""
    resp = client.post(
        "/reception", query_string={"key": key},
        data={"id": str(request_id), "action": "start"},
    )
    _assert_redirects_to_reception(resp, key)


def test_A11_reception_done_removes_request(app, client, staff_key, monkeypatch):
    """
    Given room 12's "Towels" request is In progress on /reception,
    When reception taps "Done",
    Then the request disappears from the open list.
    """
    # Given: room 12 Towels and room 30 Cleaning are open; room 12 is started.
    room12_id = _send(client, 12, "Towels")
    room30_id = _send(client, 30, "Cleaning")
    _start(client, staff_key, room12_id)
    assert _statuses(app) == {room12_id: (12, "In progress"), room30_id: (30, "Waiting")}

    page = client.get("/reception", query_string={"key": staff_key})
    assert page.status_code == 200
    body = page.get_data(as_text=True)
    assert "Room 12 – Towels" in body
    assert "Room 30 – Cleaning" in body
    # The page has a Done button that posts room 12's id with action "done".
    assert re.search(
        r'<form method="post">\s*<input type="hidden" name="id" value="%d">\s*'
        r'<input type="hidden" name="action" value="done">\s*'
        r'<button type="submit">Done</button>' % room12_id,
        body,
    )

    # Edge cases first: denied requests change nothing.
    before = _statuses(app)
    done12 = {"id": str(room12_id), "action": "done"}
    for resp in (
        client.post("/reception", data=done12),
        client.post("/reception?key=wrong-key", data=done12),
    ):
        assert resp.status_code == 403
        assert "Access denied" in resp.get_data(as_text=True)
    monkeypatch.delenv("STAFF_KEY")
    resp = client.post("/reception", query_string={"key": staff_key}, data=done12)
    assert resp.status_code == 403
    assert "Access denied" in resp.get_data(as_text=True)
    monkeypatch.setenv("STAFF_KEY", staff_key)
    assert _statuses(app) == before
    assert _statuses(app)[room12_id] == (12, "In progress")

    # When: reception taps "Done" on room 12.
    resp = client.post("/reception", query_string={"key": staff_key}, data=done12)

    # Then: redirected back to the list, room 12 is gone, room 30 remains.
    _assert_redirects_to_reception(resp, staff_key)
    body = client.get("/reception", query_string={"key": staff_key}).get_data(as_text=True)
    assert "Room 12" not in body
    assert 'value="%d"' % room12_id not in body
    assert "Room 30 – Cleaning" in body
    # The row is kept, now marked Done.
    after_done = _statuses(app)
    assert after_done[room12_id] == (12, "Done")
    assert after_done[room30_id] == (30, "Waiting")

    # Edge cases: bad or repeated ids, or a missing action, redirect and change nothing.
    for data in (
        done12,
        {"id": str(room12_id)},
        {"id": "999999", "action": "done"},
        {"id": "abc", "action": "done"},
        {"id": str(2**63), "action": "done"},
        {"action": "done"},
        {},
    ):
        resp = client.post("/reception", query_string={"key": staff_key}, data=data)
        _assert_redirects_to_reception(resp, staff_key)
        assert _statuses(app) == after_done


def _strip_js_comments(src):
    """Remove // line comments and /* */ block comments from JS source."""
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"//[^\n]*", "", src)


def _status_text(body):
    """Return the text of the #status span, or None if there is no status box."""
    match = re.search(r'<span id="status">(.*?)</span>', body, flags=re.S)
    return match.group(1) if match else None


def test_A12_guest_sees_done_without_resend(client, staff_key, app):
    """
    Given room 12's request was marked done,
    When the guest looks at /room/12,
    Then the status shows "Done" (within 3 seconds, without the guest having to resend).

    SPEC says "/room/12 with the right code (see R10)"; R10 is not built yet,
    so this uses plain /room/12.

    The test client cannot run JS, so this checks both halves: the room page
    and script that poll every 3000 ms with a GET and copy only the #status
    text, and the server response the script fetches, which must show "Done".
    """
    note = "Two extra towels please"

    # Given: room 12 sent "Towels" with a note; the guest sees it Waiting.
    resp = client.post("/room/12", data={"type": "Towels", "note": note})
    assert resp.status_code == 302
    sent_id = int(parse_qs(urlparse(resp.headers["Location"]).query)["sent"][0])

    resp = client.get("/room/12", query_string={"sent": sent_id})
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert _status_text(body) == "Waiting"
    assert "room.js" in body
    assert "no-store" in resp.headers.get("Cache-Control", "")
    assert note not in body

    # The page script polls every 3 seconds with a GET and copies only text.
    js = _strip_js_comments(
        (PROJECT_ROOT / "static" / "room.js").read_text(encoding="utf-8")
    )
    assert "3000" in js
    assert "fetch(" in js
    assert "status" in js
    assert "textContent" in js
    assert "innerHTML" not in js
    assert "reload" not in js
    assert "post" not in js.lower()

    # Reception taps Start, then Done.
    _start(client, staff_key, sent_id)
    assert _statuses(app) == {sent_id: (12, "In progress")}
    resp = client.post(
        "/reception", query_string={"key": staff_key},
        data={"id": str(sent_id), "action": "done"},
    )
    _assert_redirects_to_reception(resp, staff_key)

    # When: the guest's page polls /room/12 again (no resend).
    resp = client.get("/room/12", query_string={"sent": sent_id})

    # Then: the status shows exactly "Done" and polling is no longer included.
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert _status_text(body) == "Done"
    assert "room.js" not in body
    assert "no-store" in resp.headers.get("Cache-Control", "")
    assert note not in body
    # Nothing was resent: still exactly one request, now Done.
    assert _statuses(app) == {sent_id: (12, "Done")}

    # Another room cannot see this request's status.
    other = client.get("/room/30", query_string={"sent": sent_id})
    assert other.status_code == 200
    other_body = other.get_data(as_text=True)
    assert 'id="status"' not in other_body
    assert note not in other_body
