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

**SPEC.md and CLAUDE.md** (9 December 2026, commit `b225494`). The session where we wrote these was not saved, so we don't have the exact prompt wording.

- **`SPEC.md`:** we asked for the requirements R1–R6, each acceptance criterion in Given/When/Then with its ID (A1…), and an "Out of scope" list.
- **`CLAUDE.md`:** we asked for the project rules for Claude:
  - stack: Flask, SQLite, plain HTML/CSS/JS
  - test naming: `test_A<n>_...`
  - `STAFF_KEY` only from an environment variable
  - privacy rules
  - the architect → tester → reviewer workflow
  - "Build only what SPEC.md asks for"

We later edited both files: we added A18 and A19 and the known risks to the spec, and a "Run locally" note to `CLAUDE.md`. We also removed `SECRET_KEY` from `CLAUDE.md`.

**The build loop** (9 to 13 December 2026). Every step used the same prompt, with only the step name changed:

> Build step R1.5 only. Then run the tester agent, then the reviewer agent, and commit and push only if the verdict is COMMIT. Stop after that and show me the result.

Variants we used:

> Build step R2.1 only (consent line A4 and the hint under the note box A19). Then run the tester agent, then the reviewer agent, and commit and push only if the verdict is COMMIT. Stop after that and show me the result.

> Yes, fix 1 and 2: ignore a "sent" ID that is out of range instead of crashing, and make the A1 test check the confirmation box itself ("Request sent" and "Waiting" inside it). Add a test for the huge ID case. Then run the tester agent, then the reviewer agent, and commit and push only if the verdict is COMMIT.

> Build step R4.1, then run the tester agent and the reviewer agent, and commit and push only if the verdict is COMMIT. Then do the same for step R4.2. Use the architect's earlier R3/R4 plan. Stop after R4.2 and show me the results.

> Build R6: make sure /room/<n> and /reception work on a 375px-wide phone screen and on a laptop, with no horizontal scrolling. Add tests for A16 and A17. Then run the tester agent and check that every acceptance criterion A1 to A19 has exactly one test. Then run the reviewer agent, and commit and push only if the verdict is COMMIT.

## 4. Agent log

The table is built from `git log` and our saved Claude Code sessions.

- **Commit hashes** come from `git log`.
- **Test counts** come from re-running `python -m pytest` at each step's commit (13 December 2026). Every run had 0 failures.
- **"Not saved"** means the session for that step was not kept, so we can't show the agent's output.

Before the build steps, the reviewer checked the first commit (`f36ad5b`, M1 pitch and the agent drafts) and the README team update (`5ea2619`). Both got COMMIT.

| Step | Criteria | What the architect planned | Tester | Reviewer | Commit |
|------|----------|----------------------------|--------|----------|--------|
| R1.1 | (enables all) | Not saved. Project skeleton; SPEC gets the note hint (A19) and known risks. | No tests yet (0) | Not saved | `74a4ab5` |
| R1.2 | (enables A2, A5) | Not saved. SQLite schema with only room, type, note, status, time and ID, plus DB helpers. | No tests yet (0) | Not saved | `a8a414f` |
| R1.3 | A3 | Not saved. Guest page with exactly five request types, one choice at a time. | 1 passed | Not saved | `ae8df06` |
| R1.4 | A2, A15 | Not saved. Save guest requests; reject invalid room numbers. | 3 passed | Not saved | `3a01f19` |
| R1.5 | A1 | After Send, redirect to `/room/<n>?sent=<id>` and show "Request sent" with the status. Covers A1 only, with no JavaScript and no new routes. | 4 passed | COMMIT, plus 2 "Should fix" items (see section 5) | `d297fc3` |
| R1.5 fix | A1 | No new plan: fixes the reviewer's 2 items. | 5 passed | COMMIT | `4cab525` |
| R2.1 | A4, A19 | Two static lines in `room.html`: the hint directly under the note box (linked with `aria-describedby`) and the privacy line just before Send. No change to `app.py`. | 7 passed | COMMIT | `278e55d` |
| R2.2 | A5 | Test-only step, no architect run. | 8 passed | COMMIT (optional: fix a docstring, done in R5) | `abb50c3` |
| R5 | A13, A14 | Test-only step, no architect run. | 10 passed | COMMIT | `00b3b96` |
| R3.1 | A9, A10, A18 | Not saved. Staff key gate for `/reception`. | 13 passed | Not saved | `126701a` |
| R3.2 | A6, A7 | Not saved. Open requests newest first, with note and age. | 16 passed | Not saved | `128dd36` |
| R3.3 | A8 | Not saved. Reception list refreshes every 3 s without a page reload. | 17 passed | Not saved | `7d2e2a2` |
| R4.1 | A11 | `POST /reception?key=...` with a hidden request ID. The form has no `action`, so the key never appears in the HTML. Redirect (303) back to the list. Keep the row for A12. | 18 passed | COMMIT | `ed5989f` |
| R4.2 | A12 | `static/room.js` polls the guest's own page every 3 s, copies only the status text, and stops at Done. No new endpoint. | 19 passed | COMMIT | `f5eb7ac` |
| R6 | A16, A17 | Two CSS fixes (below), then a check of the real rendering by hand. | 21 passed; A1–A19 each have exactly one test | COMMIT | `9babcb8` |

The R6 CSS fixes:

- the note box can only be resized vertically
- the request-type grid can't grow wider than the screen

Notes on the log:

- We wrote and committed R5 before R3, so it sits between R2.2 and R3.1 in `git log`.
- We couldn't find the architect's plan for R3/R4 in our saved sessions. For R4.1 and R4.2 we asked the architect for a fresh R4 plan.

## 5. What we fixed thanks to the agents

**Privacy text vs. what is stored (R2).** Before we committed the spec (`b225494`), our draft of R2 said only the room number, request type, note and time are stored. The app also stores a status (Waiting/Done) and an ID. We added this to R2 before that first commit, so `git log` only shows the corrected text: "Internally each request also has a status (Waiting or Done) and an ID; nothing else is stored." The guest-facing privacy line stayed the same, and the A5 test checks that the database has exactly these columns.

**500 error on a huge "sent" ID (R1.5).**
- The problem: the R1.5 review found that `/room/12?sent=99999999999999999999` crashed the page with a 500, because SQLite can't store integers that large.
- The fix (`4cab525`): any `sent` ID outside 1 to 2⁶³−1 is now ignored. `test_sent_id_out_of_range_is_ignored` checks this.

**Weak A1 test (R1.5).**
- The problem: the reviewer noticed the A1 test checked that "Towels" appeared anywhere on the page. It always does, because Towels is one of the buttons, so the test would pass even if the confirmation was broken.
- The fix (`4cab525`): the test now looks inside the confirmation box for "Request sent", the type and the status "Waiting".

**Missing A13/A14 tests (R5).**
- The problem: invalid types and the 200-character note limit were already enforced in `app.py`, but no test covered them.
- The fix (`00b3b96`): the tester added `test_A13_...`, covering "Pizza", an empty type and a missing type. It also added `test_A14_...`, covering 201 characters rejected with the exact message and 200 accepted. The reviewer passed both, and its optional note led us to fix the `test_privacy.py` docstring in the same commit.

**Staff key must be set (A18).**
- The problem: the spec didn't say what happens when `STAFF_KEY` is missing on the server.
- The fix (`3771984`): we added A18, which says that with no key on the server, `/reception` refuses everyone, even with `?key=anything`. We also dropped an unneeded `SECRET_KEY`, since there are no sessions.
- The code (`126701a`): `staff_key_ok()` refuses an unset or empty key, and `test_A18_...` checks both cases.

**Phone layout (R6).** The architect checked the CSS at 375px and found two ways the guest page could scroll sideways:
- The note box could be dragged wider than the screen. It is now `resize: vertical`.
- A long label could push the two-column type grid past the screen edge. It now uses `minmax(0, 1fr)`.

We then checked both pages by hand in headless Edge, at exactly 375px wide and at 1366px. Even a 200-character note with no spaces wrapped, and nothing scrolled sideways.

**Problems we hit ourselves:**
- **Port 5060 blocked by Chrome.** We first ran Flask on port 5060, and Chrome refused to open it because it treats that port as unsafe. We moved to port 8000 and wrote that into `CLAUDE.md` (`3a01f19`).
- **Word temp file in the repo.** A Word lock file, `docs/~$pitch.md`, from editing the pitch got committed with M1. We removed it and added `~$*` to `.gitignore` (`980c318`).
- **Login expiry.** Our Claude Code login expired in the middle of step R1.5 (9 December 2026). The first `/login` attempt was interrupted; we logged in again and carried on with the same step.
