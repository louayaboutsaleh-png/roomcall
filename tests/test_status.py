"""Tests for the In progress status on reception (SPEC R8: A21, A22, A23).

A24 and A25 (guest page status and colours) belong to step R8.4.
"""
import re
import sqlite3
from datetime import datetime
from urllib.parse import parse_qs, urlparse


# ---------- helpers ----------

def _send(client, room, req_type):
    """Send a request from a room page and return its new ID."""
    resp = client.post("/room/%d" % room, data={"type": req_type})
    assert resp.status_code == 302
    return int(parse_qs(urlparse(resp.headers["Location"]).query)["sent"][0])


def _rows(app):
    """Return {id: (room, status, done_at)} for every row in the test database."""
    conn = sqlite3.connect(app.config["DATABASE"])
    try:
        rows = conn.execute("SELECT id, room, status, done_at FROM requests").fetchall()
    finally:
        conn.close()
    return {r[0]: (r[1], r[2], r[3]) for r in rows}


def _post_action(client, key, request_id, action):
    """Post a reception action and check it redirects (303) back to the list."""
    resp = client.post(
        "/reception", query_string={"key": key},
        data={"id": str(request_id), "action": action},
    )
    assert resp.status_code == 303
    loc = urlparse(resp.headers["Location"])
    assert loc.path == "/reception"
    assert parse_qs(loc.query) == {"key": [key]}
    return resp


def _reception_item(client, key, request_id):
    """Return the <li class="request"> HTML for this request ID, or None."""
    resp = client.get("/reception", query_string={"key": key})
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    for li in re.findall(r'<li class="request">(.*?)</li>', body, flags=re.S):
        if re.search(r'<input type="hidden" name="id" value="%d">' % request_id, li):
            return li
    return None


def _has_start(item):
    return re.search(r"<button[^>]*>\s*Start\s*</button>", item) is not None


def _has_done(item):
    return re.search(r"<button[^>]*>\s*Done\s*</button>", item) is not None


# ---------- tests ----------

def test_A21_waiting_request_shows_start_not_done(app, client, staff_key):
    """
    Given room 12's "Towels" request is Waiting,
    When reception opens /reception,
    Then it shows a "Start" button and no "Done" button for that request.
    """
    # Given: room 12 sent "Towels"; it is Waiting.
    request_id = _send(client, 12, "Towels")
    assert _rows(app)[request_id][:2] == (12, "Waiting")

    # When: reception opens /reception.
    item = _reception_item(client, staff_key, request_id)

    # Then: the request is listed with a Start button and no Done button.
    assert item is not None, "room 12's request is not on /reception"
    assert "Room 12 – Towels" in item
    assert _has_start(item)
    assert not _has_done(item)
    assert re.search(r'<input type="hidden" name="action" value="start">', item)
    assert 'value="done"' not in item


def test_A22_start_moves_request_to_in_progress(app, client, staff_key):
    """
    Given room 12's "Towels" request is Waiting on /reception,
    When reception taps "Start",
    Then the request stays in the open list with status "In progress",
    and shows a "Done" button instead of "Start".
    """
    # Given: room 12's Towels request is Waiting and shows Start.
    request_id = _send(client, 12, "Towels")
    item = _reception_item(client, staff_key, request_id)
    assert item is not None and _has_start(item)

    # When: reception taps "Start" (the form posts id + action=start).
    _post_action(client, staff_key, request_id, "start")

    # Then: still on the open list, status In progress, Done instead of Start.
    item = _reception_item(client, staff_key, request_id)
    assert item is not None, "room 12's request left the open list after Start"
    assert "Room 12 – Towels" in item
    assert re.search(r'class="request-status">\s*Status: In progress\s*<', item)
    assert _has_done(item)
    assert not _has_start(item)
    assert re.search(r'<input type="hidden" name="action" value="done">', item)
    assert _rows(app)[request_id] == (12, "In progress", None)


def test_A23_skipped_or_backward_steps_are_rejected(app, client, staff_key):
    """
    Given a request is Waiting,
    When someone tries to mark it Done directly (without Start),
    Then it is rejected and the status stays "Waiting";
    and Given a request is Done,
    When someone tries to Start it,
    Then it is rejected and the status stays "Done".

    Rejected steps change nothing (done_at stays NULL); a real Done sets
    done_at to a valid ISO time.
    """
    # Given: room 12's request is Waiting.
    request_id = _send(client, 12, "Towels")
    assert _rows(app)[request_id] == (12, "Waiting", None)

    # When: someone posts Done directly, without Start.
    _post_action(client, staff_key, request_id, "done")

    # Then: rejected, status stays Waiting, done_at stays NULL.
    assert _rows(app)[request_id] == (12, "Waiting", None)
    item = _reception_item(client, staff_key, request_id)
    assert item is not None
    assert re.search(r'class="request-status">\s*Status: Waiting\s*<', item)
    assert _has_start(item) and not _has_done(item)

    # Reach Done the real way: Start, then Done. done_at is now a valid ISO time.
    _post_action(client, staff_key, request_id, "start")
    assert _rows(app)[request_id] == (12, "In progress", None)
    _post_action(client, staff_key, request_id, "done")
    room, status, done_at = _rows(app)[request_id]
    assert (room, status) == (12, "Done")
    assert done_at is not None, "done_at not set after a real Done"
    parsed = datetime.fromisoformat(done_at)
    assert parsed.tzinfo is not None and parsed.utcoffset().total_seconds() == 0
    after_done = _rows(app)

    # Given the request is Done, When someone tries to Start it,
    # Then it is rejected and the status stays Done (done_at unchanged).
    _post_action(client, staff_key, request_id, "start")
    assert _rows(app) == after_done
    assert _reception_item(client, staff_key, request_id) is None
