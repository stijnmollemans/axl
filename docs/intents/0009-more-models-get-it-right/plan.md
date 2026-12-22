# Plan: more models get it right

From [spec.md](spec.md).

## Files

| File | Change |
| --- | --- |
| `PRIMER.md`, `python/axl/primer.txt`, `site/primer.txt` | the new text |
| `python/axl/primer_examples.json`, `__init__.py`, `__main__.py` | the example turns, `axl primer --chat` |
| `python/axl/check.py` | corrections that say what is right |
| `sdlc/evals/run.py`, `local.py` | `--correct`, `--chat` |
| `sdlc/evals/heldout` | the held-out cases, their reference answers and the results |
| `sdlc/evals/trials/2026-12-22-primer-by-example` | the texts that were tried and the comparison |
| `site/build.py`, `site/index.html`, `docs/models.md` | the new results |
| `.github/workflows/models.yml` | both sets of cases, the option `chat`, packed answers in the log |

## Steps

1. Read every failed answer of the open models.
2. Write the held-out cases, then three texts, and measure the old text and the new ones on the same
   kind of machine.
3. Choose on both sets together. Measure the chosen text with the example turns.
4. Measure Claude again with the chosen text.

## Risks

- Teaching to the test. The held-out cases show how much of the gain stays on other questions.
- The person who wrote the texts had read the failed answers on the first set, so that set flatters
  the new text. The guide says so.
- One run per text: a model differs by a case between two runs.

## Proof

- `python -m pytest -q sdlc/tests`: every stored answer grades as stored and the readme's numbers
  follow from them.
- `cd python && python -m pytest -q tests/test_cli.py`: the copies of the primer are the same text
  and every example turn is valid.
- `git diff origin/main -- sdlc/evals/cases.json sdlc/evals/reference.json`: no output.
