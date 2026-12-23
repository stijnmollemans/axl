# AXL becomes Parafo

Author: Stijn Mollemans (asked on 2026-12-23; written down by Claude)
Status: built

## Problem

Other projects for AI agents are called AXL, and one of them has the same full name. A package on PyPI is
also imported as `axl`, so the two cannot be installed together. The project is hard to find, and the first
lines of the README and the site did not say who it is for. Stijn aims it at Belgian offices and shops.

## Outcome

- The project, the Python package, the command, the app, the site and the guides are called Parafo.
- The README and the site start with what an office does with it.
- A device that speaks AXL/1 today goes on working without a change.

## Who and what it touches

- Everyone who installed the package or the app: `import axl` and the command `axl` have a new name.
- The wire format, verbs, handshakes and tokens: no. The C core: comments only.
- SPEC.md: a paragraph on the name. The site: the opening, the order of the parts, three languages.

## Constraints

- `python/tests/data/frozen-1.0.json` and the test vectors pass without a change in their bytes.
- PRIMER.md keeps its text. The results per model were measured with that text.
- Audit reports, earlier intents and the old changelog keep the name they were written with.

## Open questions

- The repository gets the name `parafo` too. Only the owner can change it, in the settings on GitHub. GitHub
  redirects the old repository address. It does not redirect the old site, so every address here changes in one
  pull request that is merged right after the rename.
- Whether the name is free as a trade mark (BOIP, EUIPO). Nobody has looked yet.
