# A time clock that worker and employer can both prove

Nederlands: [klok.md](klok.md). Français : [pointeuse.md](pointeuse.md). Specification:
[SPEC §5.10 and §5.12](../SPEC.md) (signatures of a person, receipts). Why and how it was built:
[intents/0015-time-clock](intents/0015-time-clock/intent.md). Volmandaat is experimental and its audits are
internal and AI-assisted. Use at your own risk: [DISCLAIMER.md](../DISCLAIMER.md).

Ann clocks in at 08:55. Her phone signs that, the clock signs what it registered, and both keep the
result. When there is a dispute about hours a year later, she and her employer hold the same signed
registrations. Anyone who has the clock's public key can check them.

| Who | With this clock |
| --- | --- |
| The worker | keeps every punch in under 700 bytes, with both signatures, and can recount the month's sheet |
| The employer | can show that the worker signed each punch and each change, and which manager agreed |
| The payroll office | gets minutes per person per day, signed, and sees no time of day |
| An inspector | checks one person's hours without seeing those of the others |

## Try it

```sh
pip install "https://github.com/stijnmollemans/volmandaat/archive/refs/heads/main.zip#subdirectory=python"
python -m volmandaat clock demo
```

```
Ann's phone signs each punch, the clock signs what it registered, and she keeps both:
  2026-12-21 08:55  clocked in
  2026-12-21 12:30  break
  2026-12-21 13:00  back
  2026-12-21 17:05  clocked out
  685 bytes per punch, checked with the clock's public key and nothing else

The employer, who holds the clock's key, moves her start by a quarter of an hour: refused
  (what Ann signed belongs to another moment)

She forgot to clock out on Tuesday. On Wednesday she signs the hours as they were, and the manager agrees:
  2026-12-22 08:58  clocked in
  2026-12-23 08:50  asks for 2026-12-22: 08:58-12:30, 13:00-17:00 ("forgot to clock out")
  2026-12-23 08:50  request 6 accepted

Payroll gets minutes per day, and no hour of the day:
HOURS 2026-12  BE0123456749 C1  (2027-01-04 09:00)
  17               total 15:12   21: 7:40  22: 7:32
```

Everything in the demo runs on your own computer. To check a registration or a sheet you were given:
`python -m volmandaat clock check <signed form> --key <the clock's key>`.

## How it works

1. **Two signatures on each punch.** The worker's key signs the punch and the registration before it.
   The clock checks that and signs its answer. The employer owns the clock and its key, but cannot
   sign for the worker.
2. **Nothing disappears from the middle.** Each registration names the one before it, and the worker
   signed that name. Leave out a Tuesday and number the rest again, and the check stops there.
3. **A forgotten punch takes two people.** The worker signs the hours as they were, with a reason. A
   manager signs yes or no. The punches stay in the book, and so does a request that nobody answered.
   Nobody decides on their own hours. An assistant can write the request, and the worker then signs it
   [on their own screen](person.md).
4. **The sheet for payroll** holds the days that are over, with the minutes of each. It says which days
   are not complete and which wait for an answer. `sheet_changes` compares two sheets of a month and lists
   what changed after the wages were paid.
5. **Things to look at.** The clock points out less than 11 hours between two days, more than 6 hours
   without a pause of 15 minutes, and a shift without an end. A person judges, because the law has
   exceptions.

Hours belong to the day on which the shift began, in Belgian time, also in the nights when the clocks
change. Breaks are not counted. A shift that runs for more than 14 hours counts as forgotten and stays
open until it is put right.

## Who may do what

Each family of tools is a right of its own (SPEC §5.2), signed by the owner and checked by the clock.

| Tools | For | What they do |
| --- | --- | --- |
| `clock.punch`, `clock.ask`, `clock.mine`, `clock.sheet` | the worker | punch, ask for a change, fetch one's own registrations and one's own month |
| `clock.punch` alone | a terminal at the door | passes on punches that the workers signed |
| `staff.now`, `staff.asked`, `staff.decide` | the manager | see who is at work, read the requests, decide with a signature |
| `pay.sheet` | the payroll office | fetch the minutes per day of a month |
| `view.staff`, `view.book`, `view.flags` | an inspector, for as long as the right runs | read registrations, one person at a time |

In the tested week twelve people punch 287 times on one terminal. Payroll fetches the week in one
message, 1,418 bytes to and from the clock.

## In your own program

```python
from volmandaat.clock import Clock, Mine, add_clock_tools, signed, verify_series, verify_sheet

clock = Clock("BE0123456749", "C1-2027", key=device.public, staff={"17": ann.public},
              managers=[boss.public], path="clock.book")
add_clock_tools(host, clock)

mine = Mine(ann, clock_key, path="my-hours")          # on Ann's phone
args = mine.punch("in")                               # send with clock.punch and meta.rcpt
mine.take(reply["res"], reply["meta"]["rcpt"])        # checks the answer and keeps it

args = signed(boss, "staff.decide", {"id": "17", "nr": 6, "yes": True}, clock_key)

verify_series(forms, clock_key)                       # hours per day, changes, who decided, what to look at
verify_sheet(sheet, clock_key, forms)                 # does the sheet say what these registrations come to?
```

## The rules in Belgium

Read on 22 December 2026. Check the current state before you rely on it.

- **Part-time work, in force.** Deviations from the schedule go in a document, or in a time registration
  system that holds, per worker, the start and end of the work and of the breaks per day. It is kept for
  five years, and the worker and the inspection can consult it.
- **Everyone, not in force yet.** A preliminary draft law asks for an objective and reliable registration
  of working time, planned for 1 January 2027 with a transition until 31 March 2027. The National Labour
  Council was divided on 30 September 2026 (advice no. 2.499), and by 9 December no bill had been filed
  in the Chamber. A payroll office wrote on 26 November that the date is probably not feasible.
- **Rest.** Eleven hours in a row between two working days, and a pause after six hours (Labour Act of
  16 March 1971, articles 38ter and 38quater). Both have exceptions.

This module has not been assessed against either set of rules by a lawyer or an inspection service.

## What others have

Read on 22 December 2026, from public pages.

| Product | What it does | What its pages do not describe |
| --- | --- | --- |
| Beebole, Protime, Odoo, Shiftbase, TimeChimp, Kelio, Clockify (one comparison for Belgium) | planning, leave, reports, payroll links, approval, some with a change log. Ahead as finished products | a signature or a proof that the worker keeps |
| Clockify, ClockIt and Timeero for AI assistants (MCP) | an assistant reads hours, and in some of them changes or approves them. Ahead in reach | a signature of the worker or manager on one change |
| HashTime | puts a hash of a person's own hours on a blockchain. Ahead in public proof of time | a confirmation by the employer |
| VeriDoc timesheets | puts a hash of the timesheet on a blockchain, with a QR code | the worker's signature on a correction |
| OpenClockWork | a signed chain of registrations, for an audit by HR. Closest to this one, and ahead with a working app | a receipt for the worker, a link to payroll |

We did not find a clock where worker and employer both sign each punch, both sign a correction, and
payroll sees minutes only.

## Limits

- A key is not a person. Whoever holds Ann's phone can punch with it. There is no place, photo or
  fingerprint in the registration, on purpose.
- The employer can still refuse to register a punch, cut off the end of a series, or leave out a decision
  that the phone has not fetched yet. The worker's own copy shows the last registrations that are missing.
- A signature allows some minutes: a punch can be moved ten minutes back or five on by whoever holds the
  clock's key. The worker's copy then shows two registrations under one number.
- A phone has to know its last registration before it can sign the next. If an answer got lost, it first
  asks for it with `clock.mine`.
- Whether the deciding key belongs to a manager is for the reader to know: `verify_series` returns it.
- At most 150 staff numbers on one clock, those who left and second phones included. Start a new book
  under a new clock name each year. An old book can then be deleted when its term is over.
- It works with Python on a computer. It was not tried on a real terminal or phone, and it is not in the C
  core. A year of ten people (about 8,800 registrations) takes some seconds to read when the clock starts.
- It is not a payroll program and gives no legal advice. Whether breaks are paid, and what overtime costs,
  is for the work rules and the payroll office.

## Sources

- Part-time work and time registration, Federal Public Service Employment:
  https://werk.belgie.be/nl/themas/arbeidsreglementering/deeltijdse-arbeid/toezicht-op-de-prestaties-van-de-deeltijdse
- Rest periods, same service: https://werk.belgie.be/nl/themas/arbeidsreglementering/arbeidsduur-en-rusttijden/rusttijden
- The plan for 2027: https://checkingoapp.com/be/nl/tijdsregistratie-verplicht-2027 and
  https://pointon.be/nl/blog/verplichte-tijdregistratie-belgie-2027
- Comparison of seven products: https://beebole.com/blog/verplichte-tijdsregistratie-belgie
- For AI assistants: https://clockify.me/help/integrations-and-add-ons/use-clockify-mcp-server-to-connect-to-ai-agent,
  https://get.clockit.io/features/mcp-server and https://timeero.com/post/timeero-mcp-server
- HashTime: https://apps.apple.com/us/app/hashtime/id6756709105
- VeriDoc: https://veridocglobal.com/use-cases/timesheets/
- OpenClockWork: https://github.com/patrickschiller/openclockwork

Volmandaat was conceived by Stijn Mollemans. See [NOTICE](../NOTICE).
