# Plan: measure the primer on other models than Claude

From [spec.md](spec.md).

## Files

| File | Change |
| --- | --- |
| `sdlc/evals/run.py` | `--api`, `--key-env`, `--name`, `--note`, `--via`; date and primer hash in the result |
| `sdlc/evals/fetch_model.py`, `sdlc/evals/local.py` | new: open weights from Docker Hub, one command for a local run |
| `sdlc/evals/results/` | new: one result file per measured model |
| `sdlc/tests/test_sdlc.py` | the API path against a server on this computer, the download, the stored results |
| `.github/workflows/models.yml`, `.github/requirements/models.txt` | new: the workflow and its pinned packages |
| `site/build.py`, `site/index.html`, `site/models.json`, `site/llms.txt` | the table and the reworded claim |
| `docs/models.md`, `docs/sdlc.md`, the three why-AXL guides, `docs/wiki`, `README.md`, `CHANGELOG.md` | the guide and the same claim elsewhere |

## Steps

1. Add the API path to `run.py` and its tests.
2. Fetch open models, run them here, store the results.
3. Generate the table, put it on the site, reword the claim in every place that makes it.
4. Add the workflow, and let the pull request run it.

## Risks

- A provider changes its API or the name of its model. The model is a repository variable; the
  job then fails loudly instead of reporting an old score.
- Docker Hub limits anonymous downloads. The weekly job can fail for that reason; run it again.
- An open model answers differently on another processor. The table holds the run made here;
  the workflow keeps its own answers as artifacts and they may differ by a case.
- Grok and Gemini were never asked: their path is tested against a server on this computer
  only, until a key exists.

## Proof

- `python -m pytest -q sdlc/tests`: the new tests pass, the stored results grade as stored.
- `python sdlc/check.py`: `sdlc: ok`.
- `python site/build.py && git checkout site/scenarios.json && git status --short`: only files
  that were meant to change.
- The workflow `models` on the pull request: the open models finish and keep their answers.
