"""Acceptance tests for SPEC R9 (rating), server side: A28 and A29.

A26 and A27 (the rating UI) come with step R9.2 and are not tested here.
"""
import sqlite3
from urllib.parse import parse_qs, urlparse

EXPECTED_COLUMNS = ["id", "room", "type", "note", "status", "created_at", "done_at", "rating"]
REJECT_MESSAGE = "This request can't be rated."


def _rows(app):
    """Return {id: (room, status, rating)} for every row in the test database."""
    conn = sqlite3.connect(app.config["DATABASE"])
    try:
        rows = conn.execute("SELECT id, room, status, rating FROM requests").fetchall()
    finally:
        conn.close()
    return {r[0]: (r[1], r[2], r[3]) for r in rows}


def _send(client, room, req_type, note=""):
    resp = client.post("/room/%d" % room, data={"type": req_type, "note": note})
    assert resp.status_code == 302
    return int(parse_qs(urlparse(resp.headers["Location"]).query)["sent"][0])


def _reception(client, key, request_id, action):
    resp = client.post(
        "/reception", query_string={"key": key},
        data={"id": str(request_id), "action": action},
    )
    assert resp.status_code == 303


def _make_done(client, key, request_id):
    _reception(client, key, request_id, "start")
    _reception(client, key, request_id, "done")


def _rate(client, room, request_id, rating, **extra):
    data = {"id": str(request_id), "rating": rating}
    data.update(extra)
    return client.post("/room/%d/rating" % room, data=data)


def _assert_rated_ok(resp, room, request_id):
    assert resp.status_code == 303
    loc = urlparse(resp.headers["Location"])
    assert loc.path == "/room/%d" % room
    assert parse_qs(loc.query) == {"sent": [str(request_id)]}


def _assert_rejected(resp):
    assert resp.status_code == 400
    assert REJECT_MESSAGE in resp.get_data(as_text=True).replace("&#39;", "'")


def test_A28_second_rating_rejected_first_kept(app, client, staff_key):
    """
    Given a request has already been rated,
    When another rating is sent for it,
    Then it is rejected and the first rating is kept.
    """
    # Given: room 12's Towels request is Done and rated 4.
    req_id = _send(client, 12, "Towels")
    _make_done(client, staff_key, req_id)
    _assert_rated_ok(_rate(client, 12, req_id, "4"), 12, req_id)
    assert _rows(app) == {req_id: (12, "Done", 4)}

    # When: another rating (2, and also the same value 4) is sent for it.
    for second in ("2", "4", "5"):
        resp = _rate(client, 12, req_id, second)
        # Then: rejected and the first rating is kept.
        _assert_rejected(resp)
        assert _rows(app) == {req_id: (12, "Done", 4)}


def test_A29_invalid_ratings_rejected_and_only_number_stored(app, client, staff_key):
    """
    Given a request,
    When a rating of 0, 6, "abc" is sent, or a rating is sent for a request
    that is not Done,
    Then it is rejected and nothing is stored;
    When a rating is sent without the right code for that request's room,
    Then it is rejected and nothing is stored;
    and When a rating submission also contains a comment or name field,
    Then only the number is stored.

    Not tested here: "without the right code for that request's room" (R10
    room codes are not built yet). Instead this checks a rating posted to
    another room (/room/30/rating with room 12's id) is rejected.
    """
    # Given: room 12 has a Done request, a Waiting request and an In progress request.
    done_id = _send(client, 12, "Towels", "Two extra towels please")
    _make_done(client, staff_key, done_id)
    waiting_id = _send(client, 12, "Water")
    progress_id = _send(client, 12, "Cleaning")
    _reception(client, staff_key, progress_id, "start")
    initial = {
        done_id: (12, "Done", None),
        waiting_id: (12, "Waiting", None),
        progress_id: (12, "In progress", None),
    }
    assert _rows(app) == initial

    # When: invalid ratings are sent for the Done request -> rejected, nothing stored.
    for bad in ("0", "6", "abc", "4.5", ""):
        _assert_rejected(_rate(client, 12, done_id, bad))
        assert _rows(app) == initial, "rating %r was stored" % bad

    # When: a valid rating is sent for requests that are not Done -> rejected.
    for not_done in (waiting_id, progress_id):
        _assert_rejected(_rate(client, 12, not_done, "5"))
        assert _rows(app) == initial

    # When: a rating for room 12's request is posted to room 30 -> rejected.
    _assert_rejected(_rate(client, 30, done_id, "5"))
    assert _rows(app) == initial

    # When: a valid rating also carries comment and name fields.
    comment = "Fake comment zq7"
    name = "Fake Name Xy9"
    resp = _rate(client, 12, done_id, "3", comment=comment, name=name)

    # Then: only the number is stored.
    _assert_rated_ok(resp, 12, done_id)
    expected = dict(initial)
    expected[done_id] = (12, "Done", 3)
    assert _rows(app) == expected

    conn = sqlite3.connect(app.config["DATABASE"])
    try:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(requests)")]
        assert cols == EXPECTED_COLUMNS
        tables = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )]
        for table in tables:
            for row in conn.execute('SELECT * FROM "%s"' % table):
                for value in row:
                    text = str(value)
                    assert comment not in text
                    assert name not in text
    finally:
        conn.close()
    # The raw database file does not contain the extra values either.
    with open(app.config["DATABASE"], "rb") as f:
        raw = f.read()
    assert comment.encode() not in raw
    assert name.encode() not in raw
