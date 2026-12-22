# Spec: the website in spoken language

From [intent.md](intent.md).

1. The writing rules are in `.claude/skills/public-claims/SKILL.md`, based on what Wikipedia collects as
   signs of AI writing (the English and the French page, read on 2026-12-22).
2. Nine use cases are visible; the others, the charts and the details of the security modes open on a click.
3. The number of use cases on the page comes from `site/scenarios.json`.
4. `sdlc/check.py` reports a text that lacks a language, a long dash, a semicolon or a listed word.
5. Links to parts of the page (`#security`, `#plain`, `#download`, `#start` and the others) keep working.
   New: `#invest`.
