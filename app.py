"""RoomCall: hotel guests send simple requests; reception sees and closes them."""
import os
import sqlite3

from flask import Flask, current_app, g

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Privacy (SPEC R2): a request stores only these fields. No names, phones or emails.
SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    room       INTEGER NOT NULL CHECK (room BETWEEN 1 AND 9999),
    type       TEXT    NOT NULL CHECK (type IN ('Towels', 'Cleaning', 'Maintenance', 'Water', 'Other')),
    note       TEXT    NOT NULL DEFAULT '' CHECK (length(note) <= 200),
    status     TEXT    NOT NULL DEFAULT 'Waiting' CHECK (status IN ('Waiting', 'Done')),
    created_at TEXT    NOT NULL  -- UTC, ISO 8601
)
"""


def init_db(path):
    """Create the requests table if it does not exist yet."""
    conn = sqlite3.connect(path)
    try:
        conn.execute(SCHEMA)
        conn.commit()
    finally:
        conn.close()


def get_db():
    """Return this request's database connection, opening it on first use."""
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
    return g.db


def close_db(exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def create_app(test_config=None):
    """Create the Flask app. Tests pass test_config to use a temporary database."""
    app = Flask(__name__)
    app.config["DATABASE"] = os.path.join(BASE_DIR, "roomcall.db")
    if test_config is not None:
        app.config.update(test_config)

    init_db(app.config["DATABASE"])
    app.teardown_appcontext(close_db)
    return app


# Used by `flask --app app run` and by the PythonAnywhere WSGI file.
app = create_app()
