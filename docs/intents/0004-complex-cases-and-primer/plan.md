# Plan: ten complex cases, and a primer that the measurement improved

From [spec.md](spec.md).

## Files

| File | Change |
| --- | --- |
| `sdlc/evals/cases.json`, `reference.json` | ten cases and their reference answers |
| `sdlc/evals/run.py` | `run_plan`, `grade_plan`, `expect.differs` |
| `sdlc/tests/test_sdlc.py` | wrong answers for the new cases; the primer does not hold a case's answer |
| `PRIMER.md`, `python/axl/primer.txt`, `site/primer.txt`, `site/llms-full.txt` | the revised text |
| `sdlc/evals/results/*.json` | every model again, twenty-six cases, new primer |
| `site/build.py`, `site/index.html`, `docs/models.md` | two columns, the new counts |
| `.github/workflows/models.yml` | prints each model's answers in the log |

## Steps

1. Write the cases, the grader and its tests.
2. Run the ten cases on every model with the old primer: the measurement before.
3. Read every failed answer. What the primer left unsaid goes into the primer.
4. Run all twenty-six cases on every model with the new primer. Store the results.
5. Build the site data; update the texts that name the number of cases and the size of the primer.

## Risks

- Teaching to the test. The new examples in the primer use other tools and values, and a test
  checks that no reference answer and no expected value of a case appears in the primer.
- A longer primer costs tokens on every conversation. The size is stated as measured.
- A better score after the change can be chance for one case. The table shows the score with
  the new primer; the score before is in the changelog.

## Proof

- `python -m pytest -q sdlc/tests`: every reference answer passes, every wrong answer fails for
  its reason, every stored result grades as stored.
- `cd python && python -m pytest -q`: the primer in the package, on the site and in `PRIMER.md`
  are the same text.
- `python site/build.py && git checkout site/scenarios.json && git status --short`.
- The workflow `models` on the pull request repeats the open models.
