"""Unit tests for the R10 room-code helpers (room_code, room_code_ok) and the
room_url test fixture. These are helper checks, not tied to one criterion."""
import re

import pytest

from app import room_code, room_code_ok

OTHER_SECRET = "test-only-a-different-room-secret"


def test_room_code_is_stable_for_same_room_and_secret():
    assert room_code(12) == room_code(12)
    assert room_code(12) is not None


def test_room_code_is_16_lowercase_hex_characters():
    code = room_code(12)
    assert re.fullmatch(r"[0-9a-f]{16}", code), code


def test_room_code_differs_between_rooms():
    assert room_code(12) != room_code(13)


def test_room_code_changes_with_a_different_secret(monkeypatch):
    first = room_code(12)
    monkeypatch.setenv("ROOM_SECRET", OTHER_SECRET)
    second = room_code(12)
    assert second is not None
    assert first != second


def test_room_code_is_none_when_secret_unset(monkeypatch):
    monkeypatch.delenv("ROOM_SECRET", raising=False)
    assert room_code(12) is None


def test_room_code_is_none_when_secret_empty(monkeypatch):
    monkeypatch.setenv("ROOM_SECRET", "")
    assert room_code(12) is None


def test_room_code_ok_accepts_the_right_code():
    assert room_code_ok(12, room_code(12)) is True


def test_room_code_ok_rejects_another_rooms_code():
    assert room_code_ok(12, room_code(13)) is False


def test_room_code_ok_rejects_a_wrong_code():
    right = room_code(12)
    wrong = ("0" if right[0] != "0" else "1") + right[1:]
    assert room_code_ok(12, wrong) is False
    assert room_code_ok(12, "f" * 16) is (right == "f" * 16)


@pytest.mark.parametrize("change", ["shorter", "longer"])
def test_room_code_ok_rejects_wrong_length(change):
    right = room_code(12)
    provided = right[:-1] if change == "shorter" else right + "0"
    assert room_code_ok(12, provided) is False


@pytest.mark.parametrize("provided", ["", None])
def test_room_code_ok_rejects_empty_or_none(provided):
    assert room_code_ok(12, provided) is False


def test_room_code_ok_rejects_non_ascii_without_raising():
    assert room_code_ok(12, "ü" * 16) is False
    assert room_code_ok(12, "房间码") is False


@pytest.mark.parametrize("secret_value", [None, ""])
def test_room_code_ok_rejects_any_code_when_secret_unset(monkeypatch, secret_value):
    right_with_secret = room_code(12)
    if secret_value is None:
        monkeypatch.delenv("ROOM_SECRET", raising=False)
    else:
        monkeypatch.setenv("ROOM_SECRET", secret_value)
    assert room_code_ok(12, right_with_secret) is False
    assert room_code_ok(12, "0" * 16) is False
    assert room_code_ok(12, "") is False
    assert room_code_ok(12, None) is False


def test_room_code_room_url_fixture_builds_expected_urls(room_url):
    code = room_code(12)
    assert room_url(12) == f"/room/12?code={code}"
    assert room_url(12, sent=5) == f"/room/12?code={code}&sent=5"
    assert room_url(12, "/rating") == f"/room/12/rating?code={code}"
    assert room_url(13) == f"/room/13?code={room_code(13)}"
