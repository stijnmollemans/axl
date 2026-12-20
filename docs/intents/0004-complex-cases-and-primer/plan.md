# Plan: ten complex cases, and a longer primer that was tried

From [spec.md](spec.md).

## Files

| File | Change |
| --- | --- |
| `sdlc/evals/cases.json`, `reference.json` | ten cases and their reference answers |
| `sdlc/evals/run.py` | `run_plan`, `grade_plan`, `expect.differs` |
| `sdlc/evals/local.py` | `--cases` |
| `sdlc/tests/test_sdlc.py` | wrong answers for the new cases; the trial's numbers |
| `sdlc/evals/results/*.json` | every model on twenty-six cases |
| `sdlc/evals/trials/2026-12-20-longer-primer/` | the tried primer, its answers, the comparison |
| `site/build.py`, `site/index.html`, `docs/models.md` | two columns, the new counts |
| `.github/workflows/models.yml` | prints each model's answers in the log |

## Steps

1. Write the cases, the grader and its tests.
2. Run the ten cases on every model with the primer as it is.
3. Read every failed answer. Write a longer primer from what they show.
4. Run all twenty-six cases on every model with the longer primer.
5. Compare. Keep the longer primer only if the gain is clear.
6. Build the site data and update the texts that name the number of cases.

## Risks

- Teaching to the test. The examples of the tried primer use other tools and values than the
  cases.
- Before and after were not measured on the same machine: the kept results come from a cloud
  session, the trial from a GitHub runner. One model differs by a case between two runs, so a
  difference of a few cases proves nothing. That is why the longer primer was not kept.
- Ten complex cases are few. They show that small models fail on plans; they do not rank them.

## Proof

- `python -m pytest -q sdlc/tests`: every reference answer passes, every wrong answer fails for
  its reason, every stored result and every answer of the trial grades as stored.
- `cd python && python -m pytest -q tests/test_cli.py`: the primer in the package, on the site
  and in `PRIMER.md` are the same text.
- `git diff main -- PRIMER.md python/axl/primer.txt site/primer.txt`: no output.
- `python site/build.py && git checkout site/scenarios.json && git status --short`.
