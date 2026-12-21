# Plan: office work

From [spec.md](spec.md).

## Files

| File | Change |
| --- | --- |
| `SPEC.md` | §7: the loopback text binding and its rules |
| `python/axl/invoice.py` | new: `read_ubl`, `check`, `key`, `digest`, `add_invoice_tools` |
| `python/axl/followup.py` | new: `Worklist`, `add_followup_tools` |
| `python/axl/desk.py` | new: the local door, its page, the command |
| `python/axl/bridge.py` | `add_tool(..., caller=True)` hands the caller's key to a handler |
| `python/axl/__main__.py` | the command `axl desk` |
| `python/tests/test_invoice.py`, `test_followup.py`, `test_desk.py`, `test_office.py` | new |
| `python/examples/scenarios.py` | scenario 31; the runnable example is `axl desk --demo` |
| `docs/office.md`, `kantoor.md`, `bureau.md`, the site, README, CHANGELOG, wiki source | text |

## Steps

1. SPEC §7.
2. Invoices with their tests; then follow-up with its tests; then the desk with its tests.
3. The scenario and the measurements.
4. Guides, site, changelog; run every command of CLAUDE.md.

## Risks

- An XML reader is a classic way in. Limited by refusing document types and entities in the
  parser itself, and by limits on size, depth and count; each has a test.
- A local web server can be reached by any page in the browser. Limited by the secret address,
  the `Host` and `Origin` checks and the absence of CORS; each has a test. An assistant that a
  page has talked into something still holds only the desk's capability.
- A strict check flags correct invoices. The rounding rule gives a note up to 0.05; everything
  else is exact arithmetic on amounts the invoice itself states.
- Floating point on money. All arithmetic uses decimals made from the written number.

## Proof

- `python -m pytest -q tests/test_invoice.py tests/test_followup.py tests/test_desk.py
  tests/test_office.py tests/test_scenarios.py`: all pass.
- `python -m pytest -q`: no fewer tests pass than before (528), none fails (now 665).
- Each check of the desk, the XML reader and the follow-up file was taken out once; a test
  failed every time.
- The page was opened in Chromium: it lists the items, sends a plan, and a page of another
  origin that posts to the same address is blocked.
- `PYTHONPATH=python python c/tools/gen_vectors.py 2>/dev/null | diff -q - c/tests/vectors.h`: no output.
- `bandit -r python/axl -ll`: no issues.
- `python site/build.py`, `python sdlc/check.py`: as in CLAUDE.md.
