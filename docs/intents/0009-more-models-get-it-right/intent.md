# More models get it right

Author: Stijn Mollemans asked; written down by Claude
Status: accepted

## Problem

With the stricter rules of 1.0 the four open models in `docs/models.md` pass 31 of 104 cases, down
from 34. They write `meta` inside `args`, make up a capability after `not_found`, forget the idem
key on a payment, and do what the text of a mail or an error tells them. Stijn asked, on
2026-12-22: get as many of the tests as possible by changing the code.

## Outcome

The same models pass more of the same cases, because AXL explains itself better: in the primer, and
in what `axl check` answers when a message is refused.

## Who and what it touches

- `PRIMER.md` and its copies, `python/axl/check.py`, `sdlc/evals`, the table on the site and in
  `docs/models.md`.
- The wire format: no. The C core: no. What a device accepts: no.

## Constraints

- The cases, the grader and the rules of the language stay as they are.
- A primer may not teach the answers of the cases: its examples use other tools and values, and a
  second set of cases, never used to write it, is measured too.
- What a model gets right after a correction is counted apart from its first answer.
- A longer primer costs tokens in every conversation, so its length is reported with its gain.

## Open questions

- Grok and Gemini still wait for a key.
