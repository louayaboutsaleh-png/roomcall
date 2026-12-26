"""Acceptance tests for SPEC R10 (secret room code) on the room page and send:
A30, A31 and A32.

The rating endpoint's own code check (A29's code clause) is tested in
test_rating.py (test_A29_...). Here, the A15 checks in test_A30 also cover
POST /room/<n>/rating and the Referrer-Policy on "Invalid room number" pages.
"""
import re
import sqlite3
from urllib.parse import parse_qs, urlparse

import pytest

from app import room_code

SCAN_MESSAGE = "Please scan the QR card in your room"
INVALID_ROOM = "Invalid room number"
NOTE = "Two extra towels please"


def _rows(app):
    """Return every stored request as (room, type, note, status)."""
    conn = sqlite3.connect(app.config["DATABASE"])
    try:
        return conn.execute(
            "SELECT room, type, note, status FROM requests ORDER BY id"
        ).fetchall()
    finally:
        conn.close()


def _assert_no_form(body):
    """No request form: no <form>, no type radios, no Send button, no note box."""
    assert "<form" not in body
    assert 'name="type"' not in body
    assert 'type="radio"' not in body
    assert "<textarea" not in body
    assert not re.search(r"<button\b", body)
    assert not re.search(r">\s*Send\s*<", body)


def _assert_scan_page(resp):
    body = resp.get_data(as_text=True)
    assert SCAN_MESSAGE in body
    _assert_no_form(body)
    return body


def _wrong_codes():
    """Codes for room 12 that are not the right one (A31)."""
    right = room_code(12)
    flipped = ("0" if right[0] != "0" else "1") + right[1:]
    upper = right.upper()
    assert upper != right, "test needs a code with letters to check case"
    return {
        "no code": None,
        "empty code": "",
        "wrong code": flipped,
        "room 13's code": room_code(13),
        "uppercase code": upper,
        "code with extra characters": right + "x",
    }


def _query(code):
    return {} if code is None else {"code": code}


def test_A30_right_code_shows_form_and_send_is_saved(app, client, room_url):
    """
    Given ROOM_SECRET is set,
    When I open /room/12 with the code for room 12,
    Then I see the request form and can send a request.

    Also checks: A15 still answers "Invalid room number" (not the scan
    message) with or without a code, on GET, POST send and POST rating, and
    guest pages (including "Invalid room number" pages) send
    Referrer-Policy: no-referrer.
    """
    # Given: ROOM_SECRET is set (autouse room_secret fixture).
    code = room_code(12)
    assert code

    # When: I open /room/12 with room 12's code.
    resp = client.get(room_url(12))

    # Then: I see the request form.
    assert resp.status_code == 200
    assert resp.headers.get("Referrer-Policy") == "no-referrer"
    body = resp.get_data(as_text=True)
    assert SCAN_MESSAGE not in body
    form = re.search(r'<form class="card"[^>]*>', body)
    assert form, "no request form on the page"
    action = urlparse(re.search(r'action="([^"]*)"', form.group(0)).group(1).replace("&amp;", "&"))
    assert action.path == "/room/12"
    assert parse_qs(action.query, keep_blank_values=True) == {"code": [code]}
    assert len(re.findall(r'<input type="radio" name="type"', body)) == 5
    assert re.search(r"<button\b[^>]*>\s*Send\s*</button>", body)

    # And: I can send a request; it is saved for room 12.
    resp = client.post(room_url(12), data={"type": "Towels", "note": NOTE})
    assert resp.status_code == 302
    loc = urlparse(resp.headers["Location"])
    assert loc.path == "/room/12"
    query = parse_qs(loc.query, keep_blank_values=True)
    assert query["code"] == [code]
    assert set(query) == {"code", "sent"}
    assert _rows(app) == [(12, "Towels", NOTE, "Waiting")]

    sent_page = client.get(loc.path + "?" + loc.query)
    assert sent_page.status_code == 200
    assert sent_page.headers.get("Referrer-Policy") == "no-referrer"
    assert "Request sent" in sent_page.get_data(as_text=True)

    # Referrer-Policy also on the validation error page and the scan page.
    bad = client.post(room_url(12), data={"type": "Pizza"})
    assert bad.status_code == 400
    assert bad.headers.get("Referrer-Policy") == "no-referrer"
    scan = client.get("/room/12")
    assert scan.headers.get("Referrer-Policy") == "no-referrer"
    assert len(_rows(app)) == 1

    # A15 still first: invalid room numbers give "Invalid room number", with or without a code.
    for number in ("abc", "0", "-5", "10000"):
        for query in ({}, {"code": code}, {"code": "anything"}):
            for resp in (
                client.get("/room/%s" % number, query_string=query),
                client.post("/room/%s" % number, query_string=query,
                            data={"type": "Towels", "note": NOTE}),
                client.post("/room/%s/rating" % number, query_string=query,
                            data={"id": "1", "rating": "5"}),
            ):
                assert resp.status_code == 400, (number, query)
                assert resp.headers.get("Referrer-Policy") == "no-referrer", (number, query)
                text = resp.get_data(as_text=True)
                assert INVALID_ROOM in text, (number, query)
                assert SCAN_MESSAGE not in text, (number, query)
    assert len(_rows(app)) == 1


def test_A31_without_right_code_scan_message_and_nothing_saved(app, client, room_url):
    """
    Given ROOM_SECRET is set,
    When I open /room/12 with no code, a wrong code, or the code for room 13,
    Then I see a message that I must scan the QR card in my room, no request
    form is shown, and a request sent directly to the server for room 12
    without the right code is rejected and nothing is saved.
    """
    # Given: ROOM_SECRET is set; room 12 has one existing request (sent with the right code).
    resp = client.post(room_url(12), data={"type": "Maintenance", "note": "Fake note qv3"})
    assert resp.status_code == 302
    sent_id = parse_qs(urlparse(resp.headers["Location"]).query)["sent"][0]
    before = _rows(app)
    assert before == [(12, "Maintenance", "Fake note qv3", "Waiting")]

    for label, code in _wrong_codes().items():
        # When: I open /room/12 with this code.
        page = client.get("/room/12", query_string=_query(code))
        # Then: 403, scan message, no form.
        assert page.status_code == 403, label
        _assert_scan_page(page)

        # When: a request is sent directly to the server with this code.
        post = client.post("/room/12", query_string=_query(code),
                           data={"type": "Towels", "note": NOTE})
        # Then: rejected, nothing saved.
        assert post.status_code == 403, label
        assert "Location" not in post.headers, label
        _assert_scan_page(post)
        assert _rows(app) == before, label

        # When: the status poll for the existing request is opened with this code.
        poll = client.get("/room/12", query_string={**_query(code), "sent": sent_id})
        # Then: the request's status, type and note are not shown.
        assert poll.status_code == 403, label
        body = _assert_scan_page(poll)
        for secret_text in ("Waiting", "Maintenance", "Fake note qv3", "Request sent"):
            assert secret_text not in body, (label, secret_text)

    assert _rows(app) == before


@pytest.mark.parametrize("secret_state", ["unset", "empty"])
def test_A32_room_secret_not_set_no_request_can_be_sent(app, client, monkeypatch, secret_state):
    """
    Given ROOM_SECRET is not set on the server,
    When anyone opens any room page, with or without a code,
    Then no request can be sent.
    """
    # Given: the code that was right while ROOM_SECRET was set; then the secret is removed.
    old_right = room_code(12)
    assert old_right
    if secret_state == "unset":
        monkeypatch.delenv("ROOM_SECRET", raising=False)
    else:
        monkeypatch.setenv("ROOM_SECRET", "")
    assert room_code(12) is None

    codes = {
        "previously right code": old_right,
        "other code": "f" * 16,
        "any text": "anything",
        "empty code": "",
        "no code": None,
    }
    for label, code in codes.items():
        for room in ("12", "1", "9999"):
            # When: anyone opens the room page.
            page = client.get("/room/%s" % room, query_string=_query(code))
            # Then: no form is shown.
            assert page.status_code != 200, (label, room)
            _assert_scan_page(page)

            # And: a request sent directly saves nothing.
            post = client.post("/room/%s" % room, query_string=_query(code),
                               data={"type": "Towels", "note": NOTE})
            assert post.status_code not in (200, 302, 303), (label, room)
            assert "Location" not in post.headers, (label, room)
            _assert_no_form(post.get_data(as_text=True))
            assert _rows(app) == [], (label, room)
