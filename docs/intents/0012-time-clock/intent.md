# A time clock that worker and employer can both prove

Author: Stijn Mollemans (asked on 2026-12-22; written down by Claude)
Status: built

## Problem

Stijn asked to look online for comparable applications, find what they lack, think of practical use
cases, build one, test it, improve it and test again. His office works for Belgian shops.

Shops register hours for the wages. For part-timers a time registration system may already replace the
document with deviations, and a preliminary draft law wants a registration for everyone. In the products
that were read, the employer keeps the registrations and the worker can look at them. When the two
disagree a year later, the worker has a memory and the employer has a file the employer could change.
Assistants now read hours and in some products change or approve them, which makes the question who
agreed to what more frequent. Payroll often receives more than it needs: who came in at what time.

## Outcome

- Each punch carries the worker's signature and the clock's, and the worker keeps it.
- A correction takes the signature of the worker and of a manager. What was punched stays.
- The payroll office gets signed minutes per day, and the worker can recount them.
- An inspector checks one person alone and sees when something was taken out.

## Who and what it touches

- Workers, managers, payroll offices and inspectors of small firms.
- New: `python/axl/clock.py`, the command `axl clock`, one tested scenario, a guide in three languages,
  one card on the site.
- The wire format, verbs, handshakes, tokens and the C core: no. SPEC.md: no.

## Constraints

- The signatures are the approval of SPEC §5.10 and the receipt of §5.12, byte for byte.
- No new mandatory dependency.
- No place, photo or fingerprint, and no names of people in the book.
- No legal advice, and no promise that a coming law accepts this.

## Open questions

- The text of the Belgian law. When it is there, the fields must be compared with it.
- A terminal and a phone app. The module makes the bytes, and nobody has used it at a real door.
- How an inspector learns the clock's key and the managers' keys. Here the firm hands them over.
