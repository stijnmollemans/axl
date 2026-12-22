# A budget per period, and rules that ask for several signatures

Author: Stijn Mollemans (asked on 2026-12-22 for missing functions; this choice and text by Claude)
Status: built

## Problem

Two things people ask for in the first conversation could not be written down in a right:

- **"500 euro a day."** A budget counted once, for the whole life of a right. Whoever wanted a day
  budget had to issue a new right every morning, or accept that a right of a year holds one amount.
- **"Two of us must sign."** A rule named one approver, with deputies since 1.0. "Two of the three
  partners" or "every technician takes their own lock off" needed a chain of rights with one rule in
  each, and "two of three" could not be said at all.

Both live in the format of a right. After 1.0 that format is fixed, and a verifier refuses a field it
does not know. So this is the last cheap moment.

## Outcome

A budget can start again every day, week, month or number of seconds. A rule can ask for the
signatures of two or more different people out of at most four. A device with the C core gives the
same answer as Python.

## Who and what it touches

- A shop with an assistant that orders, an office that pays, maintenance on a machine.
- The wire format: yes, `bud.per` and `apr.n`. SPEC.md §5.9 and §5.10, Python and the C core.
- The bridge: `issue --per` and `--signatures`. The person's screen needs no change.

## Constraints

- A device from before this refuses such a right. It never reads it as a wider one.
- A clock that is set back within the life of a right opens no period twice.
- The chip keeps its fixed memory: no malloc, no new dependency.

## Open questions

- A budget over several devices together. Each device still counts for itself.
- Local time: a day can start at local midnight, but is an hour off while summer time differs.
