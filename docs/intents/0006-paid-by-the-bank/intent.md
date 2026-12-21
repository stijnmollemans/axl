# Paid means the bank says so

Author: Stijn Mollemans (asked on 2026-12-21 to go on with office work; written down by Claude)
Status: built

## Problem

After [intent 0005](../0005-office-work/intent.md) an assistant reads, checks and books a month
of invoices, and a follow-up list remembers it. The last state, `paid`, was still a word: any
caller with the right to move items could set it, on its own word or on a supplier's ("we did
not receive it", "it was paid"). Three things go wrong in practice:

- **An invoice is paid twice**, because a prepared payment was taken for a payment, or the list
  said `booked` after someone put an older file back.
- **Money goes to the wrong account** and nobody compares the statement with the checked invoice.
- **The list is cut back.** The hash chain of the follow-up file shows an edit, not missing last
  lines (the open point of intent 0005, like audit finding P10).

A fourth one was found on the way: two documents with one invoice number in the inbox at the
same time were both offered as clean, and whichever sorted first could be booked.

## Outcome

- The door reads the bank's statement (CODA, the Belgian coded statement of account) and
  recomputes it. A payment that matches one booked invoice in reference, amount and account
  moves it to `paid`, with the line of the statement as proof. Nothing else can.
- What does not fit is reported for a person: paid twice, another account, another amount, not
  booked or disputed, money that came back.
- A session hands the next one a mark; with it, a list that was cut back or replaced is refused.
- Two documents with one invoice number in the inbox are both held back.

## Who and what it touches

- People who do bookkeeping with an assistant; developers of such tools.
- New: `python/axl/bank.py`. Changed: `python/axl/followup.py` (`proven`, proof, mark),
  `python/axl/invoice.py` (`inv.list`), the demo of `axl desk`.
- The wire format, the verbs, handshakes, tokens, SPEC.md and the C core: no.
- The guides, the site, one tested scenario.

## Constraints

- No new mandatory dependency.
- A payment is matched on its structured communication or RF reference only: never on a name,
  never on words in free text (rule: repair the shape, never the content).
- The door does not pay and writes no payment file.
- No accounting, tax or legal advice: arithmetic and comparison only.

## Open questions

- A CODA file has no signature: the statements folder must belong to the link with the bank.
- The reader was written from the published layout (Febelfin, CODA 2.7) and tried on example
  files, not on files of a real bank. The layout of a counterparty's account is not fixed by the
  standard.
- CAMT.053 (the XML statement), partial payments, credit notes set off against invoices and
  payments in another currency are not handled: they are reported, not settled.
- The mark travels with the sessions. The follow-up file itself is still not signed.
