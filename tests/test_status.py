"""Tests for the In progress status (SPEC R8: A21, A22, A23, A24, A25)."""
import colorsys
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse

PROJECT_ROOT = Path(__file__).resolve().parent.parent


# ---------- helpers ----------

def _send(client, room_url, room, req_type):
    """Send a request from a room page (with its right code) and return its new ID."""
    resp = client.post(room_url(room), data={"type": req_type})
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


def _strip_js_comments(src):
    """Remove // line comments and /* */ block comments from JS source."""
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"//[^\n]*", "", src)


def _guest_pill(body):
    """Return (class attribute of the pill around #status, #status text), or None."""
    match = re.search(
        r'<span class="([^"]*)"><span id="status">(.*?)</span></span>', body, flags=re.S
    )
    return (match.group(1), match.group(2)) if match else None


def _css():
    src = (PROJECT_ROOT / "static" / "style.css").read_text(encoding="utf-8")
    return re.sub(r"/\*.*?\*/", "", src, flags=re.S)


def _css_vars(css):
    """Return {--name: value} for every custom property in :root."""
    root = re.search(r":root\s*\{(.*?)\}", css, flags=re.S)
    assert root, "no :root block in style.css"
    return {m.group(1): m.group(2).strip()
            for m in re.finditer(r"(--[\w-]+)\s*:\s*([^;]+);", root.group(1))}


def _css_rule(css, selector):
    """Return {property: value} for the rule whose selector is exactly `selector`."""
    match = re.search(r"(?:^|[}\s])" + re.escape(selector) + r"\s*\{([^}]*)\}", css)
    assert match, "no CSS rule for %s" % selector
    return {m.group(1).strip(): m.group(2).strip()
            for m in re.finditer(r"([\w-]+)\s*:\s*([^;]+);?", match.group(1))}


def _hex_rgb(value):
    match = re.fullmatch(r"#([0-9a-fA-F]{6})", value.strip())
    assert match, "expected a #rrggbb colour, got %r" % value
    h = match.group(1)
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _hue(rgb):
    return colorsys.rgb_to_hls(*rgb)[0] * 360


def _luminance(rgb):
    def lin(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a, b):
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


# ---------- tests ----------

def test_A21_waiting_request_shows_start_not_done(app, client, staff_key, room_url):
    """
    Given room 12's "Towels" request is Waiting,
    When reception opens /reception,
    Then it shows a "Start" button and no "Done" button for that request.
    """
    # Given: room 12 sent "Towels"; it is Waiting.
    request_id = _send(client, room_url, 12, "Towels")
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


def test_A22_start_moves_request_to_in_progress(app, client, staff_key, room_url):
    """
    Given room 12's "Towels" request is Waiting on /reception,
    When reception taps "Start",
    Then the request stays in the open list with status "In progress",
    and shows a "Done" button instead of "Start".
    """
    # Given: room 12's Towels request is Waiting and shows Start.
    request_id = _send(client, room_url, 12, "Towels")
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


def test_A23_skipped_or_backward_steps_are_rejected(app, client, staff_key, room_url):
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
    request_id = _send(client, room_url, 12, "Towels")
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


def test_A24_guest_sees_in_progress_without_reload(app, client, staff_key, room_url):
    """
    Given I sent a request from room 12,
    When reception taps "Start",
    Then my page shows the status "In progress" within 3 seconds without reloading.

    The guest's page is room 12's page with the right code (see R10).

    The test client cannot run JS, so this checks both halves: room.js polls
    every 3000 ms with a GET and copies both the #status text and the pill's
    className; and the server response it fetches shows "In progress".
    """
    # Given: room 12 sent a request; the guest's page shows Waiting and polls.
    request_id = _send(client, room_url, 12, "Towels")
    resp = client.get(room_url(12, sent=request_id))
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert _guest_pill(body) == ("pill pill-waiting", "Waiting")
    assert "room.js" in body

    js = _strip_js_comments(
        (PROJECT_ROOT / "static" / "room.js").read_text(encoding="utf-8")
    )
    assert "3000" in js
    assert "fetch(" in js
    assert "reload" not in js
    assert "post" not in js.lower()
    assert re.search(r"\.textContent\s*=\s*fresh\.textContent", js)
    assert re.search(
        r"current\.parentNode\.className\s*=\s*fresh\.parentNode\.className", js
    ), "room.js does not copy the pill's className"

    # When: reception taps "Start".
    _post_action(client, staff_key, request_id, "start")

    # Then: the next poll (a GET, no resend) shows "In progress", polling continues,
    # and the response is not cached.
    resp = client.get(room_url(12, sent=request_id))
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert _guest_pill(body) == ("pill pill-in-progress", "In progress")
    assert "room.js" in body
    assert "no-store" in resp.headers.get("Cache-Control", "")
    assert _rows(app) == {request_id: (12, "In progress", None)}


def test_A25_status_colours_amber_blue_green(app, client, staff_key, room_url):
    """
    Given I am on room 12's page after sending a request,
    When its status is Waiting, In progress or Done,
    Then the status is shown in amber, blue or green respectively.

    Checks the pill class for each status, that each class's CSS rule uses
    the amber / blue / green variables, that the blue variables have a hue
    of roughly 200-240 degrees, and that text-on-background contrast is at
    least 4.5:1 for all three.
    """
    css = _css()
    variables = _css_vars(css)
    expected = {
        "Waiting": ("pill-waiting", "amber"),
        "In progress": ("pill-in-progress", "blue"),
        "Done": ("pill-done", "green"),
    }

    # Given: room 12 sent a request.
    request_id = _send(client, room_url, 12, "Towels")

    for status, action in (("Waiting", None), ("In progress", "start"), ("Done", "done")):
        # When: its status is Waiting, then In progress, then Done.
        if action:
            _post_action(client, staff_key, request_id, action)
        resp = client.get(room_url(12, sent=request_id))
        assert resp.status_code == 200

        # Then: the pill has the matching class ...
        css_class, colour = expected[status]
        assert _guest_pill(resp.get_data(as_text=True)) == ("pill " + css_class, status)

        # ... whose rule uses that colour's text and background variables ...
        rule = _css_rule(css, "." + css_class)
        assert rule.get("color") == "var(--%s-text)" % colour, (css_class, rule)
        assert rule.get("background") == "var(--%s-bg)" % colour, (css_class, rule)

        # ... with readable contrast.
        text = _hex_rgb(variables["--%s-text" % colour])
        bg = _hex_rgb(variables["--%s-bg" % colour])
        ratio = _contrast(text, bg)
        assert ratio >= 4.5, "%s contrast %.2f:1 is below 4.5:1" % (colour, ratio)

    # The blue really is blue.
    for name in ("--blue-bg", "--blue-text"):
        hue = _hue(_hex_rgb(variables[name]))
        assert 200 <= hue <= 240, "%s hue is %.0f degrees, not blue" % (name, hue)
