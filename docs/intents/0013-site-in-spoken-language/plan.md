# Plan: the website in spoken language

From [spec.md](spec.md).

## Files

| File | Change |
| --- | --- |
| `site/index.html` | all text, the order of the parts, the parts for developers and investors |
| `.claude/skills/public-claims/SKILL.md`, `CLAUDE.md` | the writing rules, and when to update the site |
| `sdlc/check.py`, `sdlc/tests/test_sdlc.py` | the check of the text |
| `.github/ISSUE_TEMPLATE/support.yml` | a message about a trial, hardware or support |

## Steps

1. Read the page in three languages and the two Wikipedia pages.
2. Rewrite, keep every number, look at the page on a computer and a phone.
3. Put the rules where the next session reads them.

## Risks

- A shorter sentence can drop a limit. Every limit of the old page was looked up in the new one.
- The word list finds a slogan, not a dull sentence. A person still has to read it.

## Proof

- `python sdlc/check.py` and `python -m pytest -q sdlc/tests`.
- Screenshots in Chromium at 1280 and 390 pixels wide, without errors in the console.
