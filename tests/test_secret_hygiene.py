"""Acceptance tests for SPEC R10 secret hygiene: A33 and A35.

The real ROOM_SECRET (if any) lives only in the developer's shell. It is
captured here at import time, before the autouse `room_secret` fixture in
conftest.py replaces it with a fake value for each test. It is never printed.
"""
import ast
import hashlib
import hmac
import os
import re
import shutil
import sqlite3
import subprocess
import warnings
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from app import room_code

# Captured before any fixture runs (module import happens at collection time).
_REAL_ROOM_SECRET = os.environ.get("ROOM_SECRET", "")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
EXPECTED_COLUMNS = ["id", "room", "type", "note", "status", "created_at", "done_at", "rating"]
TOKEN_RE = re.compile(rb"(?<![0-9A-Za-z_])[0-9a-fA-F]{16}(?![0-9A-Za-z_])")
BATCH = 200


def _git(*args, check=True):
    if shutil.which("git") is None:
        pytest.skip("git is not available, so the repository cannot be searched")
    result = subprocess.run(
        ["git", *args], cwd=str(PROJECT_ROOT), capture_output=True,
    )
    if check and result.returncode not in (0, 1):
        # Do not include output: it could contain the secret.
        raise AssertionError("git %s failed with exit code %d" % (args[0], result.returncode))
    return result


def _require_repo():
    res = _git("rev-parse", "--is-inside-work-tree", check=False)
    if res.returncode != 0:
        pytest.skip("project folder is not a Git repository")


def _codes_for(secret):
    key = secret.encode("utf-8")
    return {
        hmac.new(key, f"room:{n}".encode("utf-8"), hashlib.sha256).hexdigest()[:16]
        for n in range(1, 10000)
    }


def _secret_found_in_git(value):
    """Return a list of places (no values) where `value` was found."""
    places = []
    # Tracked files in the working tree.
    if _git("grep", "-a", "-F", "-l", "-e", value).returncode == 0:
        places.append("tracked files in the working tree")
    # Staged index.
    if _git("grep", "--cached", "-a", "-F", "-l", "-e", value).returncode == 0:
        places.append("the staged index")
    # Every commit in history.
    revs = _git("rev-list", "--all").stdout.decode().split()
    for i in range(0, len(revs), BATCH):
        if _git("grep", "-a", "-F", "-l", "-e", value, *revs[i:i + BATCH]).returncode == 0:
            places.append("Git history (commit contents)")
            break
    # Commit messages.
    log = _git("log", "--all", "--format=%B").stdout
    if value.encode("utf-8") in log:
        places.append("Git history (commit messages)")
    return places


def _env_lookup(node, parents):
    """True if the Constant "ROOM_SECRET" is used as an os.environ / os.getenv lookup."""
    parent = parents.get(node)
    if isinstance(parent, ast.Call):
        f = parent.func
        name = ast.unparse(f)
        return name in ("os.environ.get", "os.getenv", "environ.get", "getenv") and parent.args[:1] == [node]
    if isinstance(parent, ast.Subscript):
        return ast.unparse(parent.value) in ("os.environ", "environ") and isinstance(parent.ctx, ast.Load)
    return False


def test_A33_room_secret_only_from_env_not_in_git_or_db(app, client, staff_key, room_url, room_secret):
    """
    Given the source code and Git history of the project,
    When they are searched for the ROOM_SECRET value,
    Then it is not found; it is only read from the environment variable,
    and no room code is stored in the database.
    """
    _require_repo()

    # --- It is only read from the environment variable (app.py). ---
    source = (PROJECT_ROOT / "app.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    parents = {}
    for p in ast.walk(tree):
        for c in ast.iter_child_nodes(p):
            parents[c] = p
    lookups = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and node.value == "ROOM_SECRET":
            assert _env_lookup(node, parents), (
                "app.py line %d uses the string 'ROOM_SECRET' other than as an "
                "os.environ lookup" % node.lineno
            )
            lookups += 1
        if isinstance(node, ast.Name) and node.id == "ROOM_SECRET":
            pytest.fail("app.py line %d defines or uses a ROOM_SECRET variable" % node.lineno)
        if isinstance(node, ast.keyword) and node.arg == "ROOM_SECRET":
            pytest.fail("app.py line %d passes ROOM_SECRET as a keyword" % node.value.lineno)
    assert lookups >= 1, "app.py never reads ROOM_SECRET from the environment"

    # --- The real secret value is in no tracked file and nowhere in Git history. ---
    if _REAL_ROOM_SECRET:
        places = _secret_found_in_git(_REAL_ROOM_SECRET)
        assert not places, "the ROOM_SECRET value was found in: " + ", ".join(places)
    else:
        warnings.warn(
            "ROOM_SECRET is not set in the shell running pytest, so the Git search "
            "for its real value (A33) could not be done"
        )

    # --- No room code is stored in the database. ---
    room = 101
    resp = client.post(room_url(room), data={"type": "Towels", "note": "Two extra towels please"})
    assert resp.status_code == 302
    request_id = int(parse_qs(urlparse(resp.headers["Location"]).query)["sent"][0])
    for action in ("start", "done"):
        r = client.post("/reception", query_string={"key": staff_key},
                        data={"id": str(request_id), "action": action})
        assert r.status_code == 303
    r = client.post(room_url(room, "/rating"), data={"id": str(request_id), "rating": "5"})
    assert r.status_code == 303

    db_path = app.config["DATABASE"]
    conn = sqlite3.connect(db_path)
    try:
        columns = [row[1] for row in conn.execute("PRAGMA table_info(requests)")]
        rating = conn.execute("SELECT rating FROM requests WHERE id = ?", (request_id,)).fetchone()
    finally:
        conn.close()
    assert columns == EXPECTED_COLUMNS
    assert rating == (5,), "setup failed: the request was not rated"

    code = room_code(room)
    assert code
    blobs = []
    for suffix in ("", "-wal", "-journal"):
        p = Path(db_path + suffix)
        if p.exists():
            blobs.append(p.read_bytes())
    data = b"".join(blobs)
    assert code.encode().lower() not in data.lower(), "the room code for room 101 is in the database file"
    assert room_secret.encode() not in data, "the ROOM_SECRET value is in the database file"
    if _REAL_ROOM_SECRET:
        assert _REAL_ROOM_SECRET.encode("utf-8") not in data, "the real ROOM_SECRET value is in the database file"


def test_A35_no_qr_cards_file_and_no_room_code_in_git(room_secret):
    """
    Given the project repository,
    When it is searched,
    Then docs/qr_cards.html no longer exists and no file in Git contains a valid room code.
    """
    _require_repo()

    # docs/qr_cards.html is gone from disk and from the index.
    assert not (PROJECT_ROOT / "docs" / "qr_cards.html").exists(), "docs/qr_cards.html still exists on disk"
    tracked = _git("ls-files", "-z").stdout.decode("utf-8").split("\0")
    tracked = [t for t in tracked if t]
    assert "docs/qr_cards.html" not in tracked, "docs/qr_cards.html is still in the Git index"

    # Every 16-hex-char token in tracked files (working tree and staged index).
    tokens = set()
    for rel in tracked:
        path = PROJECT_ROOT / rel
        if path.is_file():
            tokens.update(t.lower() for t in TOKEN_RE.findall(path.read_bytes()))
    staged = _git("grep", "--cached", "-a", "-h", "-o", "-i", "-w", "-E", "-e", "[0-9a-f]{16}").stdout
    tokens.update(t.lower() for t in TOKEN_RE.findall(staged))
    tokens = {t.decode("ascii") for t in tokens}

    secrets = [("the test ROOM_SECRET", room_secret)]
    if _REAL_ROOM_SECRET:
        secrets.append(("the real ROOM_SECRET", _REAL_ROOM_SECRET))
    else:
        warnings.warn(
            "ROOM_SECRET is not set in the shell running pytest, so tracked files "
            "were checked only against codes for the test secret (A35)"
        )
    for label, secret in secrets:
        hits = tokens & _codes_for(secret)
        assert not hits, "%d valid room code(s) for %s found in tracked files" % (len(hits), label)
