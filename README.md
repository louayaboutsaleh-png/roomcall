# RoomCall

RoomCall lets guests at a small hotel ask for help from their room in one tap.

Each room has a QR code that opens that room's page. The guest picks a request type, can add a short note, and taps **Send**. The request appears on the reception screen within 3 seconds, with the room number, the note and how long ago it was sent. Reception taps **Done** when it has been handled, and the guest's page changes to **Done** without a reload.

## Public link

**https://abed12.pythonanywhere.com**

- Guest page (example for room 12): https://abed12.pythonanywhere.com/room/12
- Reception screen: `https://abed12.pythonanywhere.com/reception?key=<staff key>`

The staff key is not published. Hotel staff get it from the team.

## How it works

1. The guest scans the QR code in their room, which opens `/room/<number>`. Rooms are numbered 1 to 9999.
2. The guest picks exactly one request type: **Towels, Cleaning, Maintenance, Water** or **Other**. They can add a note of up to 200 characters, then tap **Send**.
3. The guest sees "Request sent" with the status **Waiting**.
4. Reception opens `/reception?key=...`. It lists open requests newest first and refreshes every 3 seconds.
5. Reception taps **Done**. The request leaves the list, and the guest's page shows **Done** within 3 seconds.

Unknown request types, notes over 200 characters and invalid room numbers are rejected with a clear message. Both pages work on a 375px-wide phone and on a laptop.

## Privacy

RoomCall has no accounts, no payments and no guest names. For each request it stores only:

- room number
- request type
- note
- time

Internally each request also has a status (Waiting or Done) and an ID. Nothing else is stored, and names, phone numbers and email addresses are never stored. The guest page asks guests not to write their name or phone number in the note.

## Run locally (Windows, PowerShell)

You need Python 3. In the project folder:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Choose your own staff key. Never commit it.
# One way to make one: python -c "import secrets; print(secrets.token_urlsafe(24))"
$env:STAFF_KEY = "<your-own-secret-key>"

python -m flask --app app run --port 8000
```

Then open:

- Guest page: http://127.0.0.1:8000/room/12
- Reception: `http://127.0.0.1:8000/reception?key=<your-own-secret-key>`

Notes:

- Use port 8000. Chrome blocks some ports, such as 5060.
- `$env:STAFF_KEY` lasts only for this PowerShell window.
- If `STAFF_KEY` is not set, `/reception` refuses everyone.
- The database file `roomcall.db` is created on first run. Git ignores it.

## Run the tests

```powershell
python -m pytest -v
```

There is one test per acceptance criterion in [SPEC.md](SPEC.md), named after its ID (`test_A1_...` to `test_A19_...`), plus two extra tests: one checks the "how long ago" labels, the other that an out-of-range request ID in the page link is ignored. The tests write only to a temporary database and use a fake staff key, so they never add requests to `roomcall.db` and need no `STAFF_KEY`.

## Repo layout

```
app.py                  Flask app: routes, validation, SQLite access
requirements.txt        Flask and pytest
templates/              HTML pages (shared layout, guest page, reception, access denied, invalid room)
static/style.css        Responsive styles (375px phone to laptop)
static/reception.js     Reception list refresh every 3 s
static/room.js          Guest status refresh every 3 s until Done
tests/                  pytest tests, one per acceptance criterion
SPEC.md                 Requirements (R1–R6) and acceptance criteria (A1–A19)
CLAUDE.md               Project rules for Claude Code
AI_USE.md               How we used AI on this project
.claude/agents/         Our three Claude Code agents: architect, tester, reviewer
docs/                   M1 pitch (pitch.md, pitch.pdf)
```

## Team

**Team name:** AL

**Members:**

- Louay Abou Saleh
- Abed Kaakour
