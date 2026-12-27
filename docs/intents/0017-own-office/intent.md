# An office that works with its own files

Author: Stijn Mollemans (asked on 2026-12-27, after an independent review of what is missing; written down by Claude)
Status: accepted

## Problem

An independent look at 1.0 found that an accounting office cannot work with it. The checks are good, but:

- An invoice addressed to another company came back as "in order". An office keeps many client files.
- The first invoice of an unknown supplier gave no warning about its account number.
- A folder of your own needed a Python script, four keys and several rights.
- Nothing left the door: no file for the bank, no file for the bookkeeping.
- Each payment is one question. With forty payments a person stops reading.

## Outcome

A person without a programmer opens the app, adds a client file, drops invoices and statements in it and connects
Claude. The assistant reads, checks and proposes. The person approves a whole list at once. Only then a payment
file for the bank or a file for the bookkeeping is written.

## Who and what it touches

- Accounting offices and shops; developers of such tools.
- New: `python/volmandaat/office.py`, `suppliers.py`, `sepa.py`. Changed: `invoice.py`, the app, the command.
- The wire format, the verbs, handshakes, tokens, SPEC.md and the C core: no.
- Guides in three languages, the site.

## Constraints

- No new mandatory dependency.
- The assistant cannot add a client, confirm a supplier or an account, accept an invoice with a problem or approve a
  proposal. No tool for it exists.
- Volmandaat does not pay. A person signs the payment file at the bank.
- The example views of the app stay as they are.

## Open questions

- Which bookkeeping package comes first. Until then there is one general file (CSV).
- Approving on a telephone. The page exists on one computer only, and that rule stays.
- A program that can write in the office folder can write an approval too. The bank's own signature is the last lock.
- The external security audit needs an independent party.
- CODA was still not tried with a file of a real bank.
