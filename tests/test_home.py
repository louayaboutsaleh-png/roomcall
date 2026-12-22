"""Acceptance test for the home page (SPEC R7)."""
import re
from html.parser import HTMLParser


class _LinkCollector(HTMLParser):
    """Collects (href, text) for every <a> element on a page."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self._href = None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href = dict(attrs).get("href") or ""
            self.links.append([self._href, ""])

    def handle_endtag(self, tag):
        if tag == "a":
            self._href = None

    def handle_data(self, data):
        if self._href is not None:
            self.links[-1][1] += data


def test_A20_home_page_explains_and_points_to_qr_card(client, staff_key):
    """
    A20 (R7)
    Given I open /,
    When the page loads,
    Then I see the title "RoomCall", the three steps and the text "Scan the QR card
    in your room to start", and the page contains no link to /reception, no link to
    any /room/... page and no staff key.
    """
    # Given / When: open the home page (a staff key is set on the server).
    response = client.get("/")

    # Then: the page loads with the title and the three steps.
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    # The page heading itself (the shared header also says "RoomCall").
    assert re.search(r"<h1>\s*RoomCall\s*</h1>", html), "home <h1>RoomCall</h1> missing"
    for step in (
        "Scan the QR code in your room",
        "Choose what you need",
        "Reception brings it",
    ):
        assert step in html, f"step {step!r} missing"

    # Then: the text "Scan the QR card in your room to start".
    assert "Scan the QR card in your room to start" in html

    # Then: no link to any room page, so a visitor cannot send as a real room.
    parser = _LinkCollector()
    parser.feed(html)
    links = [(href, " ".join(text.split())) for href, text in parser.links]
    assert not any("/room/" in href for href, _ in links), f"links were {links}"
    assert "/room/" not in html
    assert "Try it" not in html

    # Then: no link to /reception and no staff key anywhere on the page.
    assert not any("/reception" in href for href, _ in links), f"links were {links}"
    assert "/reception" not in html
    assert "key=" not in html
    assert staff_key not in html
