# Plan: an app and an installer

From [spec.md](spec.md).

## Files

| File | Change |
| --- | --- |
| `python/axl/app.py`, `python/axl/app.png` | new: the window and its icon |
| `python/axl/__main__.py` | the command `app` |
| `python/tests/test_app.py` | new: texts, checker, demo, build information, the look for a newer version, the window |
| `app/` | new: `build.py`, `axl.spec`, `windows/axl.iss`, `linux/axl.desktop`, `smoke.py`, `release_notes.py`, `README.md`, `THIRD-PARTY.md`, icons |
| `.github/workflows/app.yml`, `.github/requirements/app.txt` | new: build, install, publish; PyInstaller pinned with hashes |
| `site/index.html`, `README.md`, the three first-steps guides, `docs/wiki`, `docs/sdlc.md`, `CHANGELOG.md` | the download, and what it is and is not |

## Steps

1. Write the tests of the parts that need no screen, then `app.py`.
2. Build on Linux by hand: unpack, install the `.deb`, run `smoke.py`, remove.
3. Open a pull request: the workflow builds and installs on Windows, macOS and Linux.
4. Texts in three languages. Merge. Check that the release exists and the links work.

## Risks

- A virus scanner may distrust a packed Python program. Limited by packing a folder instead of
  a self-unpacking file; not removed. Signing is the real answer (open question in the intent).
- The macOS warning cannot be tested on a build machine: the text describes what Apple
  documents, and says it was not tested.
- An older run that finishes after a newer one would publish old files: the publish job checks
  that its commit is still the newest of `main`.
- The window test opens a real window on Windows and macOS in CI. Where no window can open it
  is skipped, unless `AXL_REQUIRE_APP=1`.

## Proof

- `python -m pytest -q tests/test_app.py`: passes; with a screen the window test runs too.
- `python -m pytest -q`: no fewer tests pass than before (513), none fails.
- `PYTHONPATH=python python c/tools/gen_vectors.py 2>/dev/null | diff -q - c/tests/vectors.h`: no output.
- `bandit -r python/axl -ll`: no issues.
- `python app/smoke.py <installed folder> app/dist/version.json`: `command: ok`, `window: ok`.
- The workflow `App and installers`: every `install and run` job green.
