"""Robustness tests for the v1 -> v2 database migration in init_db (step R8.2).

Not an acceptance criterion of its own: these tests protect the existing pilot
data (17 requests) when R8-R11 change the requests table.
"""
import glob
import sqlite3

import pytest

import app as roomcall
from app import MigrationError, create_app, init_db

# The exact v1 table from before RoomCall v2 (commit 3ae07f4).
V1_SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    room       INTEGER NOT NULL CHECK (room BETWEEN 1 AND 9999),
    type       TEXT    NOT NULL CHECK (type IN ('Towels', 'Cleaning', 'Maintenance', 'Water', 'Other')),
    note       TEXT    NOT NULL DEFAULT '' CHECK (length(note) <= 200),
    status     TEXT    NOT NULL DEFAULT 'Waiting' CHECK (status IN ('Waiting', 'Done')),
    created_at TEXT    NOT NULL  -- UTC, ISO 8601
)
"""
V1_SELECT = "SELECT id, room, type, note, status, created_at FROM requests ORDER BY id"
TYPES = ["Towels", "Cleaning", "Maintenance", "Water", "Other"]


def make_v1_db(path, rows=17, seq=None):
    """Build a v1 database with `rows` requests; optionally force sqlite_sequence.seq."""
    conn = sqlite3.connect(path)
    conn.execute(V1_SCHEMA)
    for i in range(rows):
        note = ""
        if i == 0:
            note = "Écharpe & <b>towels</b> 'please' 🙂"  # Unicode and HTML-like text
        elif i == 1:
            note = "x" * 200  # longest allowed note
        conn.execute(
            "INSERT INTO requests (room, type, note, status, created_at) VALUES (?, ?, ?, ?, ?)",
            (101 + i % 10, TYPES[i % 5], note, "Done" if i % 3 == 0 else "Waiting",
             f"2026-12-19T10:{i:02d}:00+00:00"),
        )
    if seq is not None:
        conn.execute("UPDATE sqlite_sequence SET seq = ? WHERE name = 'requests'", (seq,))
    conn.commit()
    before = conn.execute(V1_SELECT).fetchall()
    conn.close()
    return before


def connect(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def user_version(path):
    conn = sqlite3.connect(path)
    try:
        return conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        conn.close()


def columns(path):
    conn = sqlite3.connect(path)
    try:
        return [r[1] for r in conn.execute("PRAGMA table_info(requests)")]
    finally:
        conn.close()


def backups(path):
    return sorted(glob.glob(str(path) + ".v1-backup-*"))


def test_migration_keeps_all_17_pilot_rows(tmp_path):
    db = tmp_path / "roomcall.db"
    before = make_v1_db(db)

    # The app migrates at startup, as on PythonAnywhere.
    create_app({"TESTING": True, "DATABASE": str(db)})

    assert user_version(db) == 2
    assert columns(db) == roomcall.V2_COLUMNS
    conn = connect(db)
    try:
        assert [tuple(r) for r in conn.execute(V1_SELECT)] == before  # same IDs and values
        assert len(before) == 17
        assert conn.execute(
            "SELECT count(*) FROM requests WHERE done_at IS NOT NULL OR rating IS NOT NULL"
        ).fetchone()[0] == 0
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute(
            "SELECT count(*) FROM sqlite_master WHERE name = 'requests_v2'"
        ).fetchone()[0] == 0
    finally:
        conn.close()

    # A backup exists, still in the v1 layout, with all 17 rows.
    [backup] = backups(db)
    bconn = sqlite3.connect(backup)
    try:
        assert [r[1] for r in bconn.execute("PRAGMA table_info(requests)")] == roomcall.V1_COLUMNS
        assert bconn.execute("PRAGMA user_version").fetchone()[0] == 0
        assert bconn.execute(V1_SELECT).fetchall() == before
    finally:
        bconn.close()


def test_migration_runs_only_once(tmp_path):
    db = tmp_path / "roomcall.db"
    before = make_v1_db(db)
    init_db(str(db))
    first_backups = backups(db)
    # The first run really migrated and took exactly one backup.
    assert user_version(db) == 2
    assert len(first_backups) == 1

    init_db(str(db))
    create_app({"TESTING": True, "DATABASE": str(db)})

    assert backups(db) == first_backups  # no new backup
    conn = sqlite3.connect(db)
    try:
        assert conn.execute(V1_SELECT).fetchall() == before
    finally:
        conn.close()


def test_migration_never_reuses_ids(tmp_path):
    # seq above max(id), as if the newest requests had been deleted.
    db = tmp_path / "roomcall.db"
    make_v1_db(db, seq=40)
    init_db(str(db))
    assert user_version(db) == 2  # the migration really ran
    assert columns(db) == roomcall.V2_COLUMNS

    conn = sqlite3.connect(db)
    try:
        cur = conn.execute(
            "INSERT INTO requests (room, type, note, status, created_at)"
            " VALUES (12, 'Water', '', 'Waiting', '2026-12-26T10:00:00+00:00')"
        )
        assert cur.lastrowid == 41
        assert conn.execute(
            "SELECT name FROM sqlite_sequence ORDER BY name"
        ).fetchall() == [("requests",)]
    finally:
        conn.close()


def test_migration_handles_null_sequence(tmp_path):
    db = tmp_path / "roomcall.db"
    before = make_v1_db(db)
    conn = sqlite3.connect(db)
    conn.execute("UPDATE sqlite_sequence SET seq = NULL")
    conn.commit()
    conn.close()

    init_db(str(db))

    conn = sqlite3.connect(db)
    try:
        assert conn.execute(V1_SELECT).fetchall() == before
        assert conn.execute(
            "SELECT seq FROM sqlite_sequence WHERE name = 'requests'"
        ).fetchone()[0] == 17
    finally:
        conn.close()


def test_migration_of_empty_v1_table(tmp_path):
    db = tmp_path / "roomcall.db"
    make_v1_db(db, rows=0)
    init_db(str(db))
    assert user_version(db) == 2
    assert columns(db) == roomcall.V2_COLUMNS


def test_fresh_database_is_created_at_v2(tmp_path):
    db = tmp_path / "new.db"
    init_db(str(db))
    assert user_version(db) == 2
    assert columns(db) == roomcall.V2_COLUMNS
    assert backups(db) == []  # nothing to back up


def test_v2_constraints_after_migration(tmp_path):
    db = tmp_path / "roomcall.db"
    make_v1_db(db)
    init_db(str(db))
    conn = sqlite3.connect(db)
    try:
        # The new status is allowed.
        conn.execute("UPDATE requests SET status = 'In progress' WHERE id = 2")
        # A rating on a Done request is allowed, with its done time.
        conn.execute(
            "UPDATE requests SET done_at = '2026-12-19T10:05:00+00:00', rating = 5 WHERE id = 1"
        )
        conn.commit()
        bad_updates = [
            "UPDATE requests SET rating = 6 WHERE id = 1",
            "UPDATE requests SET rating = 0 WHERE id = 1",
            "UPDATE requests SET rating = 4.5 WHERE id = 1",
            "UPDATE requests SET rating = '4' || 'x' WHERE id = 1",
            "UPDATE requests SET rating = 3 WHERE id = 2",  # In progress, not Done
            "UPDATE requests SET done_at = '2026-12-19T11:00:00+00:00' WHERE id = 2",
            "UPDATE requests SET status = 'Started' WHERE id = 2",
        ]
        for sql in bad_updates:
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(sql)
            conn.rollback()
    finally:
        conn.close()


def test_failed_migration_leaves_v1_untouched(tmp_path, monkeypatch):
    db = tmp_path / "roomcall.db"
    before = make_v1_db(db)

    def broken_verify(conn, n_before):
        raise MigrationError("forced failure")

    monkeypatch.setattr(roomcall, "_verify_copy", broken_verify)
    with pytest.raises(MigrationError):
        create_app({"TESTING": True, "DATABASE": str(db)})

    assert user_version(db) == 0
    assert columns(db) == roomcall.V1_COLUMNS
    conn = sqlite3.connect(db)
    try:
        assert conn.execute(V1_SELECT).fetchall() == before
        assert conn.execute(
            "SELECT count(*) FROM sqlite_master WHERE name = 'requests_v2'"
        ).fetchone()[0] == 0
    finally:
        conn.close()

    # Once the problem is gone, the next startup migrates normally.
    monkeypatch.undo()
    init_db(str(db))
    assert user_version(db) == 2
    conn = sqlite3.connect(db)
    try:
        assert conn.execute(V1_SELECT).fetchall() == before
    finally:
        conn.close()


def test_change_after_backup_stops_migration(tmp_path, monkeypatch):
    # A real row is written by another connection between the backup and the
    # write lock; the real _backup_matches must notice it.
    db = tmp_path / "roomcall.db"
    before = make_v1_db(db)
    real_backup = roomcall._backup
    new_row = (18, 12, "Water", "", "Waiting", "2026-12-19T11:00:00+00:00")

    def backup_then_write(conn, path):
        backup_path = real_backup(conn, path)
        other = sqlite3.connect(path)
        try:
            other.execute(
                "INSERT INTO requests (id, room, type, note, status, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)", new_row,
            )
            other.commit()
        finally:
            other.close()
        return backup_path

    monkeypatch.setattr(roomcall, "_backup", backup_then_write)

    with pytest.raises(MigrationError):
        init_db(str(db))

    assert user_version(db) == 0
    assert columns(db) == roomcall.V1_COLUMNS
    conn = sqlite3.connect(db)
    try:
        assert conn.execute(V1_SELECT).fetchall() == before + [new_row]
    finally:
        conn.close()


def test_unknown_schema_is_not_migrated(tmp_path):
    db = tmp_path / "roomcall.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE requests (id INTEGER PRIMARY KEY, room INTEGER, extra TEXT)")
    conn.execute("INSERT INTO requests (room, extra) VALUES (12, 'keep me')")
    conn.commit()
    conn.close()

    with pytest.raises(MigrationError):
        init_db(str(db))

    assert user_version(db) == 0
    assert columns(db) == ["id", "room", "extra"]
    assert backups(db) == []
    conn = sqlite3.connect(db)
    try:
        assert conn.execute("SELECT room, extra FROM requests").fetchall() == [(12, "keep me")]
    finally:
        conn.close()


def test_failure_after_table_swap_restores_v1(tmp_path, monkeypatch):
    # The final check in _migrate_v1_to_v2 runs after DROP and RENAME; make it
    # fail there and check that the whole swap is rolled back.
    db = tmp_path / "roomcall.db"
    before = make_v1_db(db)
    monkeypatch.setattr(roomcall, "V2_COLUMNS", roomcall.V2_COLUMNS + ["not_there"])

    with pytest.raises(MigrationError, match="not as expected"):
        init_db(str(db))

    assert user_version(db) == 0
    assert columns(db) == roomcall.V1_COLUMNS
    conn = sqlite3.connect(db)
    try:
        assert conn.execute(V1_SELECT).fetchall() == before
        assert conn.execute(
            "SELECT count(*) FROM sqlite_master WHERE name = 'requests_v2'"
        ).fetchone()[0] == 0
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        conn.close()


@pytest.mark.parametrize("damage", [
    "UPDATE requests_v2 SET note = 'changed' WHERE id = 3",
    "UPDATE requests_v2 SET status = 'Waiting' WHERE id = 1",
    "DELETE FROM requests_v2 WHERE id = 5",
    "UPDATE requests_v2 SET id = 99 WHERE id = 17",
])
def test_verify_copy_detects_a_bad_copy(tmp_path, damage):
    db = tmp_path / "roomcall.db"
    make_v1_db(db)
    conn = sqlite3.connect(db)
    try:
        conn.execute(
            "CREATE TABLE requests_v2 " + roomcall.TABLE_DEFINITION
        )
        conn.execute(
            "INSERT INTO requests_v2 (id, room, type, note, status, created_at)"
            " SELECT id, room, type, note, status, created_at FROM requests"
        )
        roomcall._verify_copy(conn, 17)  # an exact copy passes
        conn.execute(damage)
        with pytest.raises(MigrationError):
            roomcall._verify_copy(conn, 17)
    finally:
        conn.close()
