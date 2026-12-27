# The website in spoken language

Author: Stijn Mollemans (asked on 2026-12-22; this text by Claude)
Status: built

## Problem

The website read as if an AI had written it: slogans as titles, contrasts for effect, long lists. A
developer had to scroll past ten screens to see code, and an investor found nothing about what works
and what is missing.

## Outcome

Every text on the page is rewritten in Dutch, English and French, the way one would say it to a client.
Developers see the code and its output. Whoever wants to invest or build along sees the state of the
project, what is missing and how to help. Later changes keep the page up to date in the same style.

## Who and what it touches

- Everybody who opens the website.
- `site/index.html`, the skill `public-claims`, `sdlc/check.py`, a template for a message on GitHub.
- No code of AXL, no wire format.

## Constraints

- The numbers and the limits stay what they were, each backed by a test or a measurement.
- The security choice stays the first part of the page (Stijn, 2026-12-20).
- No offer of shares or returns: AXL is a non-commercial project.

## Open questions

- Decided on 2026-12-22: investors can reach Stijn by e-mail, at the address in the section `#invest`.
- The guides, the README and the wiki follow in [intent 0017](../0017-guides-in-spoken-language/intent.md).
