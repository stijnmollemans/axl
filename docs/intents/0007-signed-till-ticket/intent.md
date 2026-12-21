# A till ticket that proves itself

Author: Stijn Mollemans (asked on 2026-12-21; written down by Claude)
Status: built

## Problem

Stijn asked to turn to cases that other applications do not have yet, to think of a practical
one, work it out and build it. His office does the books of Belgian shops.

A shop's till ticket is the paper that everything else leans on: the shop's daily takings, the
customer's guarantee, an employee's expense claim, the bookkeeper's entry. Three things go wrong
with it today:

- **Anyone can make one.** A picture of a ticket is all an expense claim asks for, and a model
  draws one in seconds. In a survey of May 2026 about four in ten employees in the United States
  said they had used AI to make a false receipt.
- **The signature on it helps nobody.** A Belgian till that replaces the daybook of receipts
  prints the last eight characters of a digital signature on each ticket and on the daily report
  (Royal Decree no. 1, article 14). Eight characters prove nothing to the customer, the employer
  or the bookkeeper: only the till's maker can check them.
- **A digital ticket costs the customer an address.** The shop mails it, or keeps it on a
  platform where the customer signs in. The bookkeeper types the day's totals over from a report.

## Outcome

A till that speaks AXL signs every ticket and every daily report with the signed receipt AXL
already has. The customer's phone or assistant takes the signed ticket from the till's screen in
one step, without an account or an address. Anyone who knows the shop's key checks it offline:
an employer's expense desk refuses a made-up, altered or twice-claimed ticket, and the
bookkeeper's assistant reads the daily report under a right that lets it read and nothing else.

## Who and what it touches

- Shops and their till makers, bookkeepers, employers who repay expenses, customers.
- New: `python/axl/till.py`, the command `axl ticket`, one tested scenario, a guide in three
  languages.
- `ToolHost.add_tool` gets one optional argument, so a tool can keep the receipt of its own run.
- The wire format: no. Verbs, handshakes, tokens: no. The C core: no. SPEC.md: two notes in
  §5.12, about a device that keeps the receipts it gave and about checking a receipt against
  the call.

## Constraints

- No new signed statement: a ticket is signed with the receipt of SPEC §5.12, byte for byte.
- No new mandatory dependency. Money is counted in whole cents.
- The module is not a registered cash system (GKS) and gives no tax advice. Which signature a
  till must carry by law is for its maker and the tax administration.
- The customer gives nothing: no key, no address, no account.

## Open questions

- How a verifier learns a shop's key. Here the office keeps a list. A public place for till keys
  (the shop's own site, a trade federation) does not exist.
- A ticket checked offline cannot show a refund made later. The till answers that question to
  whoever holds a right to ask; an open register of refunds would cost the customer privacy.
- A code on the screen that a phone can scan is drawn by the till's own software; this module
  makes the bytes, not the picture.
- The same in the C core, so a small fiscal module can keep the book. The receipt already exists
  there; the book does not.
