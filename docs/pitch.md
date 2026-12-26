# RoomCall: Pitch

**Team:** AL · **Members:** Louay Abou Saleh, Abed Kaakour

## 1. The problem

In small hotels, a guest who needs towels, cleaning or a repair has to call reception or walk down to the desk. The phone is often busy, and requests written on paper get forgotten. Once the request is made, the guest has no way of knowing whether anyone received it.

## 2. Who has it

- **Primary: guests** at one small hotel or guesthouse, including foreign tourists who may find a phone call in another language hard.
- **Secondary: reception staff**, who juggle phone calls, walk-ins and paper notes, and lose track of open requests.

## 3. The one core feature

The guest scans the QR code in their room, taps a request (Towels, Cleaning, Maintenance, Water or Other) and can add a short note. The request appears live on the reception screen with the room number. Staff mark it **Done**, and the guest sees the status change.

There are no accounts, no payments and no guest names. We store only the room number, request type, note, status, time sent, time done and rating.

**Example:**
> **Given** a guest in room 101 has scanned the room's QR code
> **When** they tap "Towels"
> **Then** reception sees a new "Towels, Room 101" request with the time, and the guest sees "Received"

## 4. How we will find 10 real users

- **Partner hotel:** _[Hotel name]_ for one week.
- **Setup:** we place QR cards in 5–10 rooms.
- **At check-in:** reception tells guests about the QR card and that they can use it for requests.
- **Consent:** each card has a short notice saying that only the room number, request type, note, status, time sent, time done and rating are stored, and that no names are collected.
- **Target:** 10 or more different guests sending requests, counted from the request log by room and stay dates.
