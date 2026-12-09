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


def test_A3_room_page_shows_exactly_five_single_choice_types(client):
    """
    A3 (R1)
    Given I am on /room/12,
    When I look at the request options,
    Then I see exactly the five types Towels, Cleaning, Maintenance, Water and
    Other, and I can select only one at a time.
    """
    # Given / When: open the guest page for room 12 and look at its options.
    response = client.get("/room/12")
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


def test_A2_other_with_note_is_saved_for_room_12(app, client):
    """
    A2 (R1)
    Given I open /room/12,
    When I choose "Other", type the note "Extra pillow please" and tap Send,
    Then the request is saved for room 12 with type "Other" and that note.
    """
    # Given: the guest page for room 12 opens.
    assert client.get("/room/12").status_code == 200

    # When: choose "Other", type the note, tap Send.
    response = client.post(
        "/room/12", data={"type": "Other", "note": "Extra pillow please"}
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
    Given I open /room/abc, /room/0, /room/-5 or /room/10000,
    When the page loads or a request is sent,
    Then I see a clear message such as "Invalid room number" and no request
    can be saved.
    """
    for room in ["abc", "0", "-5", "10000"]:
        # Given / When: the page loads.
        page = client.get(f"/room/{room}")
        assert page.status_code == 400, f"GET /room/{room}: got {page.status_code}"
        assert "Invalid room number" in page.get_data(as_text=True), (
            f"GET /room/{room} did not show 'Invalid room number'"
        )

        # Given / When: a request with a valid type is sent.
        sent = client.post(
            f"/room/{room}", data={"type": "Towels", "note": "Two extra towels please"}
        )
        assert sent.status_code == 400, f"POST /room/{room}: got {sent.status_code}"
        assert "Invalid room number" in sent.get_data(as_text=True), (
            f"POST /room/{room} did not show 'Invalid room number'"
        )

    # Then: no request was saved.
    assert _all_rows(app) == [], "No request may be saved for an invalid room"


def test_A1_towels_send_shows_request_sent_and_waiting(client):
    """
    A1 (R1)
    Given I open /room/12,
    When I tap "Towels" and Send,
    Then I see "Request sent" and its status "Waiting".
    """
    # Given: the guest page for room 12 opens, with no confirmation yet.
    page = client.get("/room/12")
    assert page.status_code == 200
    assert "Request sent" not in page.get_data(as_text=True), (
        "A plain /room/12 must not show 'Request sent'"
    )

    # When: tap "Towels" and Send, following the redirect back to the page.
    response = client.post(
        "/room/12", data={"type": "Towels"}, follow_redirects=True
    )

    # Then: the page confirms the request, its type and its status "Waiting".
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Request sent" in html, "Expected 'Request sent' after Send"
    assert "Towels" in html, "Expected the request type 'Towels' after Send"
    assert "Waiting" in html, "Expected the status 'Waiting' after Send"
