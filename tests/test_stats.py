"""Unit tests for the manager dashboard numbers, SPEC R11: A37, A38, A39 (step R11.2).

These call app.today_stats(db, now) directly on a fresh v2 database built with
app.init_db, with rows inserted by hand at fixed times and a fixed `now`.
Route-level checks for /manager are added to these same tests in R11.3.

Times are stored like the app stores them: datetime(..., tzinfo=UTC).isoformat().
"""
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from app import init_db, today_stats

UTC = timezone.utc
ALL_TYPES = ["Towels", "Cleaning", "Maintenance", "Water", "Other"]
NO_VALUE = "—"

# Fixed "now": 2026-12-26 12:00 UTC (14:00 in Beirut, which is UTC+2 in December).
NOW = datetime(2026, 12, 26, 12, 0, 0, tzinfo=UTC)
TODAY_9AM = datetime(2026, 12, 26, 9, 0, 0, tzinfo=UTC)
YESTERDAY_9AM = datetime(2026, 12, 25, 9, 0, 0, tzinfo=UTC)


@pytest.fixture
def make_db(tmp_path):
    """Return a function that creates a fresh v2 database and an open connection to it."""
    opened = []

    def build(name="stats.db"):
        path = str(tmp_path / name)
        init_db(path)
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
        opened.append(conn)
        return conn

    yield build
    for conn in opened:
        conn.close()


def _add(db, req_type, created_at, status="Waiting", done_at=None, rating=None, room=101, note=""):
    """Insert one request row with fixed times (aware datetimes or None)."""
    db.execute(
        "INSERT INTO requests (room, type, note, status, created_at, done_at, rating)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (room, req_type, note, status, created_at.isoformat(),
         done_at.isoformat() if done_at else None, rating),
    )
    db.commit()


def _done(db, req_type, created_at, after, rating=None, room=101):
    """Insert a Done request whose time done is `after` (a timedelta) past the time sent."""
    _add(db, req_type, created_at, status="Done", done_at=created_at + after,
         rating=rating, room=room)


def test_A37_today_counts_and_most_requested_type(make_db, monkeypatch):
    """A37 (R11)
    Given today rooms sent 3 "Towels", 1 "Water" and 1 "Cleaning", and yesterday 2 "Water",
    When staff open /manager with the right key,
    Then it shows 5 requests, most requested type "Towels", and the counts Towels 3,
    Cleaning 1, Maintenance 0, Water 1, Other 0, in that order.

    Calculation checks (R11.2, decisions 6 and 7): ties show all tied types in
    the order Towels, Cleaning, Maintenance, Water, Other; "today" is local
    midnight to next local midnight in HOTEL_TZ; HOTEL_TZ unset means "UTC".
    """
    # --- Main case (HOTEL_TZ unset -> UTC) ---
    monkeypatch.delenv("HOTEL_TZ", raising=False)
    db = make_db("main.db")
    for i in range(3):
        _add(db, "Towels", TODAY_9AM + timedelta(minutes=i), room=101 + i)
    _add(db, "Water", TODAY_9AM + timedelta(minutes=10), room=104)
    _add(db, "Cleaning", TODAY_9AM + timedelta(minutes=20), room=105)
    _add(db, "Water", YESTERDAY_9AM, room=106)
    _add(db, "Water", YESTERDAY_9AM + timedelta(hours=1), room=107)

    stats = today_stats(db, NOW)
    assert stats["total"] == 5
    assert stats["top"] == "Towels"
    assert list(stats["counts"].items()) == [
        ("Towels", 3), ("Cleaning", 1), ("Maintenance", 0), ("Water", 1), ("Other", 0),
    ]
    assert stats["tz"] == "UTC"

    # --- Tie case: Other, Water and Cleaning tied at 2 (inserted out of order) ---
    db = make_db("tie.db")
    for req_type in ["Other", "Water", "Other", "Cleaning", "Water", "Cleaning", "Towels"]:
        _add(db, req_type, TODAY_9AM)
    stats = today_stats(db, NOW)
    assert stats["total"] == 7
    assert stats["top"] == "Cleaning, Water, Other"
    assert list(stats["counts"]) == ALL_TYPES

    # --- Midnight boundary in Asia/Beirut (UTC+2 in December) ---
    # The Beirut day 2026-12-26 starts at 2026-12-25 22:00:00 UTC and ends at
    # 2026-12-26 22:00:00 UTC. "now" is local midday.
    monkeypatch.setenv("HOTEL_TZ", "Asia/Beirut")
    db = make_db("beirut.db")
    beirut_midday = datetime(2026, 12, 26, 10, 0, 0, tzinfo=UTC)  # 12:00 in Beirut
    _add(db, "Water", datetime(2026, 12, 25, 21, 59, 59, tzinfo=UTC))           # yesterday (23:59:59 local)
    _add(db, "Water", datetime(2026, 12, 25, 21, 59, 59, 999999, tzinfo=UTC))   # yesterday, with microseconds
    _add(db, "Towels", datetime(2026, 12, 25, 22, 0, 0, tzinfo=UTC))            # today, exactly local midnight
    _add(db, "Cleaning", datetime(2026, 12, 25, 22, 0, 0, 500000, tzinfo=UTC))  # today, with microseconds
    _add(db, "Maintenance", datetime(2026, 12, 26, 21, 59, 59, 999999, tzinfo=UTC))  # today, last moment
    _add(db, "Other", datetime(2026, 12, 26, 22, 0, 0, tzinfo=UTC))             # tomorrow, local midnight
    _add(db, "Other", datetime(2026, 12, 26, 22, 0, 0, 1, tzinfo=UTC))          # tomorrow, with microseconds

    stats = today_stats(db, beirut_midday)
    assert stats["tz"] == "Asia/Beirut"
    assert stats["total"] == 3
    assert list(stats["counts"].items()) == [
        ("Towels", 1), ("Cleaning", 1), ("Maintenance", 1), ("Water", 0), ("Other", 0),
    ]
    assert stats["top"] == "Towels, Cleaning, Maintenance"

    # --- HOTEL_TZ unset again -> "UTC", and the UTC day is used ---
    monkeypatch.delenv("HOTEL_TZ")
    stats = today_stats(db, beirut_midday)
    assert stats["tz"] == "UTC"
    # UTC day 2026-12-26: Maintenance at 21:59:59.999999 and both Other rows at 22:00.
    assert stats["total"] == 3
    assert stats["counts"]["Maintenance"] == 1
    assert stats["counts"]["Other"] == 2
    assert stats["counts"]["Towels"] == 0


def test_A38_average_time_sent_to_done(make_db, monkeypatch):
    """A38 (R11)
    Given today two requests were marked Done 4 and 6 minutes after they were sent,
    and one other request is still open,
    When staff open /manager,
    Then the average time from sent to Done shows 5 min.

    Calculation checks (R11.2, decision 8): whole minutes rounded down; under one
    minute is "<1 min"; an old v1-style Done row with no time done is left out;
    a request sent yesterday and done today is not counted.
    """
    monkeypatch.delenv("HOTEL_TZ", raising=False)

    # --- Main case ---
    db = make_db("main.db")
    _done(db, "Towels", TODAY_9AM, timedelta(minutes=4), room=101)
    _done(db, "Water", TODAY_9AM + timedelta(minutes=30), timedelta(minutes=6), room=102)
    _add(db, "Cleaning", TODAY_9AM + timedelta(minutes=40), status="In progress", room=103)
    # Old v1-style Done row: status Done but done_at NULL -> left out of the average.
    _add(db, "Other", TODAY_9AM + timedelta(minutes=50), status="Done", done_at=None, room=104)
    # Sent yesterday, done today (after 2 hours) -> not counted.
    _done(db, "Maintenance", datetime(2026, 12, 25, 23, 0, 0, tzinfo=UTC), timedelta(hours=2), room=105)

    stats = today_stats(db, NOW)
    assert stats["avg_time"] == "5 min"

    # --- Under one minute -> "<1 min" ---
    db = make_db("fast.db")
    _done(db, "Towels", TODAY_9AM, timedelta(seconds=30))
    _done(db, "Water", TODAY_9AM, timedelta(seconds=59))
    assert today_stats(db, NOW)["avg_time"] == "<1 min"

    # --- Rounded down: 5 min 30 s and 6 min 28 s average to 5 min 59 s -> "5 min" ---
    db = make_db("round.db")
    _done(db, "Towels", TODAY_9AM, timedelta(minutes=5, seconds=30))
    _done(db, "Water", TODAY_9AM, timedelta(minutes=6, seconds=28))
    assert today_stats(db, NOW)["avg_time"] == "5 min"

    # --- Only v1-style Done rows (no done_at) and open requests -> "—" ---
    db = make_db("nodone.db")
    _add(db, "Towels", TODAY_9AM, status="Done", done_at=None)
    _add(db, "Water", TODAY_9AM)
    assert today_stats(db, NOW)["avg_time"] == NO_VALUE


def test_A39_average_rating_and_empty_day(make_db, monkeypatch):
    """A39 (R11)
    Given today's Done requests were rated 5, 4 and 3 and one is not rated,
    When staff open /manager,
    Then the average rating shows 4.0;
    and Given there are no requests today,
    Then the page shows 0 requests and "—" for the most requested type and both
    averages, without an error.
    """
    monkeypatch.delenv("HOTEL_TZ", raising=False)

    # --- Ratings 5, 4, 3 plus one unrated -> "4.0" ---
    db = make_db("rated.db")
    _done(db, "Towels", TODAY_9AM, timedelta(minutes=5), rating=5, room=101)
    _done(db, "Water", TODAY_9AM, timedelta(minutes=5), rating=4, room=102)
    _done(db, "Cleaning", TODAY_9AM, timedelta(minutes=5), rating=3, room=103)
    _done(db, "Other", TODAY_9AM, timedelta(minutes=5), rating=None, room=104)
    # A rating from yesterday must not count.
    _done(db, "Towels", YESTERDAY_9AM, timedelta(minutes=5), rating=1, room=105)

    assert today_stats(db, NOW)["avg_rating"] == "4.0"

    # --- No requests today (but some yesterday) ---
    db = make_db("empty.db")
    _done(db, "Water", YESTERDAY_9AM, timedelta(minutes=3), rating=5, room=201)
    _add(db, "Towels", YESTERDAY_9AM + timedelta(hours=2), room=202)

    stats = today_stats(db, NOW)
    assert stats["total"] == 0
    assert stats["top"] == NO_VALUE
    assert stats["avg_time"] == NO_VALUE
    assert stats["avg_rating"] == NO_VALUE
    assert list(stats["counts"].items()) == [(t, 0) for t in ALL_TYPES]
