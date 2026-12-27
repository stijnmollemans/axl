# Approve on your telephone, and a first try at the bank

Author: Stijn Mollemans (asked on 2026-12-27, from the list of what was still missing; written down by Claude)
Status: built

The bank part is in use. The telephone is switched off (`READY` in `phone.py`).

## What went wrong

On 2026-12-27, after this was merged, we tried it with the real ntfy.sh. It refuses messages sent by web pages of others,
[since 2026-12-16](https://blog.ntfy.sh/2026/12/16/abuse-cross-site-publishing/) and because of abuse. The computer can send
and the telephone can read, but the telephone cannot answer, so linking stops with an error. Our own copy of the ntfy program
has no such rule, and its documentation, which names the rule, was not read well enough. The rule is theirs to
make and we do not go around it. The telephone needs a service that accepts the page: one of the office's own, or a small one of
the project. That costs somebody an account and upkeep, so Stijn Mollemans decides.

## Problem

The view "My office" exists on one computer. A person who is with a client cannot approve a payment list, so the list
waits or somebody else presses the button. The bank side was never tried with a real bank either, and the app did not
say what it read in a statement, so nobody could compare it with the paper.

## Outcome

A person links one telephone by pointing its camera at the screen. A proposal then shows on that telephone, and an
approval with a fingerprint or a face counts the same as one in the window. For the bank there is a trial file of one
cent and a table of what was read in each statement, with steps to follow in the guide.

## Who and what it touches

- Accounting offices and shops that use the view "My office".
- New: `python/volmandaat/phone.py`, `qr.py`, the page `site/phone`. Changed: `office.py`, `officeview.py`, the app.
- The wire format, the verbs, handshakes, tokens and the C core: no.
- Guides in three languages, the site.

## Constraints

- Off until a person links a telephone. Without one the program sends nothing, as before.
- The page on the computer keeps the rules of SPEC §7.1. Nothing on the internet can open a connection to the computer.
- What stands between the computer and the telephone learns no name, amount or account number.
- An approval needs the telephone's own check of the person each time. The assistant has no tool for any of this.
- No new mandatory dependency.

## Open questions

- The link with one bookkeeping package: the name of the package is still to come.
- Several telephones for one office, and a telephone that sees only some client files.
- A message service of the office's own in place of ntfy.sh.
- The trial at a real bank, and the external security audit: both need somebody outside this repository.
