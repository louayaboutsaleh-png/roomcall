"""Acceptance tests for SPEC R2: the privacy texts on the guest page and the fields that are stored."""
import sqlite3
from html.parser import HTMLParser

PRIVACY_LINE = "Only the room number, request type, note, status, time sent, time done and rating are stored."
NOTE_HINT = "Please don't write your name or phone number."


class _EventParser(HTMLParser):
    """Records every start tag, end tag and text chunk in document order.
    convert_charrefs=True, so entities such as &#39; arrive decoded."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.events = []

    def handle_starttag(self, tag, attrs):
        self.events.append(("start", tag, dict(attrs)))

    def handle_startendtag(self, tag, attrs):
        self.events.append(("start", tag, dict(attrs)))
        self.events.append(("end", tag))

    def handle_endtag(self, tag):
        self.events.append(("end", tag))

    def handle_data(self, data):
        self.events.append(("data", data))


def _events(html):
    parser = _EventParser()
    parser.feed(html)
    parser.close()
    return parser.events


def _norm(text):
    return " ".join(text.split())


def _element_texts(events, match):
    """Return the whitespace-normalised text of each element whose start tag
    satisfies match(tag, attrs). Nested elements of the same tag are tracked."""
    texts = []
    i = 0
    while i < len(events):
        ev = events[i]
        if ev[0] == "start" and match(ev[1], ev[2]):
            tag, depth, buf = ev[1], 1, []
            j = i + 1
            while j < len(events) and depth:
                e = events[j]
                if e[0] == "start" and e[1] == tag:
                    depth += 1
                elif e[0] == "end" and e[1] == tag:
                    depth -= 1
                elif e[0] == "data":
                    buf.append(e[1])
                j += 1
            texts.append(_norm("".join(buf)))
        i += 1
    return texts


def _has_class(name):
    return lambda tag, attrs: name in (attrs.get("class") or "").split()


def _has_id(value):
    return lambda tag, attrs: attrs.get("id") == value


def _check_privacy_line(html, where):
    texts = _element_texts(_events(html), _has_class("privacy"))
    assert len(texts) == 1, (
        f"{where}: expected exactly one .privacy element, got {len(texts)}"
    )
    assert texts[0] == PRIVACY_LINE, f"{where}: .privacy text was {texts[0]!r}"


def _check_note_hint(html, where):
    events = _events(html)

    # The note box is described by the hint.
    textareas = [e for e in events if e[0] == "start" and e[1] == "textarea"
                 and e[2].get("id") == "note"]
    assert len(textareas) == 1, (
        f"{where}: expected one textarea#note, got {len(textareas)}"
    )
    assert textareas[0][2].get("aria-describedby") == "note-hint", (
        f"{where}: textarea#note aria-describedby is "
        f"{textareas[0][2].get('aria-describedby')!r}"
    )

    # Directly under the note box: the first non-whitespace event after
    # </textarea> is <p id="note-hint">.
    ends = [i for i, e in enumerate(events) if e == ("end", "textarea")]
    assert ends, f"{where}: no </textarea> found"
    following = [
        e for e in events[ends[0] + 1:]
        if not (e[0] == "data" and not e[1].strip())
    ]
    assert following, f"{where}: nothing follows </textarea>"
    first = following[0]
    assert first[0] == "start" and first[1] == "p" and first[2].get("id") == "note-hint", (
        f"{where}: first element after </textarea> is {first!r}, "
        "expected <p id=\"note-hint\">"
    )

    # Exactly one hint, with exactly the promised text.
    texts = _element_texts(events, _has_id("note-hint"))
    assert len(texts) == 1, (
        f"{where}: expected exactly one element with id note-hint, got {len(texts)}"
    )
    assert texts[0] == NOTE_HINT, f"{where}: note-hint text was {texts[0]!r}"


def test_A4_room_page_states_what_is_stored(client, room_url):
    """
    A4 (R2)
    Given I open /room/12 with the right code (see R10),
    When the page loads,
    Then I see one line stating that only the room number, request type,
    note, status, time sent, time done and rating are stored.
    """
    # Given / When: open the guest page for room 12.
    page = client.get(room_url(12))
    assert page.status_code == 200

    # Then: exactly one privacy line with exactly that text.
    _check_privacy_line(page.get_data(as_text=True), "GET /room/12")

    # Then (also): the line stays on the error re-render after a bad type.
    bad = client.post(room_url(12), data={"type": "Pizza"})
    assert bad.status_code == 400, f"POST Pizza: got {bad.status_code}"
    _check_privacy_line(bad.get_data(as_text=True), "POST /room/12 type=Pizza")


def test_A19_note_hint_directly_under_note_box(client, room_url):
    """
    A19 (R2)
    Given I open /room/12 with the right code (see R10),
    When the page loads,
    Then I see the hint "Please don't write your name or phone number."
    directly under the note box.
    """
    # Given / When: open the guest page for room 12.
    page = client.get(room_url(12))
    assert page.status_code == 200

    # Then: the hint is the very next element after the note box.
    _check_note_hint(page.get_data(as_text=True), "GET /room/12")

    # Then (also): same on the error re-render after a bad type.
    bad = client.post(room_url(12), data={"type": "Pizza"})
    assert bad.status_code == 400, f"POST Pizza: got {bad.status_code}"
    _check_note_hint(bad.get_data(as_text=True), "POST /room/12 type=Pizza")


def test_A5_extra_fields_are_not_stored(app, client, room_url):
    """
    A5 (R2)
    Given a guest sends a request for room 12 with the right code, and the
    submission also contains extra fields such as name, phone or email,
    When the request is saved,
    Then the stored record contains only room number, type, note, status,
    time sent, time done, rating and an internal ID, and none of the extra fields.
    """
    # Given: a submission with made-up personal data in extra fields.
    extras = {
        "name": "Jane Example",
        "phone": "+15550100",
        "email": "jane@example.com",
    }
    form = {"type": "Towels", "note": "Two towels please", **extras}

    # When: the guest sends it.
    resp = client.post(room_url(12), data=form)
    assert resp.status_code in (302, 303), f"POST: got {resp.status_code}"

    # Then: read the database directly.
    conn = sqlite3.connect(app.config["DATABASE"])
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute("SELECT * FROM requests").fetchall()
        assert len(rows) == 1, f"expected 1 row in requests, got {len(rows)}"
        row = rows[0]
        assert set(row.keys()) == {
            "id", "room", "type", "note", "status", "created_at", "done_at", "rating"
        }, f"requests columns were {sorted(row.keys())}"
        assert row["room"] == 12
        assert row["type"] == "Towels"
        assert row["note"] == "Two towels please"
        assert row["status"] == "Waiting"
        assert row["id"] is not None
        assert row["created_at"]
        assert row["done_at"] is None
        assert row["rating"] is None

        # Then: the schema has no name/phone/email-like columns.
        cols = [r["name"].lower() for r in conn.execute("PRAGMA table_info(requests)")]
        for bad in ("name", "phone", "email", "mail", "tel"):
            assert not any(bad in c for c in cols), (
                f"requests has a {bad!r}-like column: {cols}"
            )

        # Then: the extra values appear nowhere in any table.
        tables = [r["name"] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )]
        for table in tables:
            for r in conn.execute(f'SELECT * FROM "{table}"'):
                for value in tuple(r):
                    text = str(value)
                    for extra in extras.values():
                        assert extra not in text, (
                            f"{extra!r} found in table {table!r}: {text!r}"
                        )
    finally:
        conn.close()

    # Then (also): the follow-up page does not echo the extra values back.
    page = client.get(resp.headers["Location"])
    assert page.status_code == 200, f"follow-up page: got {page.status_code}"
    html = page.get_data(as_text=True)
    for extra in extras.values():
        assert extra not in html, f"follow-up page echoes {extra!r}"
