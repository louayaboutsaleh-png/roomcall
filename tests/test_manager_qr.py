"""Acceptance test for SPEC R10 (manager QR cards page): A34."""
import html
import re
from urllib.parse import parse_qs, urlparse

from app import room_code

DENIED = "Access denied"
RANGE_MESSAGE = "Please choose rooms from 1 to 9999"
SECRET_MESSAGE = "ROOM_SECRET is not set on the server, so no QR cards can be made."


def _cards(body):
    """Return [(room number text, data-url, url text)] for every card on the page."""
    cards = []
    for article in re.findall(r'<article class="card">(.*?)</article>', body, re.S):
        room = re.search(r'<p class="room">Room (\d+)</p>', article)
        data_url = re.search(r'<div class="qr"[^>]*data-url="([^"]*)"', article)
        url_text = re.search(r'<p class="url">([^<]*)</p>', article)
        assert room and data_url and url_text, f"incomplete card: {article!r}"
        cards.append((room.group(1), html.unescape(data_url.group(1)),
                      html.unescape(url_text.group(1)).strip()))
    return cards


def _assert_staff_headers(resp):
    assert resp.headers.get("Cache-Control") == "no-store"
    assert resp.headers.get("Referrer-Policy") == "no-referrer"


def _assert_no_cards(body, rooms):
    assert '<article class="card"' not in body
    assert 'class="qr"' not in body
    assert "data-url=" not in body
    assert '<section class="sheet"' not in body
    for n in rooms:
        code = room_code(n)
        if code:
            assert code not in body, f"room {n}'s code is in the page"


def _check_cards(client, body, expected_rooms):
    """Every expected room has exactly one card linking to its coded room page,
    and that link opens the room form."""
    cards = _cards(body)
    assert [int(r) for r, _, _ in cards] == list(expected_rooms)
    for room_text, data_url, url_text in cards:
        n = int(room_text)
        assert data_url == url_text
        link = urlparse(data_url)
        assert link.scheme in ("http", "https") and link.netloc, data_url
        assert link.path == f"/room/{n}"
        assert parse_qs(link.query, keep_blank_values=True) == {"code": [room_code(n)]}
    # Cards are grouped 6 per printable sheet.
    sheets = re.findall(r'<section class="sheet">(.*?)</section>', body, re.S)
    sizes = [s.count('<article class="card">') for s in sheets]
    assert sum(sizes) == len(expected_rooms)
    assert all(size == 6 for size in sizes[:-1]) and 1 <= sizes[-1] <= 6
    return cards


def test_A34_manager_qr_cards_ranges_and_access(app, client, staff_key, monkeypatch):
    """
    Given STAFF_KEY and ROOM_SECRET are set,
    When staff open /manager/qr?key=<right key>,
    Then they see printable QR cards for rooms 1 to 10, each linking to
    /room/<n>?code=<code for n>;
    When they open it with &from=101&to=110,
    Then they see cards for rooms 101 to 110 only;
    When from or to is not a room number from 1 to 9999, from is greater than
    to, or the range has more than 50 rooms,
    Then a clear message is shown and no cards;
    When ROOM_SECRET is not set,
    Then a clear message is shown and no cards;
    and When it is opened with no key or a wrong key, or STAFF_KEY is not set,
    Then access is denied and no codes are shown.

    Also checks: every response sends Cache-Control: no-store and
    Referrer-Policy: no-referrer, the staff key never appears in the HTML,
    and only local scripts are used (no CDN).
    """
    # Given: STAFF_KEY (staff_key fixture) and ROOM_SECRET (autouse fixture) are set.
    assert room_code(1)
    default_rooms = range(1, 11)

    # When: staff open /manager/qr with the right key.
    resp = client.get(f"/manager/qr?key={staff_key}")
    # Then: printable cards for rooms 1 to 10, each linking to its coded room page.
    assert resp.status_code == 200
    _assert_staff_headers(resp)
    body = resp.get_data(as_text=True)
    assert staff_key not in body
    cards = _check_cards(client, body, default_rooms)
    # Each link opens the room form.
    for _, data_url, _ in cards:
        link = urlparse(data_url)
        room_resp = client.get(f"{link.path}?{link.query}")
        assert room_resp.status_code == 200, data_url
        assert re.search(r'<form class="card"[^>]*>', room_resp.get_data(as_text=True)), data_url
    # Scripts are local only, and they are served.
    srcs = re.findall(r'<script\b[^>]*\bsrc="([^"]*)"', body)
    assert srcs, "no QR script on the page"
    for src in srcs:
        assert not re.match(r"^(https?:)?//", src, re.I), f"remote script: {src}"
        assert client.get(src).status_code == 200, src
    assert not re.search(r'src="(https?:)?//', body, re.I)

    # When: they open it with &from=101&to=110.
    resp = client.get(f"/manager/qr?key={staff_key}&from=101&to=110")
    # Then: cards for rooms 101 to 110 only.
    assert resp.status_code == 200
    _assert_staff_headers(resp)
    body = resp.get_data(as_text=True)
    assert staff_key not in body
    _check_cards(client, body, range(101, 111))
    for n in default_rooms:
        assert room_code(n) not in body

    # Exactly 50 rooms works.
    resp = client.get(f"/manager/qr?key={staff_key}&from=1&to=50")
    assert resp.status_code == 200
    _assert_staff_headers(resp)
    body = resp.get_data(as_text=True)
    assert staff_key not in body
    _check_cards(client, body, range(1, 51))

    # When: from/to is not a room number 1-9999, from > to, or more than 50 rooms.
    invalid = [
        ("from=0&to=5", range(1, 6)),
        ("from=1&to=0", range(1, 11)),
        ("from=10000&to=10005", range(9990, 10000)),
        ("from=9999&to=10000", [9999]),
        ("from=abc&to=10", range(1, 11)),
        ("from=1&to=abc", range(1, 11)),
        ("from=&to=10", range(1, 11)),
        ("from=1&to=", range(1, 11)),
        ("from=", range(1, 11)),
        ("to=", range(1, 11)),
        ("from=110&to=101", range(101, 111)),
        ("from=1&to=51", range(1, 52)),
        ("from=101&to=151", range(101, 152)),
    ]
    for query, rooms in invalid:
        resp = client.get(f"/manager/qr?key={staff_key}&{query}")
        # Then: a clear message and no cards (and no room code).
        assert resp.status_code == 400, query
        _assert_staff_headers(resp)
        body = resp.get_data(as_text=True)
        assert RANGE_MESSAGE in body, query
        assert staff_key not in body, query
        _assert_no_cards(body, list(rooms) + list(default_rooms))

    # When: ROOM_SECRET is not set.
    codes_before = {n: room_code(n) for n in default_rooms}
    monkeypatch.delenv("ROOM_SECRET")
    resp = client.get(f"/manager/qr?key={staff_key}")
    # Then: a clear message and no cards.
    assert resp.status_code == 503
    _assert_staff_headers(resp)
    body = resp.get_data(as_text=True)
    assert SECRET_MESSAGE in body
    assert staff_key not in body
    _assert_no_cards(body, [])
    for code in codes_before.values():
        assert code not in body
    monkeypatch.setenv("ROOM_SECRET", "test-only-not-a-real-room-secret")
    assert {n: room_code(n) for n in default_rooms} == codes_before

    # When: opened with no key, a wrong key, or STAFF_KEY not set.
    def assert_denied(url):
        resp = client.get(url)
        # Then: access is denied and no codes are shown.
        assert resp.status_code == 403, url
        _assert_staff_headers(resp)
        body = resp.get_data(as_text=True)
        assert DENIED in body, url
        assert staff_key not in body, url
        _assert_no_cards(body, list(default_rooms) + list(range(101, 111)))

    assert_denied("/manager/qr")
    assert_denied("/manager/qr?key=")
    assert_denied("/manager/qr?from=101&to=110")
    assert_denied("/manager/qr?key=wrong-test-key")
    assert_denied("/manager/qr?key=wrong-test-key&from=101&to=110")
    assert_denied(f"/manager/qr?key={staff_key}x")

    monkeypatch.setenv("STAFF_KEY", "")
    assert_denied("/manager/qr")
    assert_denied("/manager/qr?key=")
    assert_denied(f"/manager/qr?key={staff_key}")

    monkeypatch.delenv("STAFF_KEY")
    assert_denied("/manager/qr")
    assert_denied("/manager/qr?key=")
    assert_denied(f"/manager/qr?key={staff_key}&from=101&to=110")
