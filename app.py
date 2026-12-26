"""RoomCall: hotel guests send simple requests; reception sees and closes them."""
import hashlib
import hmac
import os
import re
import sqlite3
from datetime import datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import (
    Flask, current_app, g, make_response, redirect, render_template, request, url_for,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

REQUEST_TYPES = ["Towels", "Cleaning", "Maintenance", "Water", "Other"]
NOTE_MAX = 200
SQLITE_INT_MAX = 2**63 - 1  # largest ID SQLite can store; bigger values would crash the query
ROOM_PATTERN = re.compile(r"[0-9]{1,4}")
RATING_PATTERN = re.compile(r"[1-5]")  # whole stars only (R9)

# Privacy (SPEC R2): a request stores only these fields. No names, phones or emails.
# Schema version 2 (PRAGMA user_version = 2). Version 1 had no done_at/rating and
# only the statuses Waiting and Done; init_db migrates a version 1 database.
SCHEMA_VERSION = 2
V1_COLUMNS = ["id", "room", "type", "note", "status", "created_at"]
V2_COLUMNS = V1_COLUMNS + ["done_at", "rating"]
TABLE_DEFINITION = """
(
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    room       INTEGER NOT NULL CHECK (room BETWEEN 1 AND 9999),
    type       TEXT    NOT NULL CHECK (type IN ('Towels', 'Cleaning', 'Maintenance', 'Water', 'Other')),
    note       TEXT    NOT NULL DEFAULT '' CHECK (length(note) <= 200),
    status     TEXT    NOT NULL DEFAULT 'Waiting'
                       CHECK (status IN ('Waiting', 'In progress', 'Done')),
    created_at TEXT    NOT NULL,  -- time sent, UTC, ISO 8601
    done_at    TEXT    CHECK (done_at IS NULL OR status = 'Done'),  -- time done, UTC, ISO 8601
    rating     INTEGER CHECK (rating IS NULL OR
                   (typeof(rating) = 'integer' AND rating BETWEEN 1 AND 5 AND status = 'Done'))
)
"""


class MigrationError(RuntimeError):
    """The database could not be migrated safely; nothing was changed."""


def _user_version(conn):
    return conn.execute("PRAGMA user_version").fetchone()[0]


def _columns(conn, table):
    return [row[1] for row in conn.execute(f'PRAGMA table_info("{table}")')]


def _count(conn, table):
    return conn.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0]


def _verify_copy(conn, n_before):
    """Check that requests_v2 holds exactly the old rows, unchanged."""
    if _count(conn, "requests_v2") != n_before:
        raise MigrationError("row count changed while copying")
    same = conn.execute(
        "SELECT count(*) FROM requests o JOIN requests_v2 n USING (id)"
        " WHERE o.room IS n.room AND o.type IS n.type AND o.note IS n.note"
        " AND o.status IS n.status AND o.created_at IS n.created_at"
    ).fetchone()[0]
    if same != n_before:
        raise MigrationError("copied rows differ from the old rows")


def _has_requests_table(conn):
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'requests'"
    ).fetchone() is not None


V1_SELECT = "SELECT id, room, type, note, status, created_at FROM requests ORDER BY id"


def _backup_matches(conn, backup_path):
    """True if the backup holds exactly the rows the live v1 table holds now."""
    dst = sqlite3.connect(backup_path)
    try:
        return dst.execute(V1_SELECT).fetchall() == conn.execute(V1_SELECT).fetchall()
    finally:
        dst.close()


def _backup(conn, path):
    """Copy the whole database next to it before migrating; return the backup path."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup_path = f"{path}.v1-backup-{stamp}"  # covered by roomcall.db* in .gitignore
    dst = sqlite3.connect(backup_path)
    try:
        conn.backup(dst)
        ok = _count(dst, "requests") == _count(conn, "requests")
    except BaseException:
        dst.close()
        try:
            os.remove(backup_path)  # never leave a half-written backup that looks good
        except OSError:
            pass  # keep the original error visible
        raise
    dst.close()
    if not ok:
        os.remove(backup_path)
        raise MigrationError("backup is incomplete")
    return backup_path


def init_db(path):
    """Create the requests table, or migrate a version 1 table to version 2.

    Safe to run at every startup: it does nothing once the database is at
    version 2. A version 1 database is backed up just before the write lock
    (BEGIN IMMEDIATE); under the lock the backup is compared row by row with
    the live table, then the table is rebuilt in one transaction (SQLite cannot
    change a CHECK constraint in place). Every old row keeps its ID and values; done_at and
    rating start empty. If any check fails, the transaction is rolled back and
    the old table stays untouched.
    """
    conn = sqlite3.connect(path, isolation_level=None)  # we run BEGIN/COMMIT ourselves
    try:
        if _user_version(conn) >= SCHEMA_VERSION:
            return
        # The sqlite3 backup API cannot copy a database while this connection
        # holds the write lock, so the backup is taken just before; under the
        # lock it is compared row by row with the live table.
        backup_path = None
        if _has_requests_table(conn) and _columns(conn, "requests") == V1_COLUMNS:
            backup_path = _backup(conn, path)
        conn.execute("BEGIN IMMEDIATE")  # write lock: a second process waits here
        try:
            # Check everything again under the lock: another process may have
            # created or migrated the table meanwhile.
            if _user_version(conn) >= SCHEMA_VERSION:
                conn.execute("ROLLBACK")
                return
            if not _has_requests_table(conn):
                conn.execute("CREATE TABLE requests " + TABLE_DEFINITION)
            else:
                if _columns(conn, "requests") != V1_COLUMNS:
                    raise MigrationError("unexpected requests table; not migrating")
                if backup_path is None or not _backup_matches(conn, backup_path):
                    # The table appeared or changed after the backup: change
                    # nothing now; the next startup takes a fresh backup.
                    raise MigrationError("database changed during backup; not migrating")
                _migrate_v1_to_v2(conn)
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:  # SQLite may already have rolled back by itself
                conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()


def _migrate_v1_to_v2(conn):
    """Rebuild the version 1 table as version 2, inside the caller's transaction."""
    n_before = _count(conn, "requests")
    # 0 if there is no row for requests or its seq is NULL.
    old_seq = conn.execute(
        "SELECT coalesce(max(seq), 0) FROM sqlite_sequence WHERE name = 'requests'"
    ).fetchone()[0]

    conn.execute("CREATE TABLE requests_v2 " + TABLE_DEFINITION)
    # done_at and rating stay NULL: the real done time of old Done requests is unknown.
    conn.execute(
        "INSERT INTO requests_v2 (id, room, type, note, status, created_at)"
        " SELECT id, room, type, note, status, created_at FROM requests ORDER BY id"
    )
    _verify_copy(conn, n_before)

    conn.execute("DROP TABLE requests")
    conn.execute("ALTER TABLE requests_v2 RENAME TO requests")
    # Keep IDs growing from where they were, so an old ?sent=<id> link never
    # points at a new request.
    max_id = conn.execute("SELECT coalesce(max(id), 0) FROM requests").fetchone()[0]
    conn.execute("DELETE FROM sqlite_sequence WHERE name IN ('requests', 'requests_v2')")
    conn.execute(
        "INSERT INTO sqlite_sequence (name, seq) VALUES ('requests', ?)",
        (max(old_seq, max_id),),
    )

    if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise MigrationError("integrity check failed")
    if _count(conn, "requests") != n_before or _columns(conn, "requests") != V2_COLUMNS:
        raise MigrationError("migrated table is not as expected")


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
        "SELECT id, type, note, status, rating FROM requests WHERE id = ? AND room = ?",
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


ROOM_CODE_LENGTH = 16  # hex characters = 64 bits; not guessable


def room_code(room):
    """Return the secret code for this room's link, or None if ROOM_SECRET is not set.

    The code is derived from the room number and ROOM_SECRET (an environment
    variable, never hard-coded or stored), so it is never kept in the database
    or in Git. Changing ROOM_SECRET changes every room's code (R10).
    """
    secret = os.environ.get("ROOM_SECRET", "")
    if not secret:
        return None
    room = int(room)  # "12" and "012" are the same room, so they get the same code
    digest = hmac.new(secret.encode("utf-8"), f"room:{room}".encode("utf-8"), hashlib.sha256)
    return digest.hexdigest()[:ROOM_CODE_LENGTH]


def room_code_ok(room, provided):
    """True only if ROOM_SECRET is set and `provided` is this room's code.

    Compared as UTF-8 bytes in constant time, so a non-ASCII value cannot
    crash hmac.compare_digest.
    """
    expected = room_code(room)
    if expected is None or not provided:
        return False
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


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


# Reception actions (R8): Start moves Waiting to In progress; Done moves
# In progress to Done and records the time done (used by R11).
STATUS_UPDATES = {
    "start": "UPDATE requests SET status = 'In progress'"
             " WHERE id = :id AND status = 'Waiting'",
    "done": "UPDATE requests SET status = 'Done', done_at = :now"
            " WHERE id = :id AND status = 'In progress'",
}


# Manager dashboard (R11). "Today" is the current date in the hotel's
# timezone, from the non-secret environment variable HOTEL_TZ (default UTC).
DEFAULT_HOTEL_TZ = "UTC"
NO_VALUE = "—"  # shown when there is nothing to count or average


def hotel_timezone():
    """Return (name, ZoneInfo) for HOTEL_TZ; an unset, empty or unknown name means UTC.

    The dashboard shows the name, so a wrong HOTEL_TZ is visible as "UTC".
    """
    name = os.environ.get("HOTEL_TZ", "").strip() or DEFAULT_HOTEL_TZ
    try:
        return name, ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return DEFAULT_HOTEL_TZ, ZoneInfo(DEFAULT_HOTEL_TZ)


def today_bounds(now, tz):
    """Return today's start and the next day's start in `tz`, as UTC ISO 8601 strings.

    `now` is an aware datetime. The strings compare correctly with created_at,
    which is always written as datetime.now(timezone.utc).isoformat().
    """
    today = now.astimezone(tz).date()
    start = datetime.combine(today, time(0), tzinfo=tz)
    end = datetime.combine(today + timedelta(days=1), time(0), tzinfo=tz)
    return (start.astimezone(timezone.utc).isoformat(),
            end.astimezone(timezone.utc).isoformat())


def format_minutes(seconds):
    """Whole minutes, rounded down ("5 min"); under one minute is "<1 min"."""
    return "<1 min" if seconds < 60 else f"{int(seconds // 60)} min"


def format_rating(total, count):
    """Average of whole-star ratings with one decimal, halves rounded up (4.25 -> "4.3").

    Decimal keeps the average exact, so a half is never lost to float rounding
    (float formatting would give "4.2").
    """
    average = Decimal(total) / Decimal(count)
    return str(average.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def today_stats(db, now):
    """Numbers for the requests sent today in the hotel's timezone (R11).

    Returns a dict with: total, top (the most requested type, or all tied
    types in REQUEST_TYPES order, or "—"), counts (every type, zeros
    included, in REQUEST_TYPES order), avg_time (sent to Done, only over
    requests that have a time done), avg_rating (one decimal) and tz.
    """
    tz_name, tz = hotel_timezone()
    start, end = today_bounds(now, tz)
    rows = db.execute(
        "SELECT type, created_at, done_at, rating FROM requests"
        " WHERE created_at >= ? AND created_at < ?",
        (start, end),
    ).fetchall()

    counts = {t: 0 for t in REQUEST_TYPES}
    for r in rows:
        counts[r["type"]] += 1
    most = max(counts.values())
    top = ", ".join(t for t in REQUEST_TYPES if counts[t] == most) if most else NO_VALUE

    # Old Done rows from v1 have no done_at; they are left out of the average.
    durations = [
        (datetime.fromisoformat(r["done_at"]) - datetime.fromisoformat(r["created_at"])).total_seconds()
        for r in rows if r["done_at"] is not None
    ]
    avg_time = format_minutes(sum(durations) / len(durations)) if durations else NO_VALUE

    ratings = [r["rating"] for r in rows if r["rating"] is not None]
    avg_rating = format_rating(sum(ratings), len(ratings)) if ratings else NO_VALUE

    return {"total": len(rows), "top": top, "counts": counts,
            "avg_time": avg_time, "avg_rating": avg_rating, "tz": tz_name}


# Manager QR page (R10): without from/to it shows rooms 1 to 10, and at most
# 50 cards per page.
QR_DEFAULT_FROM, QR_DEFAULT_TO = 1, 10
QR_MAX_CARDS = 50
QR_CARDS_PER_SHEET = 6  # 2 columns x 3 rows on A4


def qr_range(first_text, last_text):
    """Return (first, last) room numbers for the QR page, or None if the range is invalid."""
    first = parse_room(first_text) if first_text is not None else QR_DEFAULT_FROM
    last = parse_room(last_text) if last_text is not None else QR_DEFAULT_TO
    if first is None or last is None or first > last or last - first + 1 > QR_MAX_CARDS:
        return None
    return first, last


def staff_only(response):
    """Keep reception pages (and the key in their URL) out of caches and Referer headers."""
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def guest_only(response):
    """Keep the room code in a guest page's URL out of Referer headers (R10)."""
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def scan_qr_card():
    """The page for a room link without the right code: no form, nothing saved (A31, A32)."""
    return guest_only(make_response(render_template("scan_qr.html"), 403))


def invalid_room():
    """The page for a room number that is not 1-9999 (A15)."""
    return guest_only(make_response(render_template("invalid_room.html"), 400))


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
        # Room number first (A15), then the room's secret code (R10).
        room = parse_room(number)
        if room is None:
            return invalid_room()
        code = request.args.get("code", "")
        if not room_code_ok(room, code):
            return scan_qr_card()
        # After Send we redirect here with ?sent=<id>; show that request's status.
        # A missing, non-numeric, out-of-range or unknown ID (or one from another
        # room) is ignored.
        sent_id = request.args.get("sent", type=int)
        sent = None
        if sent_id is not None and 1 <= sent_id <= SQLITE_INT_MAX:
            sent = get_request(room, sent_id)
        response = make_response(render_template(
            "room.html", room=room, code=code, types=REQUEST_TYPES, note_max=NOTE_MAX,
            sent=sent,
        ))
        if sent is not None:
            # room.js polls this page for the status (A12); never serve a stale copy.
            response.headers["Cache-Control"] = "no-store"
        return guest_only(response)

    @app.post("/room/<number>/rating")
    def rate_request(number):
        """Store a 1-5 star rating for a Done request of this room, once (R9)."""
        room = parse_room(number)
        if room is None:
            return invalid_room()
        # Without the right code, stop before any database read or write: no
        # rating is stored and no request's details are shown (A29, A31, A32).
        code = request.args.get("code", "")
        if not room_code_ok(room, code):
            return scan_qr_card()
        # Read only these two fields; a comment, name or anything else is ignored (A29).
        request_id = request.form.get("id", type=int)
        rating = request.form.get("rating", "")
        changed = 0
        if (request_id is not None and 1 <= request_id <= SQLITE_INT_MAX
                and RATING_PATTERN.fullmatch(rating)):
            db = get_db()
            # Only a Done request of this room that has no rating yet (A28, A29).
            changed = db.execute(
                "UPDATE requests SET rating = ?"
                " WHERE id = ? AND room = ? AND status = 'Done' AND rating IS NULL",
                (int(rating), request_id, room),
            ).rowcount
            db.commit()
        if changed != 1:
            sent = None
            if request_id is not None and 1 <= request_id <= SQLITE_INT_MAX:
                sent = get_request(room, request_id)
            return guest_only(make_response(render_template(
                "room.html", room=room, code=code, types=REQUEST_TYPES, note_max=NOTE_MAX,
                sent=sent, error="This request can't be rated.",
            ), 400))
        # Post/Redirect/Get: the page now shows the thank-you line (A27).
        return redirect(url_for("room_page", number=room, code=code, sent=request_id), code=303)

    @app.post("/room/<number>")
    def send_request(number):
        # Room number first (A15), then the code: without the right code
        # nothing is validated or saved (A31, A32).
        room = parse_room(number)
        if room is None:
            return invalid_room()
        code = request.args.get("code", "")
        if not room_code_ok(room, code):
            return scan_qr_card()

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
            return guest_only(make_response(render_template(
                "room.html", room=room, code=code, types=REQUEST_TYPES, note_max=NOTE_MAX,
                error=error,
            ), 400))

        db = get_db()
        cur = db.execute(
            "INSERT INTO requests (room, type, note, status, created_at)"
            " VALUES (?, ?, ?, 'Waiting', ?)",
            (room, req_type, note, datetime.now(timezone.utc).isoformat()),
        )
        db.commit()
        # Post/Redirect/Get: reloading the next page does not send the request again.
        return redirect(url_for("room_page", number=room, code=code, sent=cur.lastrowid))

    @app.get("/reception")
    def reception():
        # Refuse before touching the database: no key, a wrong key, or no
        # STAFF_KEY on the server all get the same "Access denied" page.
        if not staff_key_ok(request.args.get("key", "")):
            return staff_only(make_response(render_template("reception_denied.html"), 403))
        # Newest first: AUTOINCREMENT IDs follow insertion order.
        rows = get_db().execute(
            "SELECT id, room, type, note, status, created_at FROM requests"
            " WHERE status IN ('Waiting', 'In progress') ORDER BY id DESC"
        ).fetchall()
        now = datetime.now(timezone.utc)
        open_requests = [
            {"id": r["id"], "room": r["room"], "type": r["type"], "note": r["note"],
             "status": r["status"], "age": time_ago(r["created_at"], now)}
            for r in rows
        ]
        return staff_only(make_response(
            render_template("reception.html", open_requests=open_requests)
        ))

    @app.post("/reception")
    def change_status():
        # Same gate as the GET: check the key before touching the database.
        key = request.args.get("key", "")
        if not staff_key_ok(key):
            return staff_only(make_response(render_template("reception_denied.html"), 403))
        # Requests go Waiting -> In progress -> Done (R8). Each UPDATE only
        # matches a request in the right status, so a skipped or repeated step,
        # an unknown action, or a missing, non-numeric, out-of-range or unknown
        # ID changes nothing (A23).
        request_id = request.form.get("id", type=int)
        update = STATUS_UPDATES.get(request.form.get("action", ""))
        if update and request_id is not None and 1 <= request_id <= SQLITE_INT_MAX:
            db = get_db()
            # Keep the row: the guest's page still shows its status (A12).
            db.execute(update, {"id": request_id,
                                "now": datetime.now(timezone.utc).isoformat()})
            db.commit()
        # Post/Redirect/Get back to the list; reloading does not post again.
        return staff_only(redirect(url_for("reception", key=key), code=303))

    @app.get("/manager")
    def manager():
        # Same gate as /reception: check the key before touching the database (A36).
        if not staff_key_ok(request.args.get("key", "")):
            return staff_only(make_response(render_template("reception_denied.html"), 403))
        # Requests sent today in HOTEL_TZ (R11); no auto-refresh.
        stats = today_stats(get_db(), datetime.now(timezone.utc))
        return staff_only(make_response(render_template(
            "manager.html", types=REQUEST_TYPES, stats=stats,
        )))

    @app.get("/manager/qr")
    def manager_qr():
        # Staff key first: without it no code is computed or shown (A34).
        if not staff_key_ok(request.args.get("key", "")):
            return staff_only(make_response(render_template("reception_denied.html"), 403))
        rooms = qr_range(request.args.get("from"), request.args.get("to"))
        if rooms is None:
            return staff_only(make_response(render_template(
                "manager_qr.html", sheets=[],
                error=f"Please choose rooms from 1 to 9999, with 'from' not greater than"
                      f" 'to' and at most {QR_MAX_CARDS} rooms per page"
                      f" (for example &from=101&to=110).",
            ), 400))
        if room_code(rooms[0]) is None:
            return staff_only(make_response(render_template(
                "manager_qr.html", sheets=[],
                error="ROOM_SECRET is not set on the server, so no QR cards can be made.",
            ), 503))
        cards = [
            {"room": n,
             "url": url_for("room_page", number=n, code=room_code(n), _external=True)}
            for n in range(rooms[0], rooms[1] + 1)
        ]
        sheets = [cards[i:i + QR_CARDS_PER_SHEET]
                  for i in range(0, len(cards), QR_CARDS_PER_SHEET)]
        return staff_only(make_response(render_template(
            "manager_qr.html", sheets=sheets, first=rooms[0], last=rooms[1], error=None,
        )))

    return app


_app = None


def __getattr__(name):
    """Create the real app (and open roomcall.db) only when `app` is asked for.

    `flask --app app run` and the PythonAnywhere WSGI file
    (`from app import app as application`) both ask for `app`. Merely
    importing this module, as the tests do, never touches roomcall.db.
    """
    global _app
    if name == "app":
        if _app is None:
            try:
                _app = create_app()
            except AttributeError as exc:
                # `from app import app` would turn this into a bare ImportError
                # and hide the real traceback.
                raise RuntimeError("create_app() failed") from exc
        return _app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
