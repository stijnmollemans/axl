# Intents

One folder per change that is larger than a fix, named `NNNN-short-title`. It holds up to three
files, written in this order. How they fit in the way of working: [docs/sdlc.md](../sdlc.md).

| File | Says | Sections |
| --- | --- | --- |
| `intent.md` | What is wanted and why, in the words of the person who wants it | Problem, Outcome, Who and what it touches, Constraints, Open questions |
| `spec.md` | What will be true afterwards, exactly, and what stays out | free, but every statement can be tested |
| `plan.md` | How it gets built and how we know it works | Files, Steps, Risks, Proof |

An intent starts with two lines: `Author:` and `Status:`. The status is `draft`, `accepted`,
`built` or `dropped`. `python sdlc/check.py` checks the names, the status and the sections.

To start one, copy this:

```markdown
# Short title

Author: who wants it (and who wrote it down)
Status: draft

## Problem
What goes wrong today, for whom, with one concrete example.

## Outcome
What is different when this is done, in one or two sentences.

## Who and what it touches
Users, files, the wire format (yes or no), the C core (yes or no), the site.

## Constraints
What must not change. Limits on size, time, dependencies.

## Open questions
What nobody has decided yet.
```

| Nr | Intent | Status |
| --- | --- | --- |
| 0001 | [A clear error when the two ends use different security modes](0001-mode-mismatch-hint/intent.md) | built |
| 0002 | [An app and an installer](0002-app-and-installer/intent.md) | built |
| 0003 | [Measure the primer on other models than Claude](0003-other-models/intent.md) | built |
| 0004 | [Ten complex cases, and a longer primer that was tried](0004-complex-cases-and-primer/intent.md) | built |
| 0005 | [Office work: invoices, follow-up over sessions, a door for the browser](0005-office-work/intent.md) | built |
| 0006 | [Paid means the bank says so](0006-paid-by-the-bank/intent.md) | built |
| 0007 | [A till ticket that proves itself](0007-signed-till-ticket/intent.md) | built |
| 0008 | [The person decides, the device enforces: Volmandaat 1.0](0008-the-person-decides/intent.md) | built |
| 0009 | [More models get it right](0009-more-models-get-it-right/intent.md) | built |
| 0010 | [A budget per period, and rules that ask for several signatures](0010-budget-per-period-and-several-signatures/intent.md) | built |
| 0011 | [The encrypted channel over a WebSocket](0011-websocket/intent.md) | built |
| 0012 | [An app that is pleasant to look at and easy to oversee](0012-clear-app/intent.md) | built |
| 0014 | [Good practices for an open project, and a higher Scorecard](0014-good-practices/intent.md) | built |
| 0015 | [A time clock that worker and employer can both prove](0015-time-clock/intent.md) | built |
| 0016 | [AXL becomes Volmandaat](0016-volmandaat/intent.md) | built |
| 0018 | [An office that works with its own files](0018-own-office/intent.md) | built |
| 0019 | [Approve on your telephone, and a first try at the bank](0019-approve-on-the-phone/intent.md) | bank part built; telephone switched off |
