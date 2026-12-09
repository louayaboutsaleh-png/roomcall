"""Tests for the staff key gate on /reception (SPEC R3: A9, A10, A18)."""
import os
import re
import subprocess
from pathlib import Path

# Captured at import time, before any test's monkeypatch can change it.
REAL_STAFF_KEY = os.environ.get("STAFF_KEY", "")

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _assert_denied(resp):
    assert resp.status_code == 403
    body = resp.get_data(as_text=True)
    assert "Access denied" in body
    assert "Room 12" not in body
    assert "Towels" not in body


def test_A9_reception_denied_without_right_key(client, staff_key):
    """
    Given STAFF_KEY is set on the server,
    When someone opens /reception with no key or a wrong key,
    Then access is denied and no requests are shown.
    """
    # Given: STAFF_KEY is set (fixture) and there is a request for room 12.
    resp = client.post("/room/12", data={"type": "Towels"})
    assert resp.status_code == 302

    # When / Then: no key, wrong key, non-ASCII key are all denied.
    _assert_denied(client.get("/reception"))
    _assert_denied(client.get("/reception?key=wrong-key"))
    _assert_denied(client.get("/reception?key=%C3%A9"))

    # The right key is let in.
    assert client.get("/reception", query_string={"key": staff_key}).status_code == 200


def test_A18_reception_refused_when_staff_key_not_set(client, monkeypatch):
    """
    Given STAFF_KEY is not set on the server,
    When anyone opens /reception, with or without a key (e.g. /reception?key=anything),
    Then access is refused and no requests are shown.
    """
    # Given: a request exists for room 12.
    assert client.post("/room/12", data={"type": "Towels"}).status_code == 302

    # Case 1: STAFF_KEY unset.
    monkeypatch.delenv("STAFF_KEY", raising=False)
    _assert_denied(client.get("/reception"))
    _assert_denied(client.get("/reception?key=anything"))

    # Case 2: STAFF_KEY set but empty.
    monkeypatch.setenv("STAFF_KEY", "")
    _assert_denied(client.get("/reception"))
    _assert_denied(client.get("/reception?key=anything"))
    _assert_denied(client.get("/reception?key="))


def _source_files():
    """app.py plus every file under templates/ and static/ on disk."""
    files = [PROJECT_ROOT / "app.py"]
    for folder in ("templates", "static"):
        base = PROJECT_ROOT / folder
        if base.is_dir():
            files.extend(p for p in base.rglob("*") if p.is_file())
    return files


def test_A10_staff_key_not_in_source_only_from_env():
    """
    Given the source code of the project,
    When it is searched for the staff key value,
    Then the key is not found; it is only read from the STAFF_KEY environment variable.
    """
    # Given: the project source.
    app_src = (PROJECT_ROOT / "app.py").read_text(encoding="utf-8")

    # Then: app.py reads STAFF_KEY from the environment.
    assert re.search(r"""os\.environ(\.get\(|\[)\s*["']STAFF_KEY["']""", app_src)

    # When: source is searched for a hard-coded key assignment. Then: none found.
    hardcoded = re.compile(r"""STAFF_KEY\s*=\s*["']""")
    offenders = [
        str(p.relative_to(PROJECT_ROOT))
        for p in _source_files()
        if hardcoded.search(p.read_text(encoding="utf-8", errors="ignore"))
    ]
    assert offenders == [], f"Hard-coded STAFF_KEY assignment in: {offenders}"

    # When: tracked files are searched for the real key value (if one is set).
    if not REAL_STAFF_KEY:
        return  # No real key in this environment; nothing to search for.
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=PROJECT_ROOT, capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    leaks = []
    for name in tracked:
        path = PROJECT_ROOT / name
        if path.is_file():
            if REAL_STAFF_KEY in path.read_text(encoding="utf-8", errors="ignore"):
                leaks.append(name)
    assert leaks == [], f"Real STAFF_KEY value found in tracked files: {leaks}"
