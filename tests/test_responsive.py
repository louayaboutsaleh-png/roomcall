"""Tests for the responsive layout (SPEC R6: A16, A17).

The Flask test client cannot render pages, so these tests check the HTML the
server sends and the rules in static/style.css that make the layout fit a
375px phone and a laptop. Real rendering must still be checked by hand.
"""
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CSS_PATH = PROJECT_ROOT / "static" / "style.css"

VIEWPORT_META = '<meta name="viewport" content="width=device-width, initial-scale=1">'

# 375px phone minus 2 x 16px padding on <main>: anything fixed wider than this
# would force horizontal scrolling.
PHONE_CONTENT_WIDTH_PX = 343


# ---------- helpers ----------

def _css():
    """style.css with /* comments */ removed."""
    text = CSS_PATH.read_text(encoding="utf-8")
    return re.sub(r"/\*.*?\*/", "", text, flags=re.S)


def _css_rule(css, selector):
    """Return the combined declarations of every rule whose selector list
    contains `selector` exactly. Fails clearly if no such rule exists."""
    bodies = []
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        names = [s.strip() for s in selectors.split(",")]
        if selector in names:
            bodies.append(body)
    assert bodies, f"CSS rule for selector {selector!r} not found in static/style.css"
    return ";".join(bodies)


def _decl(rule_body, prop):
    """Return the value of `prop` in a rule body (last one wins), or None."""
    value = None
    for m in re.finditer(r"(?<![\w-])" + re.escape(prop) + r"\s*:\s*([^;]+)", rule_body):
        value = m.group(1).strip()
    return value


def _assert_no_wide_fixed_widths(css):
    """No `width` or `min-width` in px wider than the phone content area.
    `max-width` is allowed (it only limits, never forces, width)."""
    too_wide = [
        m.group(0)
        for m in re.finditer(r"(?<![\w-])((?:min-)?width)\s*:\s*(\d+(?:\.\d+)?)px", css)
        if float(m.group(2)) > PHONE_CONTENT_WIDTH_PX
    ]
    assert not too_wide, f"Fixed widths wider than {PHONE_CONTENT_WIDTH_PX}px: {too_wide}"


def _assert_main_centred_column(css):
    main = _css_rule(css, "main")
    assert _decl(main, "max-width") is not None, "main has no max-width"
    margin = _decl(main, "margin")
    assert margin is not None and re.fullmatch(r"0(px)?\s+auto", margin), (
        f"main margin should be '0 auto', got {margin!r}"
    )


def _assert_viewport_ok(body):
    assert VIEWPORT_META in body
    assert "user-scalable=no" not in body
    assert "maximum-scale" not in body


def _open_requests_section(body):
    """Return the HTML of the #open-requests block (up to the reception.js script tag)."""
    start = body.find('id="open-requests"')
    assert start != -1, 'id="open-requests" not found in body'
    end = body.find("reception.js", start)
    assert end != -1, "reception.js script tag not found after #open-requests"
    return body[start:end]


# ---------- tests ----------

def test_A16_room_page_fits_375px_phone(client, room_url):
    """
    Given a 375px-wide phone screen,
    When I open `/room/12` with the right code (see R10),
    Then all request buttons, the note field and Send are visible and tappable
    without horizontal scrolling.

    Also checks the five rating stars (R9, same page once Done) fit in one
    row at 375px: 5 x 44px minimum plus gaps inside the card padding.

    The test client cannot render, so this checks the HTML and CSS that make
    the page fit a phone. Real rendering (no horizontal scroll, controls
    visible and tappable) can only be checked by hand in a browser at 375px
    and at about 1366px.
    """
    # Given: a phone-width screen is set up by the viewport meta tag and CSS.
    # When: the guest opens /room/12 with the right code (see R10).
    resp = client.get(room_url(12))
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)

    # Then: the page scales to the device width and zoom is not blocked.
    _assert_viewport_ok(body)
    assert "style.css" in body

    # All five request buttons, the note field and Send are present.
    type_labels = re.findall(
        r'<label class="type">\s*<input type="radio"[^>]*>', body
    )
    assert len(type_labels) == 5, f"expected 5 type buttons, found {len(type_labels)}"
    assert len(re.findall(r'<input type="radio"', body)) == 5
    assert '<textarea id="note"' in body
    assert re.search(r'<button type="submit">\s*Send\s*</button>', body)

    # The CSS keeps everything inside the screen width.
    css = _css()
    star = _css_rule(css, "*")
    assert _decl(star, "box-sizing") == "border-box"
    _assert_main_centred_column(css)

    textarea = _css_rule(css, "textarea")
    assert _decl(textarea, "width") == "100%"
    assert _decl(textarea, "resize") == "vertical"

    button = _css_rule(css, "button")
    assert _decl(button, "width") == "100%"

    types = _css_rule(css, ".types")
    columns = _decl(types, "grid-template-columns")
    assert columns is not None and "minmax(0, 1fr)" in columns, (
        f".types grid-template-columns should use minmax(0, 1fr), got {columns!r}"
    )

    _assert_no_wide_fixed_widths(css)

    # The rating stars (R9) shown on the same page once Done share one row:
    # 5 x min-width plus 4 gaps must fit inside a card on a 375px phone.
    stars = _css_rule(css, ".stars")
    assert _decl(stars, "display") == "flex"
    gap = re.fullmatch(r"(\d+(?:\.\d+)?)px", _decl(stars, "gap") or "")
    assert gap, f".stars gap should be set in px, got {_decl(stars, 'gap')!r}"
    star_btn = _css_rule(css, ".stars button")
    assert _decl(star_btn, "width") == "auto"
    min_w = re.fullmatch(r"(\d+(?:\.\d+)?)px", _decl(star_btn, "min-width") or "")
    assert min_w, f".stars button min-width should be set in px"
    assert float(min_w.group(1)) >= 44, "star buttons narrower than a 44px tap target"
    card_pad = re.fullmatch(r"(\d+(?:\.\d+)?)px", _decl(_css_rule(css, ".card"), "padding") or "")
    assert card_pad, ".card padding should be a single px value"
    row = 5 * float(min_w.group(1)) + 4 * float(gap.group(1))
    available = PHONE_CONTENT_WIDTH_PX - 2 * float(card_pad.group(1))
    assert row <= available, f"star row needs {row}px, only {available}px available at 375px"

    # Text is large enough to read and tap on a phone.
    font_size = _decl(_css_rule(css, "body"), "font-size")
    m = re.fullmatch(r"(\d+(?:\.\d+)?)px", font_size or "")
    assert m, f"body font-size should be set in px, got {font_size!r}"
    assert float(m.group(1)) >= 16


def _reception_item(body, title):
    """Return the one <li class="request"> in #open-requests whose title is `title`."""
    section = _open_requests_section(body)
    items = re.findall(r'<li class="request">(.*?)</li>', section, flags=re.S)
    matching = [li for li in items if title in li]
    assert len(matching) == 1, f"{title} not found exactly once in #open-requests"
    return matching[0]


def _assert_button_full_width_and_usable(css, selector):
    """The button inherits the full-width base rule and nothing undoes it."""
    assert _decl(_css_rule(css, "button"), "width") == "100%"
    for selectors, rule in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        names = [n.strip() for n in selectors.split(",")]
        if selector in names or ".request form button" in names:
            width = _decl(rule, "width")
            assert width in (None, "100%"), f"{selector} width overridden to {width!r}"
            for prop, bad in (("display", "none"), ("visibility", "hidden"),
                              ("pointer-events", "none")):
                assert _decl(rule, prop) != bad, f"{selector} has {prop}: {bad}"


def test_A17_reception_fits_phone_and_laptop(client, staff_key, room_url):
    """
    Given a 375px-wide phone screen and a laptop screen,
    When reception opens `/reception`,
    Then the list of requests and the Done buttons are readable and usable on
    both without horizontal scrolling.

    The test client cannot render, so this checks the HTML and CSS that make
    the list fit a phone (long notes wrap, full-width buttons, no fixed wide
    widths) and a laptop (a centred column of limited width). Real rendering
    (no horizontal scroll, readable, buttons usable) can only be checked by
    hand in a browser at 375px and at about 1366px.

    Since R8 a Done button only appears on an In progress request, so the
    request is started first. The Start button of a Waiting request is also
    checked to be full width and usable.
    """
    # Given: two open requests with long unbroken notes that could overflow;
    # room 9999 is started (In progress), room 8888 stays Waiting.
    long_note = "x" * 200
    resp = client.post(room_url(9999), data={"type": "Maintenance", "note": long_note})
    assert resp.status_code == 302
    started_id = int(parse_qs(urlparse(resp.headers["Location"]).query)["sent"][0])
    resp = client.post(room_url(8888), data={"type": "Water", "note": long_note})
    assert resp.status_code == 302
    resp = client.post(
        "/reception", query_string={"key": staff_key},
        data={"id": str(started_id), "action": "start"},
    )
    assert resp.status_code == 303

    # When: reception opens /reception with the staff key.
    resp = client.get("/reception", query_string={"key": staff_key})
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)

    # Then: the page scales to the device width.
    _assert_viewport_ok(body)

    # The In progress request, its note and its Done button are in the same list item.
    item = _reception_item(body, "Room 9999 – Maintenance")
    assert re.search(r'class="request-note">\s*' + long_note + r"\s*<", item)
    assert re.search(r'<button type="submit">\s*Done\s*</button>', item)
    assert "Start" not in item

    # The Waiting request has a Start button (submit, not disabled) in its item.
    waiting = _reception_item(body, "Room 8888 – Water")
    assert re.search(r'class="request-note">\s*' + long_note + r"\s*<", waiting)
    start_btn = re.search(r'<button type="submit" class="start">\s*Start\s*</button>', waiting)
    assert start_btn, "Start button not found for the Waiting request"
    assert "disabled" not in start_btn.group(0)

    # Phone: long notes wrap, Done and Start fill the width, nothing is fixed too wide.
    css = _css()
    assert _decl(_css_rule(css, ".request-note"), "overflow-wrap") == "anywhere"
    _assert_button_full_width_and_usable(css, ".request form button")
    _assert_button_full_width_and_usable(css, ".request form button.start")
    _assert_no_wide_fixed_widths(css)

    # Laptop: content sits in a centred, readable column.
    _assert_main_centred_column(css)
