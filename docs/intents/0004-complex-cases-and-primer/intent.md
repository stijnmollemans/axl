# Ten complex cases, and a longer primer that was tried

Author: Stijn Mollemans asked; written down by Claude
Status: built

## Problem

The sixteen cases of the evals each ask for one rule of the primer. Real work combines rules: a
plan of several steps, a retry after an error, an error whose text tries to give orders. Stijn
asked for about ten complex tests, and to review and adjust where needed. The first measurement
of other models (intent 0003) also showed where small models go wrong, and the primer looked
like part of the reason: it never lists the field `meta`, and several rules have no example.

## Outcome

The evals hold ten complex cases next to the sixteen single rules, and a plan in an answer is
really run. Every model in the table is measured on all twenty-six. A longer primer was tried on
every model and not kept, because the measurement showed no clear gain for its cost; the trial
stays in the repository with its answers.

## Who and what it touches

- `sdlc/evals` (cases, grader, results, the trial), the table on the site and in
  `docs/models.md`.
- The primer: not changed in the end.
- The wire format: no. The C core: no. The behaviour of the package `axl`: no.

## Constraints

- A plan is graded by what it does, not by how it names its steps.
- The primer changes only when a measurement shows that the change helps. A longer primer costs
  tokens in every conversation of every model.
- A primer that is tried may not teach the answers of the cases.

## Open questions

- Grok and Gemini still wait for a key.
- Whether one small change to the primer helps (for example only naming `meta`). That needs one
  change at a time and several runs per model.
