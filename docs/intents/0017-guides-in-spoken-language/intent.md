# The README, the guides and the wiki in spoken language

Author: Stijn Mollemans (asked on 2026-12-22, go-ahead on 2026-12-27; this text by Claude)
Status: accepted

## Problem

The website was rewritten in spoken language (intent 0013). The README, the guides and the wiki kept the older
style: slogans as titles, long sentences held together by semicolons, words that a shopkeeper does not use.

## Outcome

- The README, the guides and the wiki follow the same writing rules as the website.
- A guide in two or three languages says the same in each of them.
- `python sdlc/check.py` finds a text that slips back.

## Who and what it touches

- Everybody who reads the project on GitHub.
- `README.md`, `docs/*.md`, `docs/wiki/*.md`, `sdlc/check.py`, the skill `public-claims`.
- No code of Volmandaat, no wire format, not SPEC.md, not PRIMER.md.

## Constraints

- Every number and every limit stays, unless it is outdated.
- Reports with a date in their name are a record of that day. They stay as they were written.
- The addresses keep `/axl` until the repository has another name.

## Open questions

- None.
