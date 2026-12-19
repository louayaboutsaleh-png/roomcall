"""RoomCall: hotel guests send simple requests; reception sees and closes them."""
import hmac
import os
import re
import sqlite3
from datetime import datetime, timezone

from flask import (
    Flask, current_app, g, make_response, redirect, render_template, request, url_for,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

REQUEST_TYPES = ["Towels", "Cleaning", "Maintenance", "Water", "Other"]
NOTE_MAX = 200
SQLITE_INT_MAX = 2**63 - 1  # largest ID SQLite can store; bigger values would crash the query
ROOM_PATTERN = re.compile(r"[0-9]{1,4}")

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


def get_request(room, request_id):
    """Return the request with this ID for this room, or None."""
    return get_db().execute(
        "SELECT id, type, note, status FROM requests WHERE id = ? AND room = ?",
        (request_id, room),
    ).fetchone()


def parse_room(text):
    """Return the room number as an int from 1 to 9999, or None if it is invalid."""
    if not ROOM_PATTERN.fullmatch(text):
        return None
    room = int(text)
    return room if 1 <= room <= 9999 else None


def time_ago(created_at, now):
    """Return a short label like "5 min ago" for an ISO 8601 UTC time.

    `now` is passed in (an aware UTC datetime) so the result is deterministic.
    Always rounds down; anything under a minute (or in the future) is "just now".
    """
    seconds = int((now - datetime.fromisoformat(created_at)).total_seconds())
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{seconds // 60} min ago"
    if seconds < 86400:
        return f"{seconds // 3600} h ago"
    return f"{seconds // 86400} d ago"


def staff_key_ok(provided):
    """True only if STAFF_KEY is set and non-empty and `provided` matches it.

    The key is read from the environment on every call; it is never hard-coded.
    Both sides are compared as UTF-8 bytes so a non-ASCII key cannot crash
    hmac.compare_digest.
    """
    expected = os.environ.get("STAFF_KEY", "")
    if not expected or not provided:
        return False
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


def staff_only(response):
    """Keep reception pages (and the key in their URL) out of caches and Referer headers."""
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def create_app(test_config=None):
    """Create the Flask app. Tests pass test_config to use a temporary database."""
    app = Flask(__name__)
    app.config["DATABASE"] = os.path.join(BASE_DIR, "roomcall.db")
    if test_config is not None:
        app.config.update(test_config)

    init_db(app.config["DATABASE"])
    app.teardown_appcontext(close_db)

    @app.get("/")
    def home():
        # Public landing page (R7). No database access, no staff links.
        return render_template("home.html")

    @app.get("/room/<number>")
    def room_page(number):
        room = parse_room(number)
        if room is None:
            return render_template("invalid_room.html"), 400
        # After Send we redirect here with ?sent=<id>; show that request's status.
        # A missing, non-numeric, out-of-range or unknown ID (or one from another
        # room) is ignored.
        sent_id = request.args.get("sent", type=int)
        sent = None
        if sent_id is not None and 1 <= sent_id <= SQLITE_INT_MAX:
            sent = get_request(room, sent_id)
        response = make_response(render_template(
            "room.html", room=room, types=REQUEST_TYPES, note_max=NOTE_MAX,
            sent=sent,
        ))
        if sent is not None:
            # room.js polls this page for the status (A12); never serve a stale copy.
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/room/<number>")
    def send_request(number):
        room = parse_room(number)
        if room is None:
            return render_template("invalid_room.html"), 400

        # Read only these two fields; anything else in the form (e.g. a name) is ignored.
        req_type = request.form.get("type", "")
        # Browsers send line breaks as \r\n; count each as one character, like maxlength does.
        note = request.form.get("note", "").replace("\r\n", "\n").strip()

        error = None
        if req_type not in REQUEST_TYPES:
            error = "Please choose a valid request type."
        elif len(note) > NOTE_MAX:
            error = f"Note must be {NOTE_MAX} characters or fewer."
        if error:
            return render_template(
                "room.html", room=room, types=REQUEST_TYPES, note_max=NOTE_MAX,
                error=error,
            ), 400

        db = get_db()
        cur = db.execute(
            "INSERT INTO requests (room, type, note, status, created_at)"
            " VALUES (?, ?, ?, 'Waiting', ?)",
            (room, req_type, note, datetime.now(timezone.utc).isoformat()),
        )
        db.commit()
        # Post/Redirect/Get: reloading the next page does not send the request again.
        return redirect(url_for("room_page", number=room, sent=cur.lastrowid))

    @app.get("/reception")
    def reception():
        # Refuse before touching the database: no key, a wrong key, or no
        # STAFF_KEY on the server all get the same "Access denied" page.
        if not staff_key_ok(request.args.get("key", "")):
            return staff_only(make_response(render_template("reception_denied.html"), 403))
        # Newest first: AUTOINCREMENT IDs follow insertion order.
        rows = get_db().execute(
            "SELECT id, room, type, note, created_at FROM requests"
            " WHERE status = 'Waiting' ORDER BY id DESC"
        ).fetchall()
        now = datetime.now(timezone.utc)
        open_requests = [
            {"id": r["id"], "room": r["room"], "type": r["type"], "note": r["note"],
             "age": time_ago(r["created_at"], now)}
            for r in rows
        ]
        return staff_only(make_response(
            render_template("reception.html", open_requests=open_requests)
        ))

    @app.post("/reception")
    def mark_done():
        # Same gate as the GET: check the key before touching the database.
        key = request.args.get("key", "")
        if not staff_key_ok(key):
            return staff_only(make_response(render_template("reception_denied.html"), 403))
        # A missing, non-numeric, out-of-range, unknown or already-done ID changes nothing.
        request_id = request.form.get("id", type=int)
        if request_id is not None and 1 <= request_id <= SQLITE_INT_MAX:
            db = get_db()
            # Keep the row: the guest's page still shows its status (A12).
            db.execute(
                "UPDATE requests SET status = 'Done' WHERE id = ? AND status = 'Waiting'",
                (request_id,),
            )
            db.commit()
        # Post/Redirect/Get back to the list; reloading does not post again.
        return staff_only(redirect(url_for("reception", key=key), code=303))

    return app


# Used by `flask --app app run` and by the PythonAnywhere WSGI file.
app = create_app()
