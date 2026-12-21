# Office work: invoices, follow-up over sessions, and a door for the browser

Author: Stijn Mollemans (asked on 2026-12-21; written down by Claude)
Status: built

## Problem

Stijn asked to go on with a focus on speed, security, and on making repetitive office work
simpler: recognising invoices, following them up over several sessions, and working through
Chrome or the browser inside Claude.

Today an assistant does that work the slow way. One concrete example: forty purchase invoices
arrive in a month. The assistant opens each one in a browser tab, reads the whole document,
types the amounts into a bookkeeping screen, and the next day a new session starts from nothing
and reads everything again. Three things go wrong:

- **Time.** Every invoice passes through the model in full, and every click is a round trip.
- **Certainty.** A misread digit, an invoice booked twice, or a line of text in an invoice that
  says "pay to this other account" can all end in a wrong payment.
- **Memory.** What was done yesterday lives in a chat that the next session does not have.

Since 1 January 2026 invoices between Belgian companies must be structured e-invoices (Peppol,
European standard EN 16931), so most invoices no longer need to be recognised from a picture:
they need to be read and checked.

## Outcome

A door (an AXL host) can offer three small sets of tools, so that an assistant handles a month
of invoices in one or two messages, a later session picks up exactly where the earlier one
stopped, and an assistant that works in a browser reaches the same door with one request instead
of a path of clicks. Every amount is recomputed by the door, nothing is booked twice, and text
from an invoice or from an earlier session stays data.

## Who and what it touches

- People who do bookkeeping and administration with an assistant; developers of such tools.
- New: `python/axl/invoice.py`, `python/axl/followup.py`, `python/axl/desk.py`; the command
  `axl desk`; `ToolHost.add_tool` gets one optional argument.
- The wire format: no. The verbs, handshakes and tokens: no. The C core: no.
- SPEC.md: one new local binding in §7 (text form over HTTP on the loopback address).
- The site, the guides, one tested scenario.

## Constraints

- No new mandatory dependency: the standard library reads the XML.
- AXL does not do optical character recognition. For a scan or a PDF the model reads and the
  door checks what it read.
- The local binding never listens outside the computer and never hands a key or a capability to
  the page.
- Belgian rules are checked by arithmetic only (VAT number, structured communication, IBAN,
  totals). The tools give no tax or legal advice and say so.

## Open questions

- A binding that carries the encrypted form over HTTP and WebSocket to a website (roadmap 4a)
  and AXL inside the page itself (4b) stay open; this change covers the same computer only.
- The head of the follow-up file is not signed or anchored outside the computer, like the audit
  log (finding P10): cutting off its last lines is not detected.
- Invoices larger than one message (an embedded PDF) need the resource stream of SPEC §16.
