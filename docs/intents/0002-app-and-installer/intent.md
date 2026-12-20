# An app and an installer

Author: Stijn Mollemans (2026-12-20: "an app and an installer for this, publish it, and keep it up to date with future changes"); written down by Claude
Status: built

## Problem

AXL can only be tried by someone who installs Python and types two lines in a terminal. The
first-steps guide says so itself: "There is no app and no installer." A person who uses an
assistant, the reader that guide is written for, stops there.

## Outcome

A download installs AXL like any other program: a window that shows the demo, checks a message
and holds the primer, and the command `axl` for a terminal, without Python. Every change on
`main` gives new installers without anyone doing anything.

## Who and what it touches

- People who use an assistant (the app), developers on a machine without Python (the command).
- New: `python/axl/app.py`, the folder `app/`, `.github/workflows/app.yml`, a release named `app`.
- The site in three languages, the README, the first-steps guides, the wiki, `docs/sdlc.md`.
- The wire format: no. The handshakes: no. The C core: no.

## Constraints

- No new mandatory dependency. The window uses tkinter from the standard library. PyInstaller
  is a build tool, pinned with hashes like the other CI packages, and not needed to use AXL.
- The version is written in one place only (`python/axl/__init__.py`).
- The app sends nothing anywhere by itself.
- No certificate is bought: the text says plainly that Windows and macOS warn, and what to do.
- Every "works on" statement is backed by an install on that system in CI.

## Open questions

- Signing. A certificate for Windows and an Apple developer account cost money and need the
  maintainer's identity. Until then the warnings stay.
- A window for the bridge (keys, rights, connecting an assistant). Not in this change.
