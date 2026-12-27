# RoomCall v2 plan (R8–R11)

The architect agent's plan for version 2, updated with the decisions taken and
the progress so far. Requirements and acceptance criteria are in `SPEC.md`
(R8–R11, A21–A39), which remains the source of truth.

Branch: `v2`. Status as of 27 December 2026.

## Status at a glance

| Step | What | Criteria | Status |
|---|---|---|---|
| — | SPEC.md and CLAUDE.md for v2 | A1–A39 wording | Done (`b9c91ce`) |
| R8.1 | Schema v2 and safe startup migration; new consent line | A4, A5; enables A22–A29, A37–A39 | Done (`de683da`) |
| R8.2 | Migration tests on a v1-shaped database | — | Done (`118af87`) |
| R8.3 | Start → Done on reception | A21, A22, A23 (keeps A11, A12, A17) | Done (`8376364`) |
| R8.4 | Guest status colours incl. In progress | A24, A25 | Done (`7d6616a`) |
| — | Tests never touch the real roomcall.db | — | Done (`f7a36d8`) |
| — | Agent files list the v2 stored fields | — | Done (`851319f`) |
| R9.1 | Rating endpoint | A28, A29 | Done (`f177857`) |
| R9.2 | Guest rating UI | A26, A27 | Done (`795dc41`) |
| R10.1 | Room code helpers and test fixtures | enables A30–A34 | Done (`704ed8a`) |
| R10.2 | Move tests to coded links (planned as R10.2a + R10.2b, done as one step) | keeps A1–A29 | Done (`4635f23`) |
| R10.3 | Enforce the code on page, status poll and send | A30, A31, A32 | Done (`47e6f5b`) |
| R10.4 | Enforce the code on rating | A29 (code clause), A31, A32 | Done (`cf00c43`) |
| R10.5 | Manager QR page `/manager/qr` | A34 | Done (`75c7985`) |
| R10.6 | Delete `docs/qr_cards.html`; secret and code hygiene tests | A33, A35 | Done (`5cdf1e3`) |
| R10.7 | Note the pilot-link break in AI_USE.md | — | Done |
| R11.1 | `/manager` gate and page skeleton | A36 | Done (`5349fff`) |
| R11.2 | `today_stats(db, now)` calculation | A37, A38, A39 | Done (`92b4d2a`) |
| R11.3 | Show the stats on `/manager` | A37, A38, A39 | Done (`fdd84cd`) |

Each step follows the CLAUDE.md workflow: build, run the tester agent, run the
reviewer agent, and commit and push only on a COMMIT verdict.

## Decisions

1. **Room links need the code.** The old criteria that open `/room/<n>`
   (A1–A5, A12–A14, A16, A19) say "with the right code (see R10)". A15 rejects
   invalid room numbers "with or without a code"; the room number is checked
   before the code. Tests build coded links with the `room_url` fixture.
2. **Stored fields** are exactly: room number, request type, note, status
   (Waiting / In progress / Done), time sent (`created_at`), time done
   (`done_at`) and rating, plus the internal ID. There is **no** time-started
   column. R2, A4, A5, CLAUDE.md, the consent line and the agent files list
   these fields. Consent line: "Only the room number, request type, note,
   status, time sent, time done and rating are stored."
3. **Pilot links** such as `/room/101` (sent by WhatsApp) may stop working; the
   pilot is finished and its data stays. Noted in AI_USE.md in R10.7.
4. **Room spam risk** is reduced by R10; the remaining risk is that someone who
   photographs a QR card can still send requests, and changing `ROOM_SECRET`
   invalidates every card (all must be reprinted from `/manager/qr`).
5. **`/manager/qr`** takes `?from=&to=` (default 1 to 10; rooms 1–9999; at most
   50 cards per page). Invalid ranges, or `ROOM_SECRET` not set, show a clear
   message and no cards. If `STAFF_KEY` is not set, access is refused.
6. **"Today"** on the dashboard means requests sent today in the hotel's
   timezone, read from the non-secret environment variable `HOTEL_TZ`
   (default `UTC`) with `zoneinfo`; `tzdata` will be added to
   `requirements.txt` (R11.2). `HOTEL_TZ=Asia/Beirut` will be set on
   PythonAnywhere. The dashboard shows the timezone.
7. **Ties** for most requested type: show all tied types in the order Towels,
   Cleaning, Maintenance, Water, Other. Counts per type use the same order.
8. **Smaller choices:** a disallowed Start or Done is a no-op redirect back to
   the list; an average time under one minute shows "<1 min" (whole minutes,
   rounded down); the average rating has one decimal ("4.0"), with halves rounded up
   ("4.25" shows "4.3").

## Database migration (v1 → v2)

The pilot database holds 17 requests and must survive. SQLite cannot change a
CHECK constraint in place, so the table is rebuilt. `init_db` runs at every
startup:

1. If `PRAGMA user_version` is already 2, do nothing.
2. If a `requests` table with exactly the v1 columns exists, copy the database
   with the sqlite3 backup API to `roomcall.db.v1-backup-<UTC time>` (ignored by
   git through `roomcall.db*`) and check the copy's row count.
3. `BEGIN IMMEDIATE` (write lock). Re-check the version and the table under the
   lock. Compare the backup row by row with the live table; if anything changed
   in between, stop without changing anything (the next start tries again).
4. Create `requests_v2` with the v2 schema and copy every row with its ID;
   `done_at` and `rating` stay NULL for old rows.
5. Verify the row count and that every old value is unchanged.
6. Drop the old table, rename `requests_v2`, and set `sqlite_sequence` to
   max(old seq, max id) so IDs are never reused (a NULL seq counts as 0).
7. Run `PRAGMA integrity_check`, check count and columns, set
   `user_version = 2`, commit.

Any failure rolls back the whole transaction and the app refuses to start, so
it never runs half-migrated. An unknown table layout is never migrated.

Note: the plan first took the backup inside the write lock. That hangs (the
sqlite3 backup API cannot copy while the same connection holds the lock), so
the backup is taken just before the lock and compared under it.

v2 schema:

```sql
CREATE TABLE requests (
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
```

Old Done rows have no `done_at`, so R11 leaves them out of the average time.

**Before deploying:** download `roomcall.db` from PythonAnywhere, run the
migration on a copy and check that `SELECT count(*) FROM requests` is 17. After
the reload, check the count again on the server. (The local `roomcall.db` holds
only 1 request; the 17 pilot requests are on PythonAnywhere.) At the actual
deploy the live database held 27 requests (the 17 pilot requests plus 10 added
later), and the count was 27 before and after; see AI_USE.md section 7.

## Steps

### R8 — In progress status (A21–A25)

**R8.1 Schema v2, safe startup migration, new consent line** — Done.
Files: `app.py`, `templates/room.html`, `tests/test_privacy.py`.
Replace the schema and `init_db` with the v2 schema and migration above; change
the consent line; update A4's text and A5's column set
`{id, room, type, note, status, created_at, done_at, rating}`.
Done when the suite is green, a fresh database has `user_version` 2 and a
second start changes nothing. Also updated: the privacy notes in
`templates/home.html` and `docs/pitch.md`.

**R8.2 Migration tests on a v1-shaped database** — Done.
File: `tests/test_migration.py`. A 17-row v1 database (Unicode/HTML and
200-character notes): all rows and IDs kept, backup in v1 layout, runs only
once, IDs never reused, NULL sequence, empty v1 table, fresh v2 database, v2
CHECK constraints, rollback on failure before and after the table swap, a
change after the backup stops the migration, damaged copies are detected, an
unknown schema is left alone.

**R8.3 Start → Done on reception** — Done.
Files: `app.py`, `templates/reception.html`, `static/style.css`, tests.
The open list is Waiting + In progress with each status shown. A Waiting item
has a Start button (hidden `action=start`), an In progress item a Done button
(hidden `action=done`); the form still has no action attribute, so the staff
key stays out of the HTML. Each change is one conditional UPDATE
(`Waiting → In progress`, `In progress → Done` with `done_at`); anything else
changes nothing and redirects with 303. A11, A12 and A17 tests start first.

**R8.4 Guest status colours** — Done.
Files: `templates/room.html`, `static/style.css`, `static/room.js`, tests.
The pill class is a slug (`pill-waiting`, `pill-in-progress`, `pill-done`);
the old class for In progress contained a space. New blue pair
`--blue-bg` / `--blue-text` (6.8:1).

### R9 — Rating (A26–A29)

**R9.1 Rating endpoint** — Done.
`POST /room/<n>/rating` reads only `id` and `rating` (must match `[1-5]`) and
runs `UPDATE … SET rating=? WHERE id=? AND room=? AND status='Done' AND rating IS NULL`.
One changed row → 303 to the room page; otherwise 400 "This request can't be
rated." and nothing stored.

**R9.2 Guest rating UI** — Done.
After Done the page shows "How was the service?" with five star buttons; after
rating, "Thank you! You rated the service N out of 5." and no stars. `room.js`
swaps in `#rating` (inside an `aria-live` wrapper) when it first sees Done and
then stops. `room.js` polls the request's room page from `data-poll-url`, not
`location.href` (which after a rejected rating was the rating URL and gave 405
forever). The star row fits a 375px phone.

### R10 — Secret room code (A30–A35)

**R10.1 Code helpers and test fixtures** — Done.
`room_code(room)`: HMAC-SHA256 of `room:<n>` keyed with `ROOM_SECRET`
(environment only), first 16 hex characters (64 bits); None if the secret is
unset or empty. `room_code_ok(room, code)`: constant-time compare of UTF-8
bytes; False without a secret. Conftest: an autouse fake `ROOM_SECRET` and the
`room_url()` builder (raises if the secret is unset).

**R10.2 Move the tests to coded links** — Done (planned as R10.2a guest tests
and R10.2b reception/status tests; done in one step). Every guest-side request
in the tests uses `room_url`; A15 tries invalid rooms with and without a code;
other-room checks use that room's own code. No app change.

**R10.3 Enforce the code on page, status poll and send** — Done.
`GET` and `POST /room/<n>` check the room number (A15), then the code; on
failure 403 with `templates/scan_qr.html` ("Please scan the QR card in your
room"), no form, nothing read or saved. The code is carried in the send form,
error page, redirect, `data-poll-url` and rating form. Guest pages send
`Referrer-Policy: no-referrer`.

**R10.4 Enforce the code on rating** — Done.
Files: `app.py`, tests.
The rating endpoint checks `room_code_ok` right after `parse_room` and returns
the scan page before any database read or write. Tests: a rating with no code,
a wrong code, or `ROOM_SECRET` unset is rejected and `rating` stays NULL
(A29's code clause, A31, A32); A27 still passes. See open issues below.

**R10.5 Manager QR page** — Done.
Files: `app.py`, `templates/manager_qr.html`, `static/qr_cards.js`,
`static/vendor/qrcode.min.js` (local copy of qrcodejs 1.0.0, the library the
old page loaded from a CDN), tests.
`GET /manager/qr?key=…&from=…&to=…` checks the staff key first (403 "Access
denied", no codes; also when `STAFF_KEY` is not set). Then the range (decision
5) and `ROOM_SECRET` (clear message, no cards). Otherwise one card per room,
each with `url_for("room_page", number=n, code=room_code(n), _external=True)`
as text and in `data-url`; a local script draws the QR codes, so no CDN script
runs on a page that holds every code. Staff-only headers; reuse the print CSS
from `docs/qr_cards.html` (now deleted). Test: A34.
As built: an invalid range answers 400 and a missing `ROOM_SECRET` 503, both
with the message and no cards; `from` given without `to` keeps the default
`to=10`. There are no next/previous links or range form, so the staff key is
never written into the page. `static/vendor/qrcode.LICENSE.txt` records the
library's source, SRI hash and MIT licence.

**R10.6 Delete the old cards; secret and code hygiene tests** — Done.
`git rm docs/qr_cards.html`. A33: `ROOM_SECRET` is read only from the
environment and its value is in no tracked file or Git history; the database
has no code column and stores no code. A35: the old file is gone and no
tracked file contains a valid room code.

**R10.7 Note the pilot-link break in AI_USE.md** — Done (AI_USE.md section 7).
Pilot links and the printed v1 cards now show the scan message; the 17 pilot
requests were kept by the migration with their IDs and a backup;
`docs/qr_cards.html` was replaced by `/manager/qr`. The reviewer checks that the
entry contains no secret, key or room code.

### R11 — Manager dashboard (A36–A39)

**R11.1 `/manager` gate and page skeleton** — Done.
`GET /manager` checks the staff key before touching the database (403 with
the denied page otherwise, also when `STAFF_KEY` is unset or empty) and uses
staff-only headers. Slots for total, most requested type, the five counts,
average time to Done and average rating. Test: A36.
As built: `templates/manager.html` shows "—" in every slot until R11.3
fills them in; the denied page is the same one `/reception` uses.

**R11.2 `today_stats(db, now)`** — Done.
Files: `app.py`, tests, `requirements.txt` (`tzdata`).
Today = local midnight to next local midnight in `HOTEL_TZ`, converted to UTC
ISO bounds; `WHERE created_at >= ? AND created_at < ?`. Counts by type with
zeros filled in; ties per decision 7; average time to Done only over rows with
`done_at` (whole minutes, "<1 min"); average rating over rated rows (one
decimal); "—" when there is nothing to average. `now` is a parameter, and tests
use a fixed time at local midday plus a midnight boundary case. Tests: A37,
A38, A39.
As built: `hotel_timezone()` falls back to `UTC` for an unset, empty or
unknown `HOTEL_TZ` (the page shows the name, so a wrong value shows up as
"UTC"); `today_bounds()` gives the UTC bounds; the average time is the mean in
seconds, then rounded down. `tzdata==2026.6` is in `requirements.txt`.

**R11.3 Show the stats on `/manager`** — Done.
Render `today_stats(get_db(), datetime.now(timezone.utc))` as a simple
responsive list with the timezone shown; no auto-refresh. Route-level tests
for A37, A38 and A39 (an empty database shows 0 and "—" with status 200).

## Open issues for R10.4

Found by the reviewer in R10.3. Issues 1–3 are closed by R10.4 (issue 3: the
"Invalid room number" pages now send `Referrer-Policy: no-referrer`); issue 4
remains a hosting note:

1. **The rating route does not check the code.** With no code, a wrong code,
   or with `ROOM_SECRET` unset (A32), anyone can rate an unrated Done request
   (the code clause of A29).
2. **A rejected rating leaks a request's details.** Without the right code,
   `POST /room/<n>/rating` with a request ID returns the room page with that
   request's type, status and, if rated, its rating (not the note), plus the
   request form, for any ID that belongs to that room number. Request IDs are
   easy to count up. It cannot be used to send a request (the send route
   rejects the wrong code). Fix: check the code right after the room number and
   return the scan page before any database access.
3. **Small:** the "Invalid room number" pages don't yet send
   `Referrer-Policy: no-referrer`, unlike the other guest pages.
4. **Hosting note:** PythonAnywhere's access logs record full request URLs,
   so they will contain room codes. Treat those logs as sensitive.

## Other risks and notes

- **Going live with R10:** set `ROOM_SECRET` (long and random, different from
  `STAFF_KEY`) on PythonAnywhere first, print the new cards from `/manager/qr`,
  and swap them in when deploying. The current printed cards and the pilot
  links stop working then.
- **Codes never change** unless `ROOM_SECRET` changes; a past guest who kept the
  link can still send requests (the remaining room spam risk).
- **Full URLs behind the PythonAnywhere proxy** may come out as `http://`;
  check one card's link on the live site before printing them all.
- **"Today" relies on string comparison of `created_at`**, which works because
  every time is written as `datetime.now(timezone.utc).isoformat()`.
- **A request sent yesterday and Done today** is not in today's average time,
  because "today" counts by time sent.
- **Tests and the real database:** the app is created lazily (`app.app`), and
  the test run points the default database folder to a temporary folder and
  fails if any `roomcall.db*` file in the project changes.
- **Not checked by automated tests:** real rendering at 375px and the
  3-second live updates (checked through the HTML, CSS and JavaScript only).
