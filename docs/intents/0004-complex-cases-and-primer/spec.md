# Spec: ten complex cases, and a primer that the measurement improved

From [intent.md](intent.md). Checked against the skill `public-claims`. `wire-change` and
`security-change` do not apply: no byte on the wire and no check changes; the primer describes
the same language in more words.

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

## The primer

8. The list of fields names `meta` and `ext`, and says they stand next to `args`.
9. Rule 4 says what outside data is and what to do after reading it.
10. Rule 6 gives one example of bytes and one of the escape with "~".
11. Rule 9 says that meta goes on a normal call or plan, and that an idem key is always added
    to what moves money, goods or machines.
12. Rule 10 says that the approved call is sent again complete, with one field added.
13. The examples show one call with `meta` next to `args`.
14. No example in the primer uses a tool or a value of a case.

## The table

15. The table shows single rules and complex cases in separate columns.
16. Every published result is made with the primer as it is now.

## Out of scope

- Cases the primer does not teach (subscribing, cancelling, delegating).
- A larger open model than this machine or a GitHub runner can hold.
