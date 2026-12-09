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
