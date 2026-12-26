"""Acceptance test for SPEC R11 (manager dashboard): A36."""
import os
import re

import pytest

import app as app_module

DENIED = "Access denied"
HEADING = "Today at a glance"
STAT_IDS = ("stat-total", "stat-top", "stat-avg-time", "stat-avg-rating")
TYPES = ("Towels", "Cleaning", "Maintenance", "Water", "Other")


def _assert_staff_headers(resp):
    assert resp.headers.get("Cache-Control") == "no-store"
    assert resp.headers.get("Referrer-Policy") == "no-referrer"


def _assert_denied(resp, label):
    body = resp.get_data(as_text=True)
    assert resp.status_code == 403, f"{label}: expected 403, got {resp.status_code}"
    assert DENIED in body, f"{label}: no 'Access denied' text"
    assert HEADING not in body, f"{label}: dashboard heading shown"
    for slot in STAT_IDS:
        assert f'id="{slot}"' not in body, f"{label}: stat slot {slot} shown"
    assert "type-counts" not in body, f"{label}: per-type list shown"
    assert "type-count" not in body, f"{label}: per-type count shown"
    _assert_staff_headers(resp)


def test_A36_manager_denied_without_right_key(app, client, staff_key, room_url, monkeypatch, tmp_path):
    """
    A36 (R11)
    Given STAFF_KEY is set,
    When someone opens /manager with no key or a wrong key, or STAFF_KEY is not set,
    Then access is denied and no numbers are shown.
    """
    # Given: STAFF_KEY is set and there are requests today that could leak.
    for room, req_type, note in (
        (101, "Towels", "Two extra towels please"),
        (101, "Water", ""),
        (102, "Cleaning", ""),
    ):
        sent = client.post(room_url(room), data={"type": req_type, "note": note})
        assert sent.status_code in (302, 303), f"setup send failed: {sent.status_code}"

    # The database must not be touched when access is denied: any use fails loudly.
    def _db_forbidden():
        raise AssertionError("/manager touched the database before checking the key")

    denied_cases = [
        ("no key", "/manager"),
        ("empty key", "/manager?key="),
        ("wrong key", "/manager?key=wrong-test-key"),
        ("other-case key", f"/manager?key={staff_key.upper()}"),
    ]

    real_db = app.config["DATABASE"]
    with monkeypatch.context() as m:
        m.setattr(app_module, "get_db", _db_forbidden)
        app.config["DATABASE"] = str(tmp_path / "missing-dir" / "nope.db")
        try:
            # When: no key / empty key / wrong key, with STAFF_KEY set.
            for label, url in denied_cases:
                _assert_denied(client.get(url), label)

            # When: STAFF_KEY is not set (unset, then empty), even with the old key.
            m.delenv("STAFF_KEY")
            _assert_denied(client.get(f"/manager?key={staff_key}"), "STAFF_KEY unset")
            _assert_denied(client.get("/manager"), "STAFF_KEY unset, no key")
            _assert_denied(client.get("/manager?key="), "STAFF_KEY unset, empty key")
            m.setenv("STAFF_KEY", "")
            _assert_denied(client.get(f"/manager?key={staff_key}"), "STAFF_KEY empty")
            _assert_denied(client.get("/manager?key="), "STAFF_KEY empty, empty key")
        finally:
            app.config["DATABASE"] = real_db
    assert not os.path.exists(tmp_path / "missing-dir"), "a denied request created a database"

    # Contrast: with STAFF_KEY set and the right key, the dashboard skeleton is shown.
    assert os.environ.get("STAFF_KEY") == staff_key
    resp = client.get(f"/manager?key={staff_key}")
    body = resp.get_data(as_text=True)
    assert resp.status_code == 200, f"right key: expected 200, got {resp.status_code}"
    assert DENIED not in body
    assert HEADING in body
    for slot in STAT_IDS:
        assert f'id="{slot}"' in body, f"right key: stat slot {slot} missing"
    type_list = re.search(r'<ul class="type-counts">(.*?)</ul>', body, re.S)
    assert type_list, "right key: per-type list missing"
    items = re.findall(r"<li>\s*<span>([^<]*)</span>", type_list.group(1))
    assert tuple(i.strip() for i in items) == TYPES
    _assert_staff_headers(resp)
    assert staff_key not in body, "the staff key appears in the dashboard HTML"
