# Plan: a clear error when the two ends use different security modes

From [spec.md](spec.md).

## Files

| File | Change |
| --- | --- |
| `python/tests/test_link_errors.py` | new: the nine mode pairs, a pattern mismatch, the unchanged cases |
| `python/axl/link.py` | `_explain_handshake`, used around the full handshake in `connect` |
| `docs/quickstart.md` | the row for this error says what the text now says |
| `CHANGELOG.md` | one line under Unreleased |

## Steps

1. Write the tests. Run them: the six unequal pairs and the pattern mismatch must fail on the
   code as it is (the text is missing).
2. Add `_explain_handshake(error, pattern)` in `link.py` and wrap only the call to `_handshake`
   in `connect` with it.
3. Run the tests again, then the whole Python suite.
4. Update the quickstart row and the changelog.

## Risks

- A caller that compares the full error text breaks. Looked for in the repository: none does.
- A wrong hint on a failure that has another cause. Limited by rule 4 of the spec: only the
  three texts a mismatch produces get the hint, and the test for a wrong pinned key checks that
  its text is unchanged.
- The three texts are matched as strings. If `noise.py` rewords one, the hint silently
  disappears; the nine-pair test fails in that case, which is the alarm.

## Proof

- `python -m pytest -q tests/test_link_errors.py`: fails before step 2 on the unequal pairs,
  passes after it.
- `python -m pytest -q`: no fewer tests pass than before (513), none fails.
- `PYTHONPATH=python python c/tools/gen_vectors.py 2>/dev/null | diff -q - c/tests/vectors.h`: no output,
  so nothing on the wire changed.
- `bandit -r python/axl -ll`: no issues.
