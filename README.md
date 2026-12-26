# RoomCall

RoomCall lets guests at a small hotel ask for help from their room in one tap.

Each room has its own QR card. Scanning it opens that room's page, with a secret room code in the link. The guest picks a request type, can add a short note, and taps **Send**. The request appears on the reception screen within 3 seconds. Reception taps **Start** when someone is on it and **Done** when it has been handled, and the guest's page follows along without a reload. Once a request is Done, the guest can rate the service from 1 to 5 stars. A manager page shows today's numbers.

## Public link

**https://abed12.pythonanywhere.com**

- Guest pages: open them from the room's QR card. A room link looks like `/room/12?code=<room code>`; `/room/12` on its own (as in the pilot) now only says to scan the QR card in the room.
- Reception screen: `https://abed12.pythonanywhere.com/reception?key=<staff key>`
- Manager dashboard: `https://abed12.pythonanywhere.com/manager?key=<staff key>`
- QR cards to print: `https://abed12.pythonanywhere.com/manager/qr?key=<staff key>`

The staff key and the room codes are not published. Hotel staff get the key from the team, and the room codes are only on the printed cards and the staff-only `/manager/qr` page.

## How it works

1. The guest scans the QR card in their room, which opens `/room/<number>?code=<room code>`. Rooms are numbered 1 to 9999. Without the right code for that room the page says "Please scan the QR card in your room" and no request or rating can be sent.
2. The guest picks exactly one request type: **Towels, Cleaning, Maintenance, Water** or **Other**. They can add a note of up to 200 characters, then tap **Send**.
3. The guest sees "Request sent" with the status **Waiting** (amber).
4. Reception opens `/reception?key=...`. It lists open requests (Waiting and In progress) newest first, with each status, and refreshes every 3 seconds.
5. Reception taps **Start** on a Waiting request: it becomes **In progress** (blue). Then **Done**: it leaves the list and gets a time done. The guest's page shows each change within 3 seconds.
6. When the request is Done (green), the guest's page asks "How was the service?" with five stars. The guest can rate once; the page then says "Thank you! You rated the service N out of 5."

Unknown request types, notes over 200 characters, invalid room numbers and invalid ratings are rejected with a clear message. The guest and reception pages work on a 375px-wide phone and on a laptop.

### Room codes

Each room's code is derived from the room number and the secret `ROOM_SECRET` (an HMAC, 16 hex characters). The code is never stored in the database or in Git; the server recomputes it when a link is opened. If `ROOM_SECRET` is not set, no room page accepts requests.

Changing `ROOM_SECRET` changes every room's code at once, so all cards must then be reprinted. Anyone who photographs a card can still send requests for that room.

### Manager pages

Both need the staff key, like `/reception`. Without the right key, or if `STAFF_KEY` is not set, they show "Access denied".

- **`/manager`** shows, for requests sent today in the hotel's timezone (`HOTEL_TZ`, default `UTC`): the number of requests, the most requested type (all tied types if there is a tie), the count per type, the average time from sent to Done (whole minutes, "<1 min" under a minute) and the average rating (one decimal, halves rounded up). "—" means there is nothing to show yet. The page shows which timezone it uses and does not refresh by itself.
- **`/manager/qr`** shows printable QR cards, six per A4 page, for rooms 1 to 10. Add `&from=101&to=110` for other rooms (1 to 9999, `from` not greater than `to`, at most 50 cards per page); otherwise, or if `ROOM_SECRET` is not set, the page shows a clear message and no cards. Print on A4 at 100% with background graphics on, then cut along the dashed lines. The QR codes are drawn by a local copy of qrcodejs (`static/vendor/`), so the page loads no outside scripts.

## Privacy

RoomCall has no accounts, no payments and no guest names. For each request it stores only:

- room number
- request type
- note
- status (Waiting, In progress or Done)
- time sent
- time done
- rating

plus an internal ID. Nothing else is stored, and names, phone numbers and email addresses are never stored. The guest page asks guests not to write their name or phone number in the note.

## Environment variables

| Variable | What it is | Secret? |
|---|---|---|
| `STAFF_KEY` | Key for `/reception`, `/manager` and `/manager/qr` (`?key=...`). If unset, these pages refuse everyone. | Yes |
| `ROOM_SECRET` | Secret used to derive the room codes. If unset, no room page accepts requests and `/manager/qr` shows no cards. Use a different value from `STAFF_KEY`. | Yes |
| `HOTEL_TZ` | The hotel's timezone for "today" on `/manager`, e.g. `Asia/Beirut`. Default `UTC`; an unknown name also falls back to `UTC`. | No |

Set them only in your shell or on the server (on PythonAnywhere, for example in the WSGI file from the Web tab, which is not in Git). Never put `STAFF_KEY` or `ROOM_SECRET` in a file in Git, and never commit a room code. Full page addresses contain the key or a room code, so treat server access logs as sensitive.

## Run locally (Windows, PowerShell)

You need Python 3. In the project folder:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Choose your own values. Never commit them.
# One way to make one: python -c "import secrets; print(secrets.token_urlsafe(24))"
$env:STAFF_KEY = "<your-own-staff-key>"
$env:ROOM_SECRET = "<your-own-room-secret>"
$env:HOTEL_TZ = "Asia/Beirut"   # optional, default UTC

python -m flask --app app run --port 8000
```

Then open:

- QR cards and room links: `http://127.0.0.1:8000/manager/qr?key=<your-own-staff-key>`. Each card shows its room link (with the code) under the QR code; open one to get a guest page.
- Reception: `http://127.0.0.1:8000/reception?key=<your-own-staff-key>`
- Manager dashboard: `http://127.0.0.1:8000/manager?key=<your-own-staff-key>`

Notes:

- Use port 8000. Chrome blocks some ports, such as 5060.
- `$env:...` values last only for this PowerShell window.
- The database file `roomcall.db` is created on first run. Git ignores it. A version 1 database is upgraded automatically at startup, with a backup copy (`roomcall.db.v1-backup-<time>`) kept next to it.

## Run the tests

```powershell
python -m pytest -v
```

There is one test per acceptance criterion in [SPEC.md](SPEC.md), named after its ID (`test_A1_...` to `test_A39_...`), plus extra tests for the database upgrade, the room code helpers, the "how long ago" labels and a few edge cases. The tests write only to a temporary database and use a fake staff key and room secret, so they never touch `roomcall.db` and need no environment variables.

If `ROOM_SECRET` is set in your shell, the A33 and A35 tests also check that its real value and its room codes are in no file in Git. Without it they warn that this part was skipped.

## Repo layout

```
app.py                  Flask app: routes, validation, room codes, stats, SQLite access and upgrade
requirements.txt        Flask, pytest and tzdata
templates/              HTML pages (shared layout, type icons, home, guest page, scan message,
                        reception, manager dashboard, QR cards, access denied, invalid room)
static/style.css        Responsive styles (375px phone to laptop)
static/reception.js     Reception list refresh every 3 s
static/room.js          Guest status refresh every 3 s until Done, then the rating
static/qr_cards.js      Draws the QR codes on /manager/qr
static/vendor/          Local copy of qrcodejs 1.0.0 and its MIT licence
tests/                  pytest tests, one per acceptance criterion, plus extra checks
SPEC.md                 Requirements (R1–R11) and acceptance criteria (A1–A39)
CLAUDE.md               Project rules for Claude Code
AI_USE.md               How we used AI on this project
.claude/agents/         Our three Claude Code agents: architect, tester, reviewer
docs/                   M1 pitch (pitch.md, pitch.pdf) and the v2 plan (v2-plan.md)
```

## Team

**Team name:** AL

**Members:**

- Louay Abou Saleh
- Abed Kaakour
