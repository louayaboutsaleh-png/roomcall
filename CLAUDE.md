# RoomCall — Project rules for Claude

Requirements and acceptance criteria live in `SPEC.md`. It is the source of truth.

## Stack
- Python 3 + Flask
- SQLite, database file `roomcall.db` (ignored by git)
- Plain HTML/CSS/JS in `templates/` and `static/`. No frontend framework.

## Structure
```
app.py
requirements.txt
templates/
static/
tests/
```

## Run locally
- `python -m flask --app app run --port 8000`, then open http://127.0.0.1:8000/room/12
- Use port 8000: Chrome blocks some ports (such as 5060).

## Tests
- pytest, all tests in `tests/`.
- One test per acceptance criterion, named after its ID: `test_A<n>_...` (e.g. `test_A1_guest_sends_towels`).
- Run with: `python -m pytest -v`

## Secrets
- `STAFF_KEY` comes only from an environment variable. Never hard-code it. Staff open the reception screen with `/reception?key=...`; there are no sessions.
- Never commit `.env` or `roomcall.db`.

## Privacy
- Store only: room number, request type, note, status and time (plus an internal request ID).
- Never store names, phone numbers or email addresses.

## Workflow
1. Before building a feature, ask the **architect** agent for a plan.
2. After building, run the **tester** agent.
3. Before every commit, run the **reviewer** agent and fix every "Must fix" item.

## Keep it simple
Build only what `SPEC.md` asks for. Nothing in its "Out of scope" section.

## Hosting
PythonAnywhere (free tier).
