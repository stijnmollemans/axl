# Plan: the README, the guides and the wiki in spoken language

From [spec.md](spec.md).

## Files

| File | Change |
| --- | --- |
| `README.md`, `docs/wiki/*.md` | written again |
| `docs/first-steps.md`, `docs/why-volmandaat.md`, both with their translations, `docs/quickstart.md` | written again |
| the other guides in `docs` | edited |
| `sdlc/check.py`, `sdlc/tests/test_sdlc.py` | the check of the text |

## Steps

1. The README, the wiki and the guides for a first look.
2. The other guides, and the check.
3. Copy the pages to the GitHub wiki.

## Risks

- A shorter sentence can drop a limit. The numbers of each old text are compared with the new one by a script, and the
  limits by reading.

## Proof

- `python sdlc/check.py`, `python -m pytest -q sdlc/tests`, `python -m pytest -q tests/test_app.py tests/test_cli.py`.
- Every link between the pages points to a file that exists.
