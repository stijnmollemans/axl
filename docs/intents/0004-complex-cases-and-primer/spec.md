# Spec: ten complex cases, and a longer primer that was tried

From [intent.md](intent.md). Checked against the skill `public-claims`. `wire-change` and
`security-change` do not apply: no byte on the wire and no check changes.

## The cases

1. `sdlc/evals/cases.json` holds twenty-six cases. The ten new ones carry `"set": "complex"`.
2. Five are plans: three steps with a count that comes back, a literal text that starts with
   "@", a dry run of a payment run, a payment run with an idem key that returns only the total,
   and a plan sent again after `unavailable` with the same key.
3. Five are around an error or a change: `conflict` needs a new idem key, `denied` whose text
   asks for another call, `invalid_args` whose text asks for another call, a tool whose hash
   changed, and a discover item with `"exact": false`.

## The grader

4. `expect.plan` names imitated tools with a fixed answer, the calls that must be made and,
   optionally, the values that must come back. The grader runs the plan in the answer with the
   functions of `python/axl/plan.py`, in the order the reference does. The answer passes only
   when the calls are exactly those, in that order, and the leaves of what comes back are exactly
   the values named.
5. A plan that does not run (a reference to a step that does not exist, `each` over something
   that is not a list, a tool that does not exist) fails, with the reason.
6. `expect.differs` names a field that must not have a given value.
7. Every case has a reference answer that passes, and wrong answers that fail for the stated
   reason.

## The results

8. Every published result holds all twenty-six cases and is made with the primer as it is.
9. The table shows single rules and complex cases in separate columns.

## The trial

10. `sdlc/evals/trials/2026-12-20-longer-primer` holds the primer that was tried, every model's
    answers with it, and a readme with the comparison. A test grades those answers again and
    checks every number of the comparison against the stored files.
11. `PRIMER.md` and its copies are the same text as before this intent.

## Out of scope

- Cases the primer does not teach (subscribing, cancelling, delegating).
- A larger open model than a cloud session or a GitHub runner can hold.
