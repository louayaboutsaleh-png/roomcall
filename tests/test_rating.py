"""Acceptance tests for SPEC R9 (rating): A26 and A27 (rating UI), A28 and A29
(server side), plus one robustness test for the page after a rejected rating.

Guest-side requests use room links with the right code (see R10), built by
the room_url fixture. Redirects, poll URLs and the rating form action must
carry the room's right code: /room/<n>?code=<code>&sent=<id> and
/room/<n>/rating?code=<code>.
"""
import re
import sqlite3
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from app import room_code

EXPECTED_COLUMNS = ["id", "room", "type", "note", "status", "created_at", "done_at", "rating"]
REJECT_MESSAGE = "This request can't be rated."
PROJECT_ROOT = Path(__file__).resolve().parent.parent
QUESTION = "How was the service?"


def _rows(app):
    """Return {id: (room, status, rating)} for every row in the test database."""
    conn = sqlite3.connect(app.config["DATABASE"])
    try:
        rows = conn.execute("SELECT id, room, status, rating FROM requests").fetchall()
    finally:
        conn.close()
    return {r[0]: (r[1], r[2], r[3]) for r in rows}


def _send(client, room_url, room, req_type, note=""):
    resp = client.post(room_url(room), data={"type": req_type, "note": note})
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


def _rate(client, room_url, room, request_id, rating, **extra):
    data = {"id": str(request_id), "rating": rating}
    data.update(extra)
    return client.post(room_url(room, "/rating"), data=data)


def _assert_rated_ok(resp, room, request_id):
    assert resp.status_code == 303
    loc = urlparse(resp.headers["Location"])
    assert loc.path == "/room/%d" % room
    assert parse_qs(loc.query, keep_blank_values=True) == {
        "code": [room_code(room)], "sent": [str(request_id)],
    }


def _assert_rejected(resp):
    assert resp.status_code == 400
    assert REJECT_MESSAGE in resp.get_data(as_text=True).replace("&#39;", "'")


SCAN_MESSAGE = "Please scan the QR card in your room"


def _assert_code_rejected(client, url, request_id, label):
    """A rating posted without the right code: 403 scan page, no request details, no form."""
    resp = client.post(url, data={"id": str(request_id), "rating": "5"})
    assert resp.status_code == 403, label
    assert "Location" not in resp.headers, label
    body = resp.get_data(as_text=True)
    assert SCAN_MESSAGE in body, label
    # No detail leak (open issue 2): none of the request's type, note, status or rating.
    for text in ("Towels", "Two extra towels please", "Water", "Cleaning",
                 "Waiting", "In progress", "Done", "Request sent",
                 QUESTION, "out of 5", REJECT_MESSAGE):
        assert text not in body.replace("&#39;", "'"), (label, text)
    assert 'id="status"' not in body, label
    assert 'id="rating"' not in body, label
    assert _star_buttons(body) == [], label
    # No request form.
    assert "<form" not in body, label
    assert 'name="type"' not in body, label
    assert "<textarea" not in body, label
    assert not re.search(r"<button\b", body), label


def test_A28_second_rating_rejected_first_kept(app, client, staff_key, room_url):
    """
    Given a request has already been rated,
    When another rating is sent for it,
    Then it is rejected and the first rating is kept.
    """
    # Given: room 12's Towels request is Done and rated 4.
    req_id = _send(client, room_url, 12, "Towels")
    _make_done(client, staff_key, req_id)
    _assert_rated_ok(_rate(client, room_url, 12, req_id, "4"), 12, req_id)
    assert _rows(app) == {req_id: (12, "Done", 4)}

    # When: another rating (2, and also the same value 4) is sent for it.
    for second in ("2", "4", "5"):
        resp = _rate(client, room_url, 12, req_id, second)
        # Then: rejected and the first rating is kept.
        _assert_rejected(resp)
        assert _rows(app) == {req_id: (12, "Done", 4)}


def test_A29_invalid_ratings_rejected_and_only_number_stored(app, client, staff_key, room_url,
                                                            monkeypatch):
    """
    Given a request,
    When a rating of 0, 6, "abc" is sent, or a rating is sent for a request
    that is not Done,
    Then it is rejected and nothing is stored;
    When a rating is sent without the right code for that request's room,
    Then it is rejected and nothing is stored;
    and When a rating submission also contains a comment or name field,
    Then only the number is stored.

    "Without the right code" is checked as: no code, an empty code, a wrong
    code, room 13's code, and the old right code while ROOM_SECRET is unset.
    Each is rejected with 403 and the scan page, which shows none of the
    request's details (type, note, status, rating) and no form. A rating for
    room 12's request posted to another room (/room/30/rating with room 30's
    own right code) is also rejected.
    """
    # Given: room 12 has a Done request, a Waiting request and an In progress request.
    done_id = _send(client, room_url, 12, "Towels", "Two extra towels please")
    _make_done(client, staff_key, done_id)
    waiting_id = _send(client, room_url, 12, "Water")
    progress_id = _send(client, room_url, 12, "Cleaning")
    _reception(client, staff_key, progress_id, "start")
    initial = {
        done_id: (12, "Done", None),
        waiting_id: (12, "Waiting", None),
        progress_id: (12, "In progress", None),
    }
    assert _rows(app) == initial

    # When: invalid ratings are sent for the Done request -> rejected, nothing stored.
    for bad in ("0", "6", "abc", "4.5", ""):
        _assert_rejected(_rate(client, room_url, 12, done_id, bad))
        assert _rows(app) == initial, "rating %r was stored" % bad

    # When: a valid rating is sent for requests that are not Done -> rejected.
    for not_done in (waiting_id, progress_id):
        _assert_rejected(_rate(client, room_url, 12, not_done, "5"))
        assert _rows(app) == initial

    # When: a rating for room 12's request is posted to room 30 (with room 30's
    # own right code, so this checks the room, not the code) -> rejected.
    _assert_rejected(_rate(client, room_url, 30, done_id, "5"))
    assert _rows(app) == initial

    # When: a valid rating is sent for the unrated Done request without the
    # right code for room 12 -> 403 scan page, no detail leak, nothing stored.
    right = room_code(12)
    wrong = ("0" if right[0] != "0" else "1") + right[1:]
    without_right_code = {
        "no code": "/room/12/rating",
        "empty code": "/room/12/rating?code=",
        "wrong code": "/room/12/rating?code=" + wrong,
        "room 13's code": "/room/12/rating?code=" + room_code(13),
    }
    for label, url in without_right_code.items():
        _assert_code_rejected(client, url, done_id, label)
        assert _rows(app) == initial, label

    # When: ROOM_SECRET is unset and the old right code is used (built by hand).
    monkeypatch.delenv("ROOM_SECRET")
    assert room_code(12) is None
    _assert_code_rejected(client, "/room/12/rating?code=" + right, done_id, "ROOM_SECRET unset")
    assert _rows(app) == initial

    # Afterwards, with the secret restored and the right code, rating works (below).
    monkeypatch.setenv("ROOM_SECRET", "test-only-not-a-real-room-secret")
    assert room_code(12) == right

    # When: a valid rating also carries comment and name fields.
    comment = "Fake comment zq7"
    name = "Fake Name Xy9"
    resp = _rate(client, room_url, 12, done_id, "3", comment=comment, name=name)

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


# ---------- rating UI helpers (A26, A27) ----------

def _page(client, room_url, room, request_id):
    resp = client.get(room_url(room, sent=request_id))
    assert resp.status_code == 200
    return resp.get_data(as_text=True)


def _rating_block(body):
    """Return the inner HTML of <div id="rating">, balancing nested <div>s."""
    marker = '<div id="rating">'
    assert body.count(marker) == 1, 'expected exactly one <div id="rating"> on the page'
    start = body.index(marker) + len(marker)
    depth = 1
    for tag in re.finditer(r"<(/?)div\b[^>]*>", body[start:]):
        depth += -1 if tag.group(1) else 1
        if depth == 0:
            return body[start:start + tag.start()]
    raise AssertionError("#rating is not closed")


def _star_buttons(html):
    return re.findall(r'<button\b[^>]*\bname="rating"[^>]*>', html)


def _star_values(html):
    return [re.search(r'value="([^"]*)"', b).group(1) for b in _star_buttons(html)]


def _poll_url(body):
    m = re.search(r'<section\b[^>]*\bid="sent"[^>]*>', body)
    assert m, 'no <section id="sent"> on the page'
    url = re.search(r'data-poll-url="([^"]*)"', m.group(0))
    assert url, "#sent has no data-poll-url"
    return url.group(1).replace("&amp;", "&")


def _assert_poll_url_is_room_page(body, room, request_id):
    loc = urlparse(_poll_url(body))
    assert loc.path == "/room/%d" % room, "poll URL path is %r" % loc.path
    assert parse_qs(loc.query, keep_blank_values=True) == {
        "code": [room_code(room)], "sent": [str(request_id)],
    }


def _strip_js_comments(src):
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"//[^\n]*", "", src)


def test_A26_rating_offered_only_once_done(app, client, staff_key, room_url):
    """
    Given my request from room 12 is Waiting or In progress,
    When I look at my page,
    Then no rating is offered;
    and When reception marks it Done,
    Then within 3 seconds my page asks "How was the service?" with 5 stars.

    The test client cannot run JS, so "within 3 seconds" is checked as: the
    Waiting/In progress page includes room.js, which polls data-poll-url
    (this request's room page) every 3000 ms and swaps in the server's
    #rating block once it sees Done; and the page it fetches then has the
    question and the 5 stars. Real behaviour in a browser is checked by hand.
    """
    # Given: room 12 sent a Towels request; it is Waiting.
    req_id = _send(client, room_url, 12, "Towels", "Two extra towels please")

    # When: I look at my page. Then: no rating is offered.
    body = _page(client, room_url, 12, req_id)
    assert re.search(r'<span id="status">\s*Waiting\s*</span>', body)
    assert _rating_block(body).strip() == ""
    assert _star_buttons(body) == []
    assert QUESTION not in body
    assert "room.js" in body
    _assert_poll_url_is_room_page(body, 12, req_id)

    # Given: reception taps Start -> In progress. Then: still no rating offered.
    _reception(client, staff_key, req_id, "start")
    body = _page(client, room_url, 12, req_id)
    assert re.search(r'<span id="status">\s*In progress\s*</span>', body)
    assert _rating_block(body).strip() == ""
    assert _star_buttons(body) == []
    assert QUESTION not in body
    assert "room.js" in body
    _assert_poll_url_is_room_page(body, 12, req_id)

    # The script polls data-poll-url every 3 s and swaps #rating without innerHTML.
    js = _strip_js_comments((PROJECT_ROOT / "static" / "room.js").read_text(encoding="utf-8"))
    assert "3000" in js
    assert "data-poll-url" in js
    assert re.search(r"fetch\(\s*pollUrl\b", js), "room.js does not fetch the poll URL"
    assert "location.href" not in js
    assert 'getElementById("rating")' in js
    assert "replaceWith" in js or "importNode" in js
    assert "innerHTML" not in js
    assert "reload" not in js
    assert "post" not in js.lower()

    # When: reception marks it Done.
    _reception(client, staff_key, req_id, "done")
    assert _rows(app) == {req_id: (12, "Done", None)}

    # Then: the page (as fetched by the poll) asks the question with 5 stars, values 1-5.
    body = _page(client, room_url, 12, req_id)
    block = _rating_block(body)
    assert QUESTION in block
    assert _star_values(block) == ["1", "2", "3", "4", "5"]
    assert _star_values(body) == ["1", "2", "3", "4", "5"], "star buttons outside #rating"
    for b in _star_buttons(block):
        assert 'type="submit"' in b
        assert "disabled" not in b
    form = re.search(r"<form\b[^>]*>", block)
    assert form and 'method="post"' in form.group(0)
    action = re.search(r'action="([^"]*)"', form.group(0))
    assert action, "rating form has no action"
    action_url = urlparse(action.group(1).replace("&amp;", "&"))
    assert action_url.path == "/room/12/rating"
    assert parse_qs(action_url.query, keep_blank_values=True) == {"code": [room_code(12)]}
    assert re.search(r'<input type="hidden" name="id" value="%d">' % req_id, block)
    # Looking at the page stored nothing.
    assert _rows(app) == {req_id: (12, "Done", None)}


def test_A27_fourth_star_stores_4_and_thanks(app, client, staff_key, room_url):
    """
    Given my request is Done and not yet rated,
    When I tap the 4th star,
    Then the rating 4 is stored with that request and the page thanks me and
    no longer offers stars.
    """
    # Given: room 12's request is Done and not yet rated.
    req_id = _send(client, room_url, 12, "Towels")
    _make_done(client, staff_key, req_id)
    values = _star_values(_rating_block(_page(client, room_url, 12, req_id)))
    assert len(values) == 5
    fourth = values[3]
    assert fourth == "4"

    # When: the guest taps the 4th star (its name/value plus the hidden id).
    resp = _rate(client, room_url, 12, req_id, fourth)

    # Then: 4 is stored with that request and the guest goes back to the room page.
    _assert_rated_ok(resp, 12, req_id)
    assert _rows(app) == {req_id: (12, "Done", 4)}

    # The page thanks the guest and no longer offers stars or a rating form.
    body = _page(client, room_url, 12, req_id)
    block = _rating_block(body)
    assert "Thank you! You rated the service 4 out of 5." in block
    assert _star_buttons(body) == []
    assert QUESTION not in body
    assert "/rating" not in body
    assert not re.search(r'<form\b[^>]*class="rating', body)


def test_rejected_rating_page_polls_room_page(app, client, staff_key, room_url):
    """
    Robustness (not an acceptance criterion): a rating posted while the
    request is In progress is rejected with 400, and the page shown then
    still polls the room page (/room/12?code=<code>&sent=<id>), not the rating URL.
    """
    req_id = _send(client, room_url, 12, "Towels")
    _reception(client, staff_key, req_id, "start")

    resp = _rate(client, room_url, 12, req_id, "4")

    _assert_rejected(resp)
    assert _rows(app) == {req_id: (12, "In progress", None)}
    body = resp.get_data(as_text=True)
    assert "room.js" in body
    _assert_poll_url_is_room_page(body, 12, req_id)
    assert "/rating" not in _poll_url(body)
    assert _star_buttons(body) == []
