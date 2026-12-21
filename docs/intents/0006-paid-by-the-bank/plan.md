# Plan: paid means the bank says so

From [spec.md](spec.md).

## Files

| File | Change |
| --- | --- |
| `python/axl/bank.py` | new: `read_coda`, `settle`, `add_bank_tools`, `example_coda` |
| `python/axl/followup.py` | `proven`, `step(..., proof=)`, `mark()`, `open(..., since=)`, `index()` |
| `python/axl/invoice.py` | `inv.list` holds back two documents with one number |
| `python/axl/desk.py` | the demo door gets an example statement and the bank tools |
| `python/tests/test_bank.py`, `data/statement-be.cod` | new |
| `python/tests/test_followup.py`, `test_invoice.py`, `test_desk.py` | the mark, the pair of documents, the demo |
| `python/examples/scenarios.py` | scenario 32; scenario 31: the forged copy arrives on Tuesday |
| `.gitattributes` | every file under `python/tests/data` keeps its bytes |
| guides, site, README, CHANGELOG, wiki source | text |

## Steps

1. The reader and its tests; then proof and mark in the follow-up list with their tests.
2. Settling and the tools; the pair of documents in the inbox.
3. The scenario, the demo and the measurements.
4. Guides, site, changelog; run every command of CLAUDE.md.

## Risks

- A parser of a fixed-width format reads the wrong column. The sample file is laid out field by
  field from the position table of the standard, apart from the example builder; both must give
  the same reading. Still not a file of a real bank: said in the guides.
- A forged statement makes an invoice look paid. Limited by: only the door's folder, only the
  door's accounts, only a file that adds up, and the account on the checked invoice. Not solved:
  the folder itself. Said in the guides.
- A strict match leaves real payments open (a reference typed in free text). That is the safe
  side: they are counted and stay for a person.
- Each check has a test that fails when the check is taken out (27 of 27 in a mutation run).

## Proof

- `python -m pytest -q tests/test_bank.py tests/test_followup.py tests/test_invoice.py
  tests/test_desk.py tests/test_office.py tests/test_scenarios.py`: all pass.
- `python site/build.py`: all checks of 32 scenarios pass.
