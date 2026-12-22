# Plan: good practices

From [spec.md](spec.md).

## Files

| File | Change |
| --- | --- |
| `.bestpractices.json` | new: the answers with their evidence |
| `.github/workflows/publish.yml`, `.github/requirements/publish.txt`, `src/publish.in`, `compile.sh` | new workflow, its tools pinned with hashes |
| `CODE_OF_CONDUCT.md`, `CONTRIBUTING.md`, `SECURITY.md` | brought up to date |
| `sdlc/check.py`, `.claude/hooks/gate.py`, `sdlc/tests/test_sdlc.py`, `docs/sdlc.md` | the check of the answers, the gate rule, their tests |

## Steps

1. Read how each Scorecard check counts, and the criteria of the badge.
2. Write the answers; check each against the repository.
3. Build the package by hand the way the workflow does, install it and run it.

## Risks

- An answer goes stale. The check catches a missing file, not a changed fact: read the answers again at
  every version.
- The upload itself cannot be tried without the registration on PyPI.

## Proof

- `python sdlc/check.py`: `sdlc: ok`.
- `python -m pytest -q sdlc/tests`: no failure; the gate stops both ways to start the workflow.
- The build by hand: the wheel holds `LICENSE` and `NOTICE`, and `python -m axl check` runs from it.
