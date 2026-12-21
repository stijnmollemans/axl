# Plan: a till ticket that proves itself

From [spec.md](spec.md).

## Files

| File | Change |
| --- | --- |
| `SPEC.md` | §5.12: a device may keep the receipt of a run; a verifier who must know which tool answered checks the call too |
| `python/axl/bridge.py` | `add_tool(..., seal=True)` |
| `python/axl/till.py` | new: `Till`, `add_till_tools`, `pack`, `verify_ticket`, `verify_report`, `verify_day`, `add_claim_tools`, the command |
| `python/axl/__main__.py` | the command `axl ticket` |
| `python/tests/test_till.py`, `test_guard.py` | new tests; the sealed receipt next to the receipt tests |
| `python/examples/scenarios.py` | scenario 33 |
| `docs/till.md`, `kassa.md`, `caisse.md`, the site, README, CHANGELOG, wiki source | text |

## Steps

1. The tests of the sealed receipt, then the change in the host.
2. The book and the checks with their tests; then the tools and the claims.
3. The scenario and the measurements; the command.
4. Guides, site, changelog; run every command of CLAUDE.md.

## Risks

- A second way to make a receipt could make a second kind of receipt. The host builds it with
  the same function from the same call, and a test compares it with an ordinary one.
- A crash between signing and writing. The registration and its receipt go to the file in one
  write, before the answer; a signed ticket that was never written was never handed out.
- A ticket is read by people who did not make it. Every limit is checked before the signature,
  and references come back as outside data.
- A receipt for something else that looks like a ticket. Found while reviewing: a plan returns
  what its sender wrote, and the device signs that answer. A ticket's receipt is therefore
  checked against the exact call that makes the record, and the till checks each form itself
  before writing it.
- Rounding. All money is whole cents; VAT per rate is rounded half up once.
- A claim about the law. The guide quotes what the decree lists and says what this is not.

## Proof

- `python -m pytest -q tests/test_till.py tests/test_guard.py tests/test_scenarios.py`: all pass.
- `python -m pytest -q`: 820 passed (747 before), none failed.
- 61 checks in `till.py` and in the sealed receipt were taken out one at a time. A test failed
  60 times. The one left is the host's refusal to seal for a caller without a key: a host
  refuses such a call earlier, so no test can reach it. It stays as a second lock.
- The plan that returns a made-up ticket: `test_a_receipt_of_the_same_key_for_another_call_is_no_ticket`
  fails without the check of the call and passes with it.
- The vectors, `bandit`, `site/build.py` and `sdlc/check.py`: as in CLAUDE.md.
- Not done: a real till, a code scanned by a phone, the C core.
