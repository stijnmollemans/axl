# Ten complex cases, and a primer that the measurement improved

Author: Stijn Mollemans asked; written down by Claude
Status: built

## Problem

The sixteen cases of the evals each ask for one rule of the primer. Real work combines rules: a
plan of several steps, a retry after an error, an error whose text tries to give orders. Stijn
asked for about ten complex tests, and to review and adjust where needed. The first measurement
of other models (intent 0003) also showed where small models go wrong, and part of that was the
primer: it never listed the field `meta`, and three rules had no example.

## Outcome

The evals hold ten complex cases next to the sixteen single rules, and a plan in an answer is
really run. The primer says what the measurement showed it left unsaid. Every model in the table
is measured again with the new primer, on all twenty-six cases.

## Who and what it touches

- Models that read the primer: its text changes. The language does not.
- `PRIMER.md` and the copies that `site/build.py` writes, `sdlc/evals`, the table on the site
  and in `docs/models.md`.
- The wire format: no. The C core: no. The behaviour of the package `axl`: no.

## Constraints

- The primer may not teach the answers of the cases: its new examples use other tools and other
  values than the cases do.
- The primer stays one block for a system prompt, and its size is stated as measured.
- A plan is graded by what it does, not by how it names its steps.

## Open questions

- Grok and Gemini still wait for a key.
