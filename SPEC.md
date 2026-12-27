# RoomCall — Specification

RoomCall lets hotel guests send simple requests (towels, cleaning, etc.) from their room by scanning a QR code, and lets reception see and close those requests on one screen.

## Requirements

**R1 — Guest request page**
Each room has its own page at `/room/<number>?code=<room code>`, opened from the QR card in the room (see R10). The guest picks exactly one request type (Towels, Cleaning, Maintenance, Water, Other), can add an optional note (max 200 characters), then taps **Send**.

**R2 — Consent and privacy**
The guest page shows one line explaining that only the room number, request type, note, status, time sent, time done and rating are stored. The status is Waiting, In progress or Done; internally each request also has an ID; nothing else is stored. No names, phone numbers or email addresses are ever stored. Under the note box the page shows the hint "Please don't write your name or phone number."

**R3 — Reception screen**
`/reception` shows all open requests (Waiting or In progress), newest first, each with room number, type, note and how long ago it was sent. It refreshes automatically every 3 seconds. It is protected by a staff key read from the environment variable `STAFF_KEY`; the key is never hard-coded.

**R4 — Mark done**
Reception taps **Done** on an In progress request; the request leaves the open list and the guest's page shows its status as **Done**.

**R5 — Validation**
Unknown request types, an empty type, notes over 200 characters and invalid room numbers are rejected with a clear message. A valid room number is a whole number from 1 to 9999.

**R6 — Works on phone and laptop**
All pages are responsive and usable on a 375px-wide phone screen.

**R7 — Home page**
`/` is a public landing page: the title, a one-line explanation, three short steps (Scan the QR code in your room → Choose what you need → Reception brings it), the text "Scan the QR card in your room to start", and a short privacy note. It shows no staff key, no link to `/reception` and no link to any room page (`/room/...`), so the home page does not lead visitors to a real room's request page (see Known risks).

**R8 — In progress status**
Requests go Waiting → In progress → Done. On `/reception`, a Waiting request has a **Start** button and an In progress request has a **Done** button. The guest page shows the current status, with a color for each: Waiting amber, In progress blue, Done green.

**R9 — Rating**
After a request is Done, the guest page asks "How was the service?" with 1 to 5 stars. Each request can be rated once; the rating (a whole number from 1 to 5) is stored with the request. No comments and no names.

**R10 — Secret room code**
Each room link includes a secret code: `/room/12?code=...`. The code is derived from the room number and a secret read from the environment variable `ROOM_SECRET`; the secret is never hard-coded or stored in Git. The room number is checked first (R5) and the code second. Without the right code, or if `ROOM_SECRET` is not set, the room page explains that the guest must scan the QR card in their room, and no request or rating can be sent. QR cards are printed from a manager page that needs the staff key, not from `docs/qr_cards.html`: `/manager/qr?key=...&from=<first room>&to=<last room>` shows one card per room in that range. Without `from` and `to` it shows rooms 1 to 10. Both must be valid room numbers (1 to 9999), `from` must not be greater than `to`, and one page shows at most 50 cards; otherwise the page shows a clear message and no cards. If `ROOM_SECRET` is not set, the page shows a clear message and no cards. If `STAFF_KEY` is not set, access is refused, as for `/reception`.

**R11 — Manager dashboard**
`/manager?key=...` (protected by the same staff key as `/reception`) shows, for requests sent today: the number of requests, the most requested type, the count per type, the average time from sent to Done, and the average rating. All numbers are calculated from the requests table. "Today" is the current date in the hotel's timezone, read from the non-secret environment variable `HOTEL_TZ` (default `UTC`), and the page shows which timezone it uses. If several types tie for most requested, all of them are shown, in the order Towels, Cleaning, Maintenance, Water, Other. The count per type is shown in that same order. The average time is rounded down to whole minutes (e.g. "5 min"), and under one minute it is shown as "<1 min"; the average rating is shown with one decimal (e.g. "4.0").

## Acceptance criteria

**A1 (R1)** Given I open `/room/12` with the right code (see R10), When I tap "Towels" and Send, Then I see "Request sent" and its status "Waiting".

**A2 (R1)** Given I open `/room/12` with the right code (see R10), When I choose "Other", type the note "Extra pillow please" and tap Send, Then the request is saved for room 12 with type "Other" and that note.

**A3 (R1)** Given I am on `/room/12` with the right code (see R10), When I look at the request options, Then I see exactly the five types Towels, Cleaning, Maintenance, Water and Other, and I can select only one at a time.

**A4 (R2)** Given I open `/room/12` with the right code (see R10), When the page loads, Then I see one line stating that only the room number, request type, note, status, time sent, time done and rating are stored.

**A5 (R2)** Given a guest sends a request for room 12 with the right code, and the submission also contains extra fields such as `name`, `phone` or `email`, When the request is saved, Then the stored record contains only room number, type, note, status, time sent, time done, rating and an internal ID, and none of the extra fields.

**A6 (R3)** Given room 12 sent "Towels", When reception opens `/reception` with the right key, Then it shows "Room 12 – Towels" within 3 seconds.

**A7 (R3)** Given room 12 sent "Water" and then room 30 sent "Cleaning", When reception views `/reception`, Then "Room 30 – Cleaning" is listed above "Room 12 – Water", and each shows its note and how long ago it was sent (e.g. "1 min ago").

**A8 (R3)** Given `/reception` is open, When a guest sends a new request, Then it appears on the reception screen within 3 seconds without reloading the page.

**A9 (R3)** Given `STAFF_KEY` is set on the server, When someone opens `/reception` with no key or a wrong key, Then access is denied and no requests are shown.

**A10 (R3)** Given the source code of the project, When it is searched for the staff key value, Then the key is not found; it is only read from the `STAFF_KEY` environment variable.

**A11 (R4)** Given room 12's "Towels" request is In progress on `/reception`, When reception taps "Done", Then the request disappears from the open list.

**A12 (R4)** Given room 12's request was marked done, When the guest looks at `/room/12` with the right code (see R10), Then the status shows "Done" (within 3 seconds, without the guest having to resend).

**A13 (R5)** Given I submit a request for room 12 with the right code (see R10) with type "Pizza" or with no type, When it is sent, Then it is rejected with a clear message (e.g. "Please choose a valid request type") and nothing is saved.

**A14 (R5)** Given I am on `/room/12` with the right code (see R10), When I submit a note of 201 characters, Then it is rejected with the message "Note must be 200 characters or fewer" and nothing is saved.

**A15 (R5)** Given I open `/room/abc`, `/room/0`, `/room/-5` or `/room/10000`, with or without a code, When the page loads or a request is sent, Then I see a clear message such as "Invalid room number" and no request can be saved.

**A16 (R6)** Given a 375px-wide phone screen, When I open `/room/12` with the right code (see R10), Then all request buttons, the note field and Send are visible and tappable without horizontal scrolling.

**A17 (R6)** Given a 375px-wide phone screen and a laptop screen, When reception opens `/reception`, Then the list of requests and the Done buttons are readable and usable on both without horizontal scrolling.

**A18 (R3)** Given `STAFF_KEY` is not set on the server, When anyone opens `/reception`, with or without a key (e.g. `/reception?key=anything`), Then access is refused and no requests are shown.

**A19 (R2)** Given I open `/room/12` with the right code (see R10), When the page loads, Then I see the hint "Please don't write your name or phone number." directly under the note box.

**A20 (R7)** Given I open `/`, When the page loads, Then I see the title "RoomCall", the three steps and the text "Scan the QR card in your room to start", and the page contains no link to `/reception`, no link to any `/room/...` page and no staff key.

**A21 (R8)** Given room 12's "Towels" request is Waiting, When reception opens `/reception`, Then it shows a "Start" button and no "Done" button for that request.

**A22 (R8)** Given room 12's "Towels" request is Waiting on `/reception`, When reception taps "Start", Then the request stays in the open list with status "In progress", and shows a "Done" button instead of "Start".

**A23 (R8)** Given a request is Waiting, When someone tries to mark it Done directly (without Start), Then it is rejected and the status stays "Waiting"; and Given a request is Done, When someone tries to Start it, Then it is rejected and the status stays "Done".

**A24 (R8)** Given I sent a request from room 12, When reception taps "Start", Then my page shows the status "In progress" within 3 seconds without reloading.

**A25 (R8)** Given I am on room 12's page after sending a request, When its status is Waiting, In progress or Done, Then the status is shown in amber, blue or green respectively.

**A26 (R9)** Given my request from room 12 is Waiting or In progress, When I look at my page, Then no rating is offered; and When reception marks it Done, Then within 3 seconds my page asks "How was the service?" with 5 stars.

**A27 (R9)** Given my request is Done and not yet rated, When I tap the 4th star, Then the rating 4 is stored with that request and the page thanks me and no longer offers stars.

**A28 (R9)** Given a request has already been rated, When another rating is sent for it, Then it is rejected and the first rating is kept.

**A29 (R9)** Given a request, When a rating of 0, 6, "abc" is sent, or a rating is sent for a request that is not Done, Then it is rejected and nothing is stored; When a rating is sent without the right code for that request's room, Then it is rejected and nothing is stored; and When a rating submission also contains a comment or name field, Then only the number is stored.

**A30 (R10)** Given `ROOM_SECRET` is set, When I open `/room/12` with the code for room 12, Then I see the request form and can send a request.

**A31 (R10)** Given `ROOM_SECRET` is set, When I open `/room/12` with no code, a wrong code, or the code for room 13, Then I see a message that I must scan the QR card in my room, no request form is shown, and a request sent directly to the server for room 12 without the right code is rejected and nothing is saved.

**A32 (R10)** Given `ROOM_SECRET` is not set on the server, When anyone opens any room page, with or without a code, Then no request can be sent.

**A33 (R10)** Given the source code and Git history of the project, When they are searched for the `ROOM_SECRET` value, Then it is not found; it is only read from the environment variable, and no room code is stored in the database.

**A34 (R10)** Given `STAFF_KEY` and `ROOM_SECRET` are set, When staff open `/manager/qr?key=<right key>`, Then they see printable QR cards for rooms 1 to 10, each linking to `/room/<n>?code=<code for n>`; When they open it with `&from=101&to=110`, Then they see cards for rooms 101 to 110 only; When `from` or `to` is not a room number from 1 to 9999, `from` is greater than `to`, or the range has more than 50 rooms, Then a clear message is shown and no cards; When `ROOM_SECRET` is not set, Then a clear message is shown and no cards; and When it is opened with no key or a wrong key, or `STAFF_KEY` is not set, Then access is denied and no codes are shown.

**A35 (R10)** Given the project repository, When it is searched, Then `docs/qr_cards.html` no longer exists and no file in Git contains a valid room code.

**A36 (R11)** Given `STAFF_KEY` is set, When someone opens `/manager` with no key or a wrong key, or `STAFF_KEY` is not set, Then access is denied and no numbers are shown.

**A37 (R11)** Given today rooms sent 3 "Towels", 1 "Water" and 1 "Cleaning", and yesterday 2 "Water", When staff open `/manager` with the right key, Then it shows 5 requests, most requested type "Towels", and the counts Towels 3, Cleaning 1, Maintenance 0, Water 1, Other 0, in that order.

**A38 (R11)** Given today two requests were marked Done 4 and 6 minutes after they were sent, and one other request is still open, When staff open `/manager`, Then the average time from sent to Done shows 5 min.

**A39 (R11)** Given today's Done requests were rated 5, 4 and 3 and one is not rated, When staff open `/manager`, Then the average rating shows 4.0; and Given there are no requests today, Then the page shows 0 requests and "—" for the most requested type and both averages, without an error. The average rating has one decimal, with halves rounded up (4.25 shows 4.3).

## Known risks

- **Room spam:** reduced by R10. Room links now need a secret code, so guessing `/room/12` no longer works. Remaining risk: anyone who photographs or copies a room's QR card can still send requests for that room. Changing `ROOM_SECRET` invalidates all cards at once, so every room's card must then be reprinted from `/manager/qr`.

## Out of scope

- User accounts or guest logins
- Payments
- Chat between guest and reception
- Multiple hotels
- Notifications (push, SMS, email)
