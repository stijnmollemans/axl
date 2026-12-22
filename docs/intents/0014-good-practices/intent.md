# Good practices for an open project, and a higher Scorecard

Author: Stijn Mollemans (asked on 2026-12-22: "meet the requirements of GitHub and good practices, for the highest possible score"); written down by Claude
Status: built

## Problem

The OpenSSF Scorecard gives AXL 7.5 of 10. Part of the rest asks for a second person or for time. Another
part is ours to do: there is no OpenSSF Best Practices badge, no package that people can install by name,
and the policies are out of date. `SECURITY.md` still named 0.8 as the supported version. The guides say
`pip install "axl-proto[pq]"`, a name on PyPI that nobody has registered, so a stranger could.

## Outcome

The repository holds the evidence for the badge and everything a publication on PyPI needs. What only the
maintainer can do is a few clicks, without writing.

## Who and what it touches

- Contributors: `CODE_OF_CONDUCT.md`, `CONTRIBUTING.md`, `SECURITY.md`.
- New: `.bestpractices.json`, `.github/workflows/publish.yml` and its pinned tools.
- The way of working: the gate, `sdlc/check.py`, `docs/sdlc.md`.
- The wire format: no. The C core: no. The site: no.

## Constraints

- No trick for a number. A review by the author's own robot, or a second account, would raise the score and
  say something untrue.
- Every badge answer is true today and points at its evidence. What only a person can state stays open.
- No publication without a person.

## Open questions

- A second maintainer. It is what Code-Review, the higher steps of Branch-Protection and the silver badge
  ask for.
- Whether changes to `main` must go through a pull request with green checks.
