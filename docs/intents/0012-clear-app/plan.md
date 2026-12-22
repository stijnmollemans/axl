# Plan: the new window

From [spec.md](spec.md).

## Files

| File | Change |
| --- | --- |
| `python/axl/app.py` | the page, the examples, the browser window, the self-test |
| `python/axl/app.html`, `python/axl/apptext.py`, `python/axl/appcases.py` | new: the page, its words, and the jobs to try |
| `python/axl/person.py` | the script of the questions and its actions can be used by another page |
| `python/axl/desk.py` | a page may allow larger requests by name, a picture, and answers that are already JSON |
| `python/tests/test_app.py` | tests |
| `app/`, `.github/workflows/app.yml` | no tkinter; the window is opened and closed on Windows |
| site, README, first steps, wiki source, CHANGELOG | text and a picture |

## Steps

1. The examples as plain classes with tests: limits, invoices, questions.
2. The page, looked at in light and dark, wide and narrow.
3. The browser window: start code, own profile, when to stop.
4. The installers and the walk through every view on each system.

## Risks

- A computer without Edge, Chrome or Chromium: a tab in the default browser.
- A window in the background is slowed down by the browser: silence alone ends the app only after a long time.
- A new finding of the invoice check has no translation: a test compares the two.

## Proof

- `python -m pytest -q tests/test_app.py`, with `AXL_REQUIRE_APP=1` where a browser must be present.
- The workflow `app.yml`: installs on five systems, walks through the window on four of them (the ARM64
  Linux machine has no browser), and on Windows opens the window and checks that the app ends when it closes.
