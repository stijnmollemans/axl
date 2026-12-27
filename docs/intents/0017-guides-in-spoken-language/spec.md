# Spec: the README, the guides and the wiki in spoken language

From [intent.md](intent.md).

1. The writing rules are the ones in `.claude/skills/public-claims/SKILL.md`.
2. The texts for people who do not program (`first-steps`, `why-volmandaat` and their translations), the README and
   the wiki are written again. The technical guides are edited: titles, long sentences and terms.
3. `sdlc/check.py` looks at the README, the guides without a date and the wiki source. It reports a long dash, a
   semicolon or a listed word in running text. Code, commands and quoted output do not count.
