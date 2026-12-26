"""Acceptance tests for the guest request page (SPEC R1)."""
from html.parser import HTMLParser


class _InputCollector(HTMLParser):
    """Collects the attributes of every <input> element on a page."""

    def __init__(self):
        super().__init__()
        self.inputs = []

    def handle_starttag(self, tag, attrs):
        if tag == "input":
            self.inputs.append(dict(attrs))

    handle_startendtag = handle_starttag


class _SentBoxParser(HTMLParser):
    """Extracts the text of every <section class="sent"> confirmation box and
    the text of the <span id="status"> inside it."""

    def __init__(self):
        super().__init__()
        self.boxes = []          # text of each section.sent found
        self.status_texts = []   # text of each span#status inside a section.sent
        self._section_depth = 0  # >0 while inside a section.sent
        self._in_status = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "section":
            if self._section_depth:
                self._section_depth += 1
            elif "sent" in (attrs.get("class") or "").split():
                self._section_depth = 1
                self.boxes.append("")
        elif tag == "span" and self._section_depth and attrs.get("id") == "status":
            self._in_status = True
            self.status_texts.append("")

    def handle_endtag(self, tag):
        if tag == "section" and self._section_depth:
            self._section_depth -= 1
        elif tag == "span" and self._in_status:
            self._in_status = False

    def handle_data(self, data):
        if self._section_depth:
            self.boxes[-1] += data
        if self._in_status:
            self.status_texts[-1] += data


def _sent_box(html):
    parser = _SentBoxParser()
    parser.feed(html)
    return parser


def test_A3_room_page_shows_exactly_five_single_choice_types(client, room_url):
    """
    A3 (R1)
    Given I am on /room/12 with the right code (see R10),
    When I look at the request options,
    Then I see exactly the five types Towels, Cleaning, Maintenance, Water and
    Other, and I can select only one at a time.
    """
    # Given / When: open the guest page for room 12 and look at its options.
    response = client.get(room_url(12))
    assert response.status_code == 200

    parser = _InputCollector()
    parser.feed(response.get_data(as_text=True))
    radios = [a for a in parser.inputs if (a.get("type") or "").lower() == "radio"]

    # Then: exactly five options, exactly the five types, in no other form.
    assert len(radios) == 5, f"Expected 5 radio options, got {len(radios)}"
    assert sorted(r.get("value") for r in radios) == sorted(
        ["Towels", "Cleaning", "Maintenance", "Water", "Other"]
    )

    # Then: only one at a time -- all radios share one name, so the browser
    # allows a single selection, and none is pre-selected.
    assert {r.get("name") for r in radios} == {"type"}
    assert all("checked" not in r for r in radios), "No option should be pre-checked"


def _all_rows(app):
    """Return every row in the requests table of the app's temporary database."""
    import sqlite3

    conn = sqlite3.connect(app.config["DATABASE"])
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM requests")]
    finally:
        conn.close()


def test_A2_other_with_note_is_saved_for_room_12(app, client, room_url):
    """
    A2 (R1)
    Given I open /room/12 with the right code (see R10),
    When I choose "Other", type the note "Extra pillow please" and tap Send,
    Then the request is saved for room 12 with type "Other" and that note.
    """
    # Given: the guest page for room 12 opens.
    assert client.get(room_url(12)).status_code == 200

    # When: choose "Other", type the note, tap Send.
    response = client.post(
        room_url(12), data={"type": "Other", "note": "Extra pillow please"}
    )
    assert response.status_code in (302, 303), (
        f"Expected a redirect after Send, got {response.status_code}"
    )

    # Then: exactly one request saved for room 12, type Other, that note, Waiting.
    rows = _all_rows(app)
    assert len(rows) == 1, f"Expected exactly one saved request, got {len(rows)}"
    row = rows[0]
    assert row["room"] == 12
    assert row["type"] == "Other"
    assert row["note"] == "Extra pillow please"
    assert row["status"] == "Waiting"


def test_A15_invalid_room_numbers_are_rejected_and_nothing_saved(app, client):
    """
    A15 (R5)
    Given I open /room/abc, /room/0, /room/-5 or /room/10000, with or without
    a code,
    When the page loads or a request is sent,
    Then I see a clear message such as "Invalid room number" and no request
    can be saved.

    These rooms have no right code (room_url() cannot build one), so "with a
    code" uses a made-up code of the right shape.
    """
    for room in ["abc", "0", "-5", "10000"]:
        for url in (f"/room/{room}", f"/room/{room}?code=0123456789abcdef"):
            # Given / When: the page loads.
            page = client.get(url)
            assert page.status_code == 400, f"GET {url}: got {page.status_code}"
            assert "Invalid room number" in page.get_data(as_text=True), (
                f"GET {url} did not show 'Invalid room number'"
            )

            # Given / When: a request with a valid type is sent.
            sent = client.post(
                url, data={"type": "Towels", "note": "Two extra towels please"}
            )
            assert sent.status_code == 400, f"POST {url}: got {sent.status_code}"
            assert "Invalid room number" in sent.get_data(as_text=True), (
                f"POST {url} did not show 'Invalid room number'"
            )

    # Then: no request was saved.
    assert _all_rows(app) == [], "No request may be saved for an invalid room"


def test_A1_towels_send_shows_request_sent_and_waiting(client, room_url):
    """
    A1 (R1)
    Given I open /room/12 with the right code (see R10),
    When I tap "Towels" and Send,
    Then I see "Request sent" and its status "Waiting".
    """
    # Given: the guest page for room 12 opens, with no confirmation box yet.
    page = client.get(room_url(12))
    assert page.status_code == 200
    before = _sent_box(page.get_data(as_text=True))
    assert before.boxes == [], "The room page without ?sent= must not show a confirmation box"

    # When: tap "Towels" and Send, following the redirect back to the page.
    response = client.post(
        room_url(12), data={"type": "Towels"}, follow_redirects=True
    )

    # Then: exactly one confirmation box, which itself says "Request sent",
    # names the type "Towels" and shows the status "Waiting".
    assert response.status_code == 200
    after = _sent_box(response.get_data(as_text=True))
    assert len(after.boxes) == 1, (
        f"Expected one section.sent confirmation box, got {len(after.boxes)}"
    )
    box = after.boxes[0]
    assert "Request sent" in box, f"'Request sent' missing from box: {box!r}"
    assert "Towels" in box, f"'Towels' missing from box: {box!r}"
    assert "Waiting" in box, f"'Waiting' missing from box: {box!r}"
    assert [t.strip() for t in after.status_texts] == ["Waiting"], (
        f"Expected span#status to read exactly 'Waiting', got {after.status_texts!r}"
    )


def test_sent_id_out_of_range_is_ignored(client, room_url):
    """
    Robustness check (not an acceptance criterion): a ?sent= ID larger than
    SQLite's 64-bit integer range must be ignored, not crash the page.
    Previously it reached SQLite and raised OverflowError (HTTP 500).
    """
    for huge in ["99999999999999999999", "9223372036854775808"]:
        response = client.get(room_url(12, sent=huge))
        assert response.status_code == 200, (
            f"GET room 12 page with sent={huge}: got {response.status_code}"
        )
        html = response.get_data(as_text=True)

        # The normal request form is shown: the five type options and Send.
        inputs = _InputCollector()
        inputs.feed(html)
        radios = [a for a in inputs.inputs if (a.get("type") or "").lower() == "radio"]
        assert sorted(r.get("value") for r in radios) == sorted(
            ["Towels", "Cleaning", "Maintenance", "Water", "Other"]
        ), f"sent={huge}: normal form not shown"
        assert "Send" in html, f"sent={huge}: Send button missing"

        # No confirmation box.
        assert _sent_box(html).boxes == [], (
            f"sent={huge}: no confirmation box expected"
        )
