# A clear error when the two ends use different security modes

Author: taken from the list of open ideas after v0.8.1; written down by Claude for Stijn Mollemans
Status: built

## Problem

AXL has three security modes (classic, hybrid, post-quantum) and nothing is negotiated on the
wire: both ends must be set to the same one. When they are not, `connect` fails with
`NoiseError: truncated handshake message`, `NoiseError: decryption failed` or
`LinkError: connection closed`, depending on which end has which mode. None of these says what
is wrong. It is the first error a developer meets after choosing "hybrid" on one side only, and
the quickstart needs a table row to explain it.

## Outcome

The error of `connect` says in plain words that the handshake did not complete, which mode and
pattern this end uses, and that the other end must use the same.

## Who and what it touches

- Developers and language models that open a channel with `axl.link.connect`.
- `python/axl/link.py`, its tests, the quickstart, the changelog.
- The wire format: no. The handshakes: no. The C core: no (it has no link layer).

## Constraints

- No byte on the wire changes, and nothing new is sent to the other end.
- A device still tells a stranger nothing: the listening side stays silent, as it is today.
- The type of the exception stays the same, so code that catches it keeps working.
- An error with a precise cause of its own (a pinned key that does not match) keeps its text.

## Open questions

- None. A negotiated mode was considered and rejected earlier: negotiation is where downgrade
  attacks live (SPEC §5.5).
