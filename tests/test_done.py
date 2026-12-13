"""Tests for marking a request Done on /reception (SPEC R4: A11)."""
import re
import sqlite3
from urllib.parse import parse_qs, urlparse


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


def test_A11_reception_done_removes_request(app, client, staff_key, monkeypatch):
    """
    Given room 12's "Towels" request is open on /reception,
    When reception taps "Done",
    Then the request disappears from the open list.
    """
    # Given: room 12 Towels and room 30 Cleaning are open.
    resp = client.post("/room/12", data={"type": "Towels"})
    assert resp.status_code == 302
    sent = parse_qs(urlparse(resp.headers["Location"]).query)["sent"]
    room12_id = int(sent[0])
    resp = client.post("/room/30", data={"type": "Cleaning"})
    assert resp.status_code == 302
    room30_id = int(parse_qs(urlparse(resp.headers["Location"]).query)["sent"][0])

    page = client.get("/reception", query_string={"key": staff_key})
    assert page.status_code == 200
    body = page.get_data(as_text=True)
    assert "Room 12 – Towels" in body
    assert "Room 30 – Cleaning" in body
    # The page has a Done button that posts room 12's id.
    assert re.search(
        r'<form method="post">\s*<input type="hidden" name="id" value="%d">\s*'
        r'<button type="submit">Done</button>' % room12_id,
        body,
    )

    # Edge cases first: denied requests change nothing.
    before = _statuses(app)
    for resp in (
        client.post("/reception", data={"id": str(room30_id)}),
        client.post("/reception?key=wrong-key", data={"id": str(room30_id)}),
    ):
        assert resp.status_code == 403
        assert "Access denied" in resp.get_data(as_text=True)
    monkeypatch.delenv("STAFF_KEY")
    resp = client.post(
        "/reception", query_string={"key": staff_key}, data={"id": str(room30_id)}
    )
    assert resp.status_code == 403
    assert "Access denied" in resp.get_data(as_text=True)
    monkeypatch.setenv("STAFF_KEY", staff_key)
    assert _statuses(app) == before
    assert _statuses(app)[room30_id] == (30, "Waiting")

    # When: reception taps "Done" on room 12.
    resp = client.post(
        "/reception", query_string={"key": staff_key}, data={"id": str(room12_id)}
    )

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

    # Edge cases: bad or repeated ids redirect and change nothing.
    for data in (
        {"id": str(room12_id)},
        {"id": "999999"},
        {"id": "abc"},
        {"id": str(2**63)},
        {},
    ):
        resp = client.post("/reception", query_string={"key": staff_key}, data=data)
        _assert_redirects_to_reception(resp, staff_key)
        assert _statuses(app) == after_done
