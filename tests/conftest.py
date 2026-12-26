import os
import sys

import pytest

# Make app.py importable when running `python -m pytest` from the project root.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import glob  # noqa: E402
import hashlib  # noqa: E402

import app as app_module  # noqa: E402
from app import create_app, room_code  # noqa: E402

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _real_db_snapshot():
    """Name and SHA-256 of every roomcall.db* file in the project folder
    (ignoring SQLite's short-lived -journal/-wal/-shm files)."""
    snapshot = {}
    for path in sorted(glob.glob(os.path.join(PROJECT_ROOT, "roomcall.db*"))):
        if path.endswith(("-journal", "-wal", "-shm")):
            continue
        with open(path, "rb") as f:
            snapshot[os.path.basename(path)] = hashlib.sha256(f.read()).hexdigest()
    return snapshot


@pytest.fixture(autouse=True, scope="session")
def real_database_untouched(tmp_path_factory):
    """Keep every test away from the real roomcall.db.

    Prevention: during the run, the app's default database folder points to a
    temporary folder, so a create_app() call without DATABASE cannot open the
    real file. Detection: fail the run if a test still created the real app
    (app.app) or anything changed roomcall.db* in the project folder.
    """
    before = _real_db_snapshot()
    real_base_dir = app_module.BASE_DIR
    decoy = tmp_path_factory.mktemp("default_db_dir")
    app_module.BASE_DIR = str(decoy)
    try:
        yield
    finally:
        app_module.BASE_DIR = real_base_dir
    assert app_module._app is None, "a test created the real app (app.app), which opens roomcall.db"
    assert not (decoy / "roomcall.db").exists(), (
        "a test called create_app() without a DATABASE; pass a temporary one"
    )
    assert _real_db_snapshot() == before, (
        "roomcall.db* in the project folder changed during the tests"
        " (a test touched it, or a dev server was running at the same time)"
    )


@pytest.fixture
def app(tmp_path):
    """App that uses a fresh temporary database, never the real roomcall.db."""
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "test.db")})


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def staff_key(monkeypatch):
    """Set a fake STAFF_KEY for this test only and return it."""
    value = "test-only-not-a-real-key"
    monkeypatch.setenv("STAFF_KEY", value)
    return value


@pytest.fixture(autouse=True)
def room_secret(monkeypatch):
    """Set a fake ROOM_SECRET for every test and return it (R10).

    Tests that need it unset call monkeypatch.delenv("ROOM_SECRET").
    """
    value = "test-only-not-a-real-room-secret"
    monkeypatch.setenv("ROOM_SECRET", value)
    return value


@pytest.fixture
def room_url(room_secret):
    """Return a function that builds a room link with that room's right code.

    room_url(12) -> "/room/12?code=<code for 12>"
    room_url(12, sent=5) -> "/room/12?code=<code for 12>&sent=5"
    room_url(12, "/rating") -> "/room/12/rating?code=<code for 12>"
    """
    from urllib.parse import urlencode

    def build(room, suffix="", **params):
        code = room_code(room)
        if code is None:
            raise RuntimeError("room_url() needs ROOM_SECRET; with it unset, pass the URL by hand")
        query = {"code": code, **params}
        return f"/room/{room}{suffix}?{urlencode(query)}"

    return build
