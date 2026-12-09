import os
import sys

import pytest

# Make app.py importable when running `python -m pytest` from the project root.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app  # noqa: E402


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
