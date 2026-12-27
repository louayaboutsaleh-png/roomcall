# How we used AI on RoomCall

Team AL: Louay Abou Saleh, Abed Kaakour

## 1. Tools

| Tool | What we used it for |
|------|---------------------|
| **Claude Code** (Claude Pro plan) | Writing the spec, the code, the tests and the docs, through three project agents (section 2). We worked in the terminal on Windows. |
| **GitHub** | Repository https://github.com/louayaboutsaleh-png/roomcall. One commit per step, pushed only after a COMMIT verdict from the reviewer. |
| **PythonAnywhere** (free tier) | Hosting the Flask app at https://abed12.pythonanywhere.com. |

## 2. Our 3 agents and how we used them

The agents are Claude Code subagents defined in `.claude/agents/`. `CLAUDE.md` makes them part of every step:

1. Before building a feature, ask the **architect** for a plan.
2. After building, run the **tester**.
3. Before every commit, run the **reviewer** and fix every "Must fix" item.

| Agent | Tools | Job | Hard limits |
|-------|-------|-----|-------------|
| **architect** | Read, Grep, Glob | Reads `SPEC.md` and the existing code. Splits each requirement into steps of about 30 minutes, each mapped to the acceptance criteria it satisfies. Ends with a coverage table and a list of risks. | Never edits code. Plans only what the spec asks. Never plans storing names, passwords or payments. Secrets only in environment variables. |
| **tester** | Read, Write, Bash | Writes exactly one test per acceptance criterion, named after its ID (`test_A1_...`). Maps Given/When/Then to setup/action/assertions, runs the whole suite, and reports a table of Criterion / Test / PASS or FAIL / Why it failed. | Writes only inside `tests/`. Never changes app code. Never weakens a test to make it pass. Fake data only. No push, deploy or delete. |
| **reviewer** | Read, Grep, Bash (read-only) | Checks every pending change for (A) bugs, (B) leaked secrets and personal data, and (C) mismatches with `SPEC.md`. Returns **COMMIT** or **FIX FIRST**, with "Must fix" items as `file:line → problem → fix` and a spec check per requirement. | Never edits files. Any leaked secret or stored guest name, phone or email means FIX FIRST. |

How it worked in practice:

- Claude Code (the main session) wrote the app code, following the architect's plan.
- The tester wrote and ran the tests.
- The reviewer had the last word before each commit.
- We committed and pushed only on COMMIT. For the "Should fix (optional)" items, we either fixed them in a follow-up step (see section 5) or chose to leave them.

## 3. Key prompts we used

**Agent setup** (6 December 2026). We created each agent with one prompt. Exact wording:

> Create .claude/agents/architect.md as a Claude Code subagent with YAML frontmatter (name, description, tools). Its one job: read SPEC.md (requirements R1.. and acceptance criteria A1.. in Given/When/Then), plan each feature and split it into small steps of about 30 minutes, mapping every step to the acceptance criteria it satisfies. Tools: Read, Grep, Glob only. It must never edit code. Include the RoomCall project context, a clear output format (plan per requirement, steps with files / what to do / done-when, risks), and rules: plan only what the spec asks, keep it simple, never plan storing guest names, passwords or payments, secrets go in environment variables.

> Create .claude/agents/tester.md as a Claude Code subagent with YAML frontmatter. Its one job: write exactly one test per acceptance criterion in SPEC.md (named after the ID, e.g. test_A1_...), mapping Given/When/Then to setup/action/assertions, run the test suite, and report what fails. Tools: Read, Write, Bash only. Rules: write only inside the tests/ folder, never change application code, never weaken a test to make it pass, use fake data only (e.g. room 101, "Towels"), never run deploy/push/delete commands. Output: a table with columns Criterion | Test | PASS/FAIL | Why it failed.

> Create .claude/agents/reviewer.md as a Claude Code subagent with YAML frontmatter. Its one job: check every change before commit for (A) bugs, (B) leaked secrets and personal data — API keys, tokens, .env files, or any guest name/phone/email being stored — and (C) mismatches with SPEC.md. Tools: Read, Grep, Bash only. It never edits files; Bash is only for read-only commands like git diff, git status, git log, grep. Output: a verdict COMMIT or FIX FIRST, with "Must fix" items as file:line → problem → suggested fix, plus a spec check per requirement. Any leaked secret means FIX FIRST.

**SPEC.md and CLAUDE.md** (9 December 2026, commit `b225494`). These sessions ran on Abed's computer; the wording below comes from our own notes.

SPEC.md:

> Create SPEC.md for RoomCall with requirements R1..R6 and acceptance criteria A1.. in Given / When / Then format. Each A must name the R it belongs to.

This was followed by the six requirement descriptions, the instruction "Write at least 8 acceptance criteria", and an "Out of scope" section.

CLAUDE.md:

> Create CLAUDE.md with our project rules for Claude:

This was followed by a list of the rules:
- stack: Python 3 + Flask, SQLite
- the project structure
- pytest, with tests named `test_A<n>_`
- secrets only from environment variables
- privacy rules
- the architect → tester → reviewer workflow

We later edited both files. We added A18, A19 and the known risks to the spec, and a "Run locally" note to `CLAUDE.md`. We also removed `SECRET_KEY` from `CLAUDE.md`.

**The build loop** (9 to 13 December 2026). Every step used the same prompt, with only the step name changed:

> Build step R1.5 only. Then run the tester agent, then the reviewer agent, and commit and push only if the verdict is COMMIT. Stop after that and show me the result.

Variants we used:

> Build step R2.1 only (consent line A4 and the hint under the note box A19). Then run the tester agent, then the reviewer agent, and commit and push only if the verdict is COMMIT. Stop after that and show me the result.

> Yes, fix 1 and 2: ignore a "sent" ID that is out of range instead of crashing, and make the A1 test check the confirmation box itself ("Request sent" and "Waiting" inside it). Add a test for the huge ID case. Then run the tester agent, then the reviewer agent, and commit and push only if the verdict is COMMIT.

> Build step R4.1, then run the tester agent and the reviewer agent, and commit and push only if the verdict is COMMIT. Then do the same for step R4.2. Use the architect's earlier R3/R4 plan. Stop after R4.2 and show me the results.

> Build R6: make sure /room/<n> and /reception work on a 375px-wide phone screen and on a laptop, with no horizontal scrolling. Add tests for A16 and A17. Then run the tester agent and check that every acceptance criterion A1 to A19 has exactly one test. Then run the reviewer agent, and commit and push only if the verdict is COMMIT.

## 4. Agent log

The log is built from three sources:

- **`git log`:** all commit hashes.
- **Saved Claude Code sessions:** M1, R1.5–R2.2, R5, R4.1, R4.2 and R6.
- **Our own notes:** the spec, the R1–R2 plan, R1.1–R1.4, the R3–R4 plan, and R3.1–R3.3. Those sessions ran on Abed's computer.

Test counts come from re-running `python -m pytest` at each step's commit (13 December 2026). Every run had 0 failures.

Before the build steps, the reviewer checked the first commit (`f36ad5b`, M1 pitch and the agent drafts) and the README team update (`5ea2619`). Both got COMMIT.

**Spec review (before `b225494`).**
- The reviewer's first verdict on the spec was FIX FIRST, with one "Must fix": R2 promised that only the room number, request type, note and time are stored, but each request also has a status and an ID.
- We fixed R2 before committing, and a second review said COMMIT (`b225494`).
- After that commit, the reviewer made two optional suggestions, which we took (`3771984`):
  - block `/reception` when `STAFF_KEY` is not set, which became A18
  - drop `SECRET_KEY` from `CLAUDE.md`, since there are no sessions

**Architect plan for R1 and R2.**
- It planned 7 steps: R1.1–R1.5, R2.1 and R2.2.
- It raised two risks:
  - **room spam through guessable room URLs:** we accepted this and added a "Known risks" section to the spec
  - **guests typing personal data into the note:** we added the hint under the note box as A19

Both changes are in `74a4ab5`.

**Architect plan for R3 and R4.**
- It planned 5 steps: R3.1–R3.3, R4.1 and R4.2.
- It asked 4 questions, which we answered:
  - anything under a minute shows as "just now"
  - Done cannot be undone
  - there is no minimum key length
  - there is no "Connection lost" message
- It flagged the risk of the staff key being in the URL. The plan added `Cache-Control: no-store` and `Referrer-Policy: no-referrer` to the reception pages.

| Step | Criteria | What the architect planned | Tester | Reviewer | Commit |
|------|----------|----------------------------|--------|----------|--------|
| R1.1 | (enables all) | Step 1 of the R1/R2 plan. Project skeleton; SPEC gets the note hint (A19) and known risks. | No tests yet (0) | COMMIT¹ | `74a4ab5` |
| R1.2 | (enables A2, A5) | From the R1/R2 plan. SQLite schema with only room, type, note, status, time and ID, plus DB helpers. | No tests yet (0) | COMMIT¹ | `a8a414f` |
| R1.3 | A3 | From the R1/R2 plan. Guest page with exactly five request types, one choice at a time. | 1 passed | COMMIT¹ | `ae8df06` |
| R1.4 | A2, A15 | From the R1/R2 plan. Save guest requests; reject invalid room numbers. | 3/3 passed (A2, A3, A15), plus 10 temporary checks² | COMMIT | `3a01f19` |
| R1.5 | A1 | After Send, redirect to `/room/<n>?sent=<id>` and show "Request sent" with the status. Covers A1 only, with no JavaScript and no new routes. | 4 passed | COMMIT, plus 2 "Should fix" items (see section 5) | `d297fc3` |
| R1.5 fix | A1 | No new plan: fixes the reviewer's 2 items. | 5 passed | COMMIT | `4cab525` |
| R2.1 | A4, A19 | Two static lines in `room.html`: the hint directly under the note box (linked with `aria-describedby`) and the privacy line just before Send. No change to `app.py`. | 7 passed | COMMIT | `278e55d` |
| R2.2 | A5 | From the R1/R2 plan (test-only step, no separate architect run). | 8 passed | COMMIT (optional: fix a docstring, done in R5) | `abb50c3` |
| R5 | A13, A14 | Test-only step, no architect run. | 10 passed | COMMIT | `00b3b96` |
| R3.1 | A9, A10, A18 | Step 1 of the R3/R4 plan. Staff key gate for `/reception`, with no-store and no-referrer headers. | 13 passed | COMMIT¹ | `126701a` |
| R3.2 | A6, A7 | From the R3/R4 plan. Open requests newest first, with note and age ("just now" under a minute). | 16 passed | COMMIT¹ | `128dd36` |
| R3.3 | A8 | From the R3/R4 plan. Reception list refreshes every 3 s without a page reload. | 17/17 passed (new A8 test) | COMMIT | `7d2e2a2` |
| R4.1 | A11 | From the R3/R4 plan, re-planned (see notes). `POST /reception?key=...` with a hidden request ID. The form has no `action`, so the key never appears in the HTML. Redirect (303) back to the list. Keep the row for A12. | 18 passed | COMMIT | `ed5989f` |
| R4.2 | A12 | From the R3/R4 plan, re-planned (see notes). `static/room.js` polls the guest's own page every 3 s, copies only the status text, and stops at Done. No new endpoint. | 19 passed | COMMIT | `f5eb7ac` |
| R6 | A16, A17 | Two CSS fixes (below), then a check of the real rendering by hand. | 21 passed; A1–A19 each have exactly one test | COMMIT | `9babcb8` |

¹ Our notes say that this step was built from the plan, tested, reviewed, and committed under the "commit only if COMMIT" rule. They don't record the details of the review.

² The 10 temporary checks in R1.4 covered:
- a bad type ("Pizza")
- a 201-character note
- extra name, phone and email fields
- SQL typed into the note, which was stored as plain text

The R6 CSS fixes:

- the note box can only be resized vertically
- the request-type grid can't grow wider than the screen

Notes on the log:

- We wrote and committed R5 before R3, so it sits between R2.2 and R3.1 in `git log`.
- The R3/R4 plan was made on Abed's computer, so its text wasn't available in the session where we built R4. For R4.1 and R4.2 we asked the architect to plan R4 again.

## 5. What we fixed thanks to the agents

**Privacy text vs. what is stored (R2).** When it reviewed the spec, the reviewer returned a "Must fix": R2 promised that only the room number, request type, note and time are stored, but each request also has a status (Waiting/Done) and an ID. We fixed R2 before the first spec commit (`b225494`), and a second review said COMMIT. That is why `git log` only shows the corrected text: "Internally each request also has a status (Waiting or Done) and an ID; nothing else is stored." The guest-facing privacy line stayed the same, and the A5 test checks that the database has exactly these columns.

**500 error on a huge "sent" ID (R1.5).**
- The problem: the R1.5 review found that `/room/12?sent=99999999999999999999` crashed the page with a 500, because SQLite can't store integers that large.
- The fix (`4cab525`): any `sent` ID outside 1 to 2⁶³−1 is now ignored. `test_sent_id_out_of_range_is_ignored` checks this.

**Weak A1 test (R1.5).**
- The problem: the reviewer noticed the A1 test checked that "Towels" appeared anywhere on the page. It always does, because Towels is one of the buttons, so the test would pass even if the confirmation was broken.
- The fix (`4cab525`): the test now looks inside the confirmation box for "Request sent", the type and the status "Waiting".

**Missing A13/A14 tests (R5).**
- The problem: we noticed the gap in the coverage summary after R2.2. Invalid types and the 200-character note limit were already enforced in `app.py` (R1.4's temporary checks tried them), but no committed test covered A13 or A14.
- The fix (`00b3b96`): the tester added `test_A13_...`, covering "Pizza", an empty type and a missing type. It also added `test_A14_...`, covering 201 characters rejected with the exact message and 200 accepted. The reviewer passed both, and its optional note led us to fix the `test_privacy.py` docstring in the same commit.

**Staff key must be set (A18).**
- The problem: the spec didn't say what happens when `STAFF_KEY` is missing on the server. After `b225494`, the reviewer suggested blocking `/reception` in that case. It also suggested dropping `SECRET_KEY` from `CLAUDE.md`, since there are no sessions.
- The fix (`3771984`): we added A18, which says that with no key on the server, `/reception` refuses everyone, even with `?key=anything`. We also removed `SECRET_KEY`.
- The code (`126701a`): `staff_key_ok()` refuses an unset or empty key, and `test_A18_...` checks both cases.

**Personal data in the note and room spam (R1/R2 plan).** The architect raised two risks, and we handled both in `74a4ab5`:
- **Guests typing personal data into the note:** we added the hint "Please don't write your name or phone number." under the note box as A19.
- **Room spam through guessable room URLs:** we accepted the risk for now and recorded it in a "Known risks" section of the spec.

**Staff key in the URL (R3/R4 plan).** The architect flagged that the key in `/reception?key=...` could leak through caches or the Referer header. The reception pages therefore send `Cache-Control: no-store` and `Referrer-Policy: no-referrer`. The A6 test checks `no-store`, and the A8 test checks both headers.

**Phone layout (R6).** The architect checked the CSS at 375px and found two ways the guest page could scroll sideways:
- The note box could be dragged wider than the screen. It is now `resize: vertical`.
- A long label could push the two-column type grid past the screen edge. It now uses `minmax(0, 1fr)`.

We then checked both pages by hand in headless Edge, at exactly 375px wide and at 1366px. Even a 200-character note with no spaces wrapped, and nothing scrolled sideways.

**Problems we hit ourselves:**
- **Port 5060 blocked by Chrome.** We first ran Flask on port 5060, and Chrome refused to open it because it treats that port as unsafe. We moved to port 8000 and wrote that into `CLAUDE.md` (`3a01f19`).
- **Word temp file in the repo.** A Word lock file, `docs/~$pitch.md`, from editing the pitch got committed with M1. We removed it and added `~$*` to `.gitignore` (`980c318`).
- **Login expiry.** Our Claude Code login expired in the middle of step R1.5 (9 December 2026). The first `/login` attempt was interrupted; we logged in again and carried on with the same step.

## 6. M3: redesign, QR cards and user pilot

**Redesign with a new home page (R7, A20).**
- We asked for a new design: a header on every page, a home page at `/`, a clearer guest page, a success card with a status pill, and reception cards. We asked to limit it to HTML and CSS, plus one small route for the home page. After the rebase (below) it also needed a two-line change in `static/room.js`, so the status pill turns green at Done.
- As `CLAUDE.md` requires, the architect planned it first. Its plan pointed out that a home page is not in the spec, so we added it as **R7** with acceptance criterion **A20**, and the tester's `test_A20_home_page_explains_and_links_room_12` checks it.
- The tester ran the suite, and the reviewer gave COMMIT.

**Rebase instead of force-push.**
- The first push was rejected: Louay had pushed 6 new commits in the meantime (`ed5989f`, `f5eb7ac`, `9babcb8`, `0b0ae17`, `3c564c1`, `be86724`), including the Done button (R4) and the layout tests (R6).
- We did not force-push, which would have deleted Louay's work. We rebased the redesign onto those commits and fixed the conflicts in the templates and CSS. The Done button from R4 became a big green button in the new design, and Louay's tests stayed unchanged.
- Because the merged code was different from what the reviewer had approved, we ran the tester and the reviewer again. The tester reported 22 passed with A1 to A20 each covered, and the reviewer gave COMMIT again. Only then did we push (`63c6c3c`).

**Printable QR cards (`docs/qr_cards.html`).**
- A print page with QR cards for rooms 1 to 10, two cards per row on A4. Each code opens `https://abed12.pythonanywhere.com/room/<n>`. It is a static file in `docs/` and is not part of the Flask app.
- The QR codes are drawn in the browser by a small library from cdnjs.cloudflare.com, so nothing was added to `requirements.txt`.
- Integrity hash check: the script tag has an SRI `sha512` hash. We checked that the hash matches both the downloaded library file and the hash that cdnjs publishes for that version, so the browser refuses a changed file.
- We made this page after the pilot (below), for real hotel rooms. We tested it by scanning the card for room 2 with a phone.
- The reviewer gave COMMIT (`3759d05`).

**User pilot (19 December 2026).**
- 10 people outside the class (family members and relatives) used RoomCall as guests in rooms 101 to 110. Each person got their own room link by WhatsApp, one link per person; the pilot did not use the QR cards.
- They sent 15 requests from those 10 rooms, and reception marked all 15 Done.
- The database holds 17 requests from 11 rooms in total. The other 2 came from room 12 on 13 December; they were our own team tests, not pilot users.
- Feedback: everything worked, and they called the new design "good".

## 7. v2

**What we built with the agents** (branch `v2`, merged into `main`; requirements R8–R11 and criteria A21–A39 in `SPEC.md`):
- **R8, In progress:** reception moves a request from Waiting to In progress to Done, and the guest sees a status colour for each one. This needed a new database schema with a migration at startup.
- **R9, rating:** once a request is Done, the guest can rate it from 1 to 5 stars, one time.
- **R10, room codes:** each room link now carries a secret code derived from `ROOM_SECRET`. A link without the right code shows "Please scan the QR card in your room". Staff print the cards from the new manager QR page, `/manager/qr`, which replaced `docs/qr_cards.html`.
- **R11, stats dashboard:** `/manager` shows today's numbers: total requests, requests per type, the most requested type, the average time to Done and the average rating.

**How the agents helped:**
- **architect:** planned all of v2 in steps of about 30 minutes. The plan, with our decisions and progress, is in `docs/v2-plan.md`.
- **tester:** wrote one test per acceptance criterion. All 75 tests pass on `main`.
- **reviewer:**
  - It gave FIX FIRST on R8.1 (schema and migration). We fixed the problems before committing.
  - In R9.2 it found a polling bug before we committed. After a rejected rating, `room.js` kept polling the rating URL and got 405 forever. It now polls the room page from `data-poll-url`.
  - In R10.3 it found that the rating route didn't check the room code, and that a rejected rating showed a request's type, status and rating. We fixed both in R10.4.

**Pilot links stopped working, by design.** After R10, the v1 pilot links (such as `/room/101`, sent by WhatsApp) and the old printed cards don't include a code, so they show the scan message. This was planned (decision 3 in `docs/v2-plan.md`). The pilot was over, and its data was kept. We printed new cards from `/manager/qr`.

**Deploying to PythonAnywhere:**
- We made a backup of the database before deploying.
- At deploy time the live database held 27 requests: the 17 pilot requests from section 6, plus 10 we added afterwards for demos and our own testing.
- `SELECT count(*) FROM requests` returned 27 both before and after the migration, and `user_version` was 2.
