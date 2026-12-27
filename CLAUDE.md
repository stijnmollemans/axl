# Volmandaat: notes for an AI agent working in this repository

Volmandaat (called AXL until December 2026) is a message language between AI agents and devices. The format is
still AXL/1: never rename `axl.plan`, `axl.revoke`, the WebSocket and HTTP names, the signature contexts or `axl_` in C. SPEC.md decides what is right. The
Python package is the reference; the C core must stay byte-compatible with it. How a change
travels from idea to main is in [docs/sdlc.md](docs/sdlc.md); a review follows [REVIEW.md](REVIEW.md).

## Map

| Path | What |
| --- | --- |
| `SPEC.md`, `PRIMER.md` | The language, and the text that teaches it to a model |
| `python/volmandaat` | Reference: message, cbor, noise, token, session, link, guard, plan, bridges (mcp, a2a), check, demo, office (invoice, bank, followup, desk, office, suppliers, sepa, till, clock) |
| `c/src`, `c/include` | C99 core without malloc, for chips. `c/third_party` is vendored: do not edit |
| `site`, `bench` | Website and the measurements behind every number on it |
| `app` | The window app's installers; the window itself is `python/volmandaat/app.py`. A workflow publishes them from `main` |
| `docs`, `docs/audits` | Guides (English, Dutch, French) and the audit reports |
| `docs/intents` | One folder per change: intent.md, spec.md, plan.md |
| `sdlc` | Checks and evals for this way of working |

## Verify before you say a task is done

Run what your change touches and paste the last lines of each. When a test fails, fix the code,
not the test.

| Command | Must show |
| --- | --- |
| `cd python && python -m pytest -q` | `N passed` and no `failed` (skips are optional packages) |
| `make -C c test` | `0 failed` |
| `PYTHONPATH=python python c/tools/gen_vectors.py 2>/dev/null \| diff -q - c/tests/vectors.h` | no output |
| `python site/build.py && git checkout site/scenarios.json && git status --short` | only files you meant to change |
| `bandit -r python/volmandaat -ll` | `No issues identified.` |
| `python sdlc/check.py` | `sdlc: ok` |

## Rules

1. Spec first. A change to the wire format, a verb, a handshake, a token or a binding lands in
   SPEC.md together with code and tests (skill `wire-change`).
   `python/tests/data/frozen-1.0.json` holds what 1.0 wrote: never write it again. When its test fails,
   the change breaks devices in use.
2. A security change needs a test that fails before the fix and passes after it (skill `security-change`).
3. No new mandatory dependency. No cryptography in assembly.
4. Every number and claim on the site, in the README or in a guide comes from a test or from
   `bench/results.json` (skill `public-claims`). A change that people can notice updates the site in
   the same pull request, in spoken language and in three languages; that skill has the writing rules.
5. Keep text short and plain. Link to a report instead of repeating it. No credit paragraph at
   the top of a document: the credit lives in NOTICE and stays there.
6. Anything larger than a fix starts as an intent in `docs/intents`.

## Mistakes made before

- Python behaviour changed and `c/tests/vectors.h` was not regenerated: CI compares them.
- `PRIMER.md`, the tables in `python/volmandaat/message.py` or the error table changed and `site/build.py` was not run.
- `site/build.py` changes `site/scenarios.json` by timing noise only: check it out again.
- `bench/run.py` without the tokenizer overwrites `bench/results.json` with estimates: restore it.
- A plan's sentence form contains an arrow that crashes a Windows console: reconfigure stdout
  with `errors="replace"` in anything that prints it.
- The rules for a message changed and stored model answers or fuzz seeds broke: run
  `python -m pytest -q sdlc/tests` and `python c/fuzz/gen_seeds.py` as well.
- `| head` in a CI step fails under pipefail.
- CI installs Python packages from pinned files with hashes: add a package to
  `.github/requirements/src` and run `.github/requirements/compile.sh`, never a bare `pip install`.
- Actions are pinned to a commit hash; pick the newest tag with `sort -V`.
- A repair that guessed a verb turned "dance" into "cancel": repair the shape, never the content.
- A new version left old numbers behind: README badge, CITATION.cff, SECURITY.md, the C core
  (`c/include/axl.h`, `c/CMakeLists.txt`), the site in three languages, the wiki.
- `main` takes only a pull request that is up to date and green ([docs/sdlc.md](docs/sdlc.md)): after another
  merge, merge `main` into your branch and wait for the checks again.
- Git tags cannot be pushed from an agent session: add a line to `docs/audits/TAGS` instead.
