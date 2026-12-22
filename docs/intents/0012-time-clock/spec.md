# Spec: a time clock that worker and employer can both prove

From [intent.md](intent.md). Checked against the skills `security-change` and `public-claims`. Nothing
on the wire changes.

## 1. A registration

1. Three kinds: `punch` (in, break, back, out), `ask` (the hours of one day as they were, with a reason)
   and `decide` (yes or no to a request). All carry the firm's VAT number, the clock's name, the staff
   number, the worker's key, who sent the call, the time, a number per worker and `prev`: sixteen bytes
   that name the registration before it with its signatures.
2. `ok` is an approval (SPEC §5.10) of exactly the call that makes the registration: by the worker for a
   punch or a request, by a manager for a decision. It ends 0 to 900 seconds after the registration.
3. The worker also signs `last`, the name of the last registration the worker knows. That is the worker's
   own last one or a decision after it. A request for a day that was decided on meanwhile must name that
   decision or a later registration.
4. The receipt of the clock (SPEC §5.12) must be the one of that same call. The two together are the
   signed form, at most 2,048 bytes.

## 2. The rules, one piece of code for clock, phone and inspector

1. Punches follow each other sensibly. A shift that runs longer than 14 hours was forgotten: it stays open
   and counts no further.
2. A request is for a day that is over, at most 366 days back, and overlaps with no other day. A newer
   request replaces one that waits. Only a key in `managers` decides, and nobody on their own hours.
3. A yes replaces the hours of that day. The punches stay in the book.
4. Hours belong to the day the shift began, in Belgian time. In the hour that comes twice in October the
   second time is written `02:30b`.
5. At most 32 pieces of work and 32 requests per worker per day, 150 staff numbers per clock.

## 3. The sheet

1. Minutes per staff number per day of a month, the days that are not complete and the days that wait for
   an answer. Only days that are over. No time of day and no key of a worker.
2. `verify_sheet(sheet, key, forms)` counts the hours again as they were at the moment of the sheet, and
   compares the entry under this worker's own staff number.

## 4. Rights

`clock.*` for a worker, `clock.punch` for a terminal, `staff.*` for a manager, `pay.*` for payroll,
`view.*` for an inspector. A right on one family gives nothing of another. A worker's tools answer only
for the key that calls.

## 5. The book

One signed form per line, written before the answer. The clock checks its own form as a stranger would
before it writes. A book that does not prove itself stops the clock at that line. Two programs may keep
one book.

## 6. Out of scope

A terminal or phone app, planning, leave, wages, overtime, the C core.
