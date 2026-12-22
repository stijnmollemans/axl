# Spec: budget per period, several signatures

From [intent.md](intent.md). The rules are in SPEC.md §5.9 and §5.10; this file says what is built
beyond that text.

1. `per` is a whole number of seconds from 1 to 31,622,400, or `"month"` (a calendar month in UTC).
   `n` is a whole number from 2 to the number of keys in `k` and `or`. Anything else makes the whole
   right invalid, in Python and in C.
2. A stored count carries the start of its period. A count of an earlier period is worth zero. A count
   of a later period than the clock says (a clock set back) stays in force.
3. `over_budget` names the start of the next period in `meta.again`, only when the call fits an unused
   period and the right is still valid then.
4. `approval_required` names who can still sign, and how many of them, when some signatures came with
   the call. Two approvals by one key count once.
5. In the C core a budget row gets a field `start`, and the report names every signer. The digest of a
   stored row has a new version number, so rows written by an older version are not read as something else.
6. `axl-bridge issue --per day|week|month|SECONDS` and `--signatures N`.
7. `signed_call` asks one person after the other and stops at the first no.

Out of scope: budgets across devices, time zones, weekdays or opening hours, more than four people
in one rule.
