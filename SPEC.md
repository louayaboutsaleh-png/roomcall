# RoomCall — Specification

RoomCall lets hotel guests send simple requests (towels, cleaning, etc.) from their room by scanning a QR code, and lets reception see and close those requests on one screen.

## Requirements

**R1 — Guest request page**
Each room has its own page at `/room/<number>`, opened from a QR code. The guest picks exactly one request type (Towels, Cleaning, Maintenance, Water, Other), can add an optional note (max 200 characters), then taps **Send**.

**R2 — Consent and privacy**
The guest page shows one line explaining that only the room number, request type, note and time are stored. Internally each request also has a status (Waiting or Done) and an ID; nothing else is stored. No names, phone numbers or email addresses are ever stored. Under the note box the page shows the hint "Please don't write your name or phone number."

**R3 — Reception screen**
`/reception` shows all open requests, newest first, each with room number, type, note and how long ago it was sent. It refreshes automatically every 3 seconds. It is protected by a staff key read from the environment variable `STAFF_KEY`; the key is never hard-coded.

**R4 — Mark done**
Reception taps **Done** on a request; the request leaves the open list and the guest's page shows its status as **Done**.

**R5 — Validation**
Unknown request types, an empty type, notes over 200 characters and invalid room numbers are rejected with a clear message. A valid room number is a whole number from 1 to 9999.

**R6 — Works on phone and laptop**
All pages are responsive and usable on a 375px-wide phone screen.

**R7 — Home page**
`/` is a public landing page: the title, a one-line explanation, three short steps (Scan the QR code in your room → Choose what you need → Reception brings it), the text "Scan the QR card in your room to start", and a short privacy note. It shows no staff key, no link to `/reception` and no link to any room page (`/room/...`), so the home page does not lead visitors to a real room's request page (see Known risks).

## Acceptance criteria

**A1 (R1)** Given I open `/room/12`, When I tap "Towels" and Send, Then I see "Request sent" and its status "Waiting".

**A2 (R1)** Given I open `/room/12`, When I choose "Other", type the note "Extra pillow please" and tap Send, Then the request is saved for room 12 with type "Other" and that note.

**A3 (R1)** Given I am on `/room/12`, When I look at the request options, Then I see exactly the five types Towels, Cleaning, Maintenance, Water and Other, and I can select only one at a time.

**A4 (R2)** Given I open `/room/12`, When the page loads, Then I see one line stating that only the room number, request type, note and time are stored.

**A5 (R2)** Given a guest sends a request whose submission also contains extra fields such as `name`, `phone` or `email`, When the request is saved, Then the stored record contains only room number, type, note, status, time and an internal ID, and none of the extra fields.

**A6 (R3)** Given room 12 sent "Towels", When reception opens `/reception` with the right key, Then it shows "Room 12 – Towels" within 3 seconds.

**A7 (R3)** Given room 12 sent "Water" and then room 30 sent "Cleaning", When reception views `/reception`, Then "Room 30 – Cleaning" is listed above "Room 12 – Water", and each shows its note and how long ago it was sent (e.g. "1 min ago").

**A8 (R3)** Given `/reception` is open, When a guest sends a new request, Then it appears on the reception screen within 3 seconds without reloading the page.

**A9 (R3)** Given `STAFF_KEY` is set on the server, When someone opens `/reception` with no key or a wrong key, Then access is denied and no requests are shown.

**A10 (R3)** Given the source code of the project, When it is searched for the staff key value, Then the key is not found; it is only read from the `STAFF_KEY` environment variable.

**A11 (R4)** Given room 12's "Towels" request is open on `/reception`, When reception taps "Done", Then the request disappears from the open list.

**A12 (R4)** Given room 12's request was marked done, When the guest looks at `/room/12`, Then the status shows "Done" (within 3 seconds, without the guest having to resend).

**A13 (R5)** Given I submit a request for room 12 with type "Pizza" or with no type, When it is sent, Then it is rejected with a clear message (e.g. "Please choose a valid request type") and nothing is saved.

**A14 (R5)** Given I am on `/room/12`, When I submit a note of 201 characters, Then it is rejected with the message "Note must be 200 characters or fewer" and nothing is saved.

**A15 (R5)** Given I open `/room/abc`, `/room/0`, `/room/-5` or `/room/10000`, When the page loads or a request is sent, Then I see a clear message such as "Invalid room number" and no request can be saved.

**A16 (R6)** Given a 375px-wide phone screen, When I open `/room/12`, Then all request buttons, the note field and Send are visible and tappable without horizontal scrolling.

**A17 (R6)** Given a 375px-wide phone screen and a laptop screen, When reception opens `/reception`, Then the list of requests and the Done buttons are readable and usable on both without horizontal scrolling.

**A18 (R3)** Given `STAFF_KEY` is not set on the server, When anyone opens `/reception`, with or without a key (e.g. `/reception?key=anything`), Then access is refused and no requests are shown.

**A19 (R2)** Given I open `/room/12`, When the page loads, Then I see the hint "Please don't write your name or phone number." directly under the note box.

**A20 (R7)** Given I open `/`, When the page loads, Then I see the title "RoomCall", the three steps and the text "Scan the QR card in your room to start", and the page contains no link to `/reception`, no link to any `/room/...` page and no staff key.

## Known risks

- **Room spam:** anyone who knows a room URL (e.g. `/room/12`) can send requests for that room, and room URLs are easy to guess. Accepted for now. Possible later fix: a secret code in each room's QR link.

## Out of scope

- User accounts or guest logins
- Payments
- Chat between guest and reception
- Multiple hotels
- Notifications (push, SMS, email)
