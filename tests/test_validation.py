"""Acceptance tests for SPEC R5: rejecting invalid requests."""
import sqlite3
from html.parser import HTMLParser


class _ErrorParser(HTMLParser):
    """Extracts the text of every element with class "error" on a page."""

    def __init__(self):
        super().__init__()
        self.errors = []   # text of each .error element found
        self._stack = []   # tags opened inside the current .error element

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if self._stack:
            self._stack.append(tag)
        elif "error" in (attrs.get("class") or "").split():
            self._stack.append(tag)
            self.errors.append("")

    def handle_endtag(self, tag):
        if self._stack and self._stack[-1] == tag:
            self._stack.pop()

    def handle_data(self, data):
        if self._stack:
            self.errors[-1] += data


def _error_texts(html):
    parser = _ErrorParser()
    parser.feed(html)
    return [e.strip() for e in parser.errors]


def _all_rows(app):
    """Return every row in the requests table of the app's temporary database."""
    conn = sqlite3.connect(app.config["DATABASE"])
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM requests")]
    finally:
        conn.close()


def test_A13_invalid_or_missing_type_is_rejected_and_nothing_saved(app, client, room_url):
    """
    A13 (R5)
    Given I submit a request for room 12 with the right code (see R10)
    with type "Pizza" or with no type,
    When it is sent,
    Then it is rejected with a clear message (e.g. "Please choose a valid
    request type") and nothing is saved.
    """
    # Given: three bad submissions -- an unknown type, an empty type, no type field.
    cases = {
        'type "Pizza"': {"type": "Pizza", "note": "Hello"},
        "empty type": {"type": "", "note": "Hello"},
        "no type field": {"note": "Hello"},
    }

    for label, data in cases.items():
        # When: it is sent.
        response = client.post(room_url(12), data=data)

        # Then: rejected with a clear message inside the error element.
        assert response.status_code == 400, (
            f"{label}: expected 400, got {response.status_code}"
        )
        errors = _error_texts(response.get_data(as_text=True))
        assert len(errors) == 1, f"{label}: expected one .error element, got {errors!r}"
        assert "Please choose a valid request type" in errors[0], (
            f"{label}: error element says {errors[0]!r}"
        )

    # Then: nothing is saved.
    assert _all_rows(app) == [], "No request may be saved for an invalid type"


def test_A14_note_of_201_characters_is_rejected_and_nothing_saved(app, client, room_url):
    """
    A14 (R5)
    Given I am on /room/12 with the right code (see R10),
    When I submit a note of 201 characters,
    Then it is rejected with the message "Note must be 200 characters or
    fewer" and nothing is saved.
    """
    # Given: the guest page for room 12 opens.
    assert client.get(room_url(12)).status_code == 200

    # When: submit a valid type with a 201-character note.
    response = client.post(room_url(12), data={"type": "Towels", "note": "a" * 201})

    # Then: rejected with exactly that message in the error element.
    assert response.status_code == 400, f"Expected 400, got {response.status_code}"
    errors = _error_texts(response.get_data(as_text=True))
    assert len(errors) == 1, f"Expected one .error element, got {errors!r}"
    assert "Note must be 200 characters or fewer" in errors[0], (
        f"Error element says {errors[0]!r}"
    )

    # Then: nothing is saved.
    assert _all_rows(app) == [], "No request may be saved for a 201-character note"

    # Boundary: a 200-character note is accepted, so the limit is exactly 200.
    ok = client.post(room_url(12), data={"type": "Towels", "note": "a" * 200})
    assert ok.status_code in (302, 303), (
        f"200-character note: expected a redirect, got {ok.status_code}"
    )
    rows = _all_rows(app)
    assert len(rows) == 1, f"Expected exactly one saved request, got {len(rows)}"
    assert rows[0]["note"] == "a" * 200
