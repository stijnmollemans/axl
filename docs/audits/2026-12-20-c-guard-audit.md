# AXL audit on budgets, approvals, withdrawals and receipts in the C core — 2026-12-20

> **What this is, honestly.** An **AI-assisted internal audit**, carried out by Claude (Anthropic,
> model Claude Fable 5.2) at the request of the project originator, Stijn Mollemans. It is **not an
> independent external audit**: the code under review was written by the same AI in the same
> session, and nobody outside the project has checked these results. One separate reviewer run,
> which had not written the code and was given the code and not its author's conclusions, did the
> review; that reduces shared blind spots, it does not remove them. Treat it as a careful
> self-review with reproducible evidence, not as a certification. It builds on the earlier audits
> in this folder, with the same severity scale.

| | |
| --- | --- |
| Date | 2026-12-20 |
| Audited | What v0.8.0 adds to the C core for chips: budgets (`bud`), approval of one action (`apr`, `ext.apr`), withdrawing a right (`axl.revoke`) and signed receipts (`meta.rcpt`); SPEC §5.9 to §5.12 as a device with a few kilobytes of memory carries them out |
| Baseline | The working tree before the first commit of this work, on top of `99a7fd1` (v0.7.0). It was not committed separately, so there is no baseline hash; every confirmed finding is kept as a regression test instead |
| Fixes | The commit that adds this report; tag `audit-2026-12-20-c-guard` (see [TAGS](TAGS)) |
| Auditor | Claude Fable 5.2 (AI), for Stijn Mollemans |
| Result | 7 findings: 0 critical, 1 high, 1 medium, 5 low. 5 fixed in code, each with a regression test; 1 fixed in part, the rest stated as a requirement; 1 is a limit of small tables, now written down, with the example corrected |

## Why this work was done

Version 0.7 gave the Python reference four certainties around one action: a budget over many
calls, a second signature, withdrawing a right, and a receipt signed by the device
([2026-12-20-certainty-audit.md](2026-12-20-certainty-audit.md)). A chip refused such rights,
because it could not enforce them. Version 0.8 lets the chip itself enforce them, with tables of
a few rows that the application owns and stores. That is the place where a mistake matters most,
because nothing stands behind the chip, so it was reviewed before it was published.

## Scope

| Area | Files |
| --- | --- |
| Guard | `c/src/axl_guard.c`: the three tables, budgets, approvals, withdrawals, receipts, `axl_guard_check` |
| Tokens | `c/src/axl_token.c`: the chain walk shared with the guard, the fields `bud` and `apr`, the lookup of an argument by name |
| Interface | `c/include/axl.h`: the guard section and the rule for the application (store before you act) |
| Example | `c/examples/nano_pump.c`: a dosing pump that uses all four |
| Reference | `python/axl/token.py`: the two rules that changed with this work (argument names, verbs) |
| Tests | `c/tests/test_axl.c`, `c/tests/test_differential.py`, `c/fuzz/fuzz_guard.c`, `c/tools/guard_model.py`, `python/tests/test_guard.py` |

Out of scope: the cryptographic libraries, the handshakes and everything audited before; the
application's own storage (flash, EEPROM), which the core cannot see.

## Method

1. **A recorded story.** `c/tools/gen_vectors.py` plays 60 steps through the Python reference
   (budgets, approvals, withdrawals, a restart) and writes every message and every expected answer
   into `c/tests/vectors.h`. Every build of the C core replays them, on the host, on big-endian
   targets and on Cortex-M under QEMU. The statements themselves (approval, withdrawal, receipt)
   must be the same bytes in C and in Python.
2. **The same answer from both.** `c/tests/test_differential.py` sends random calls with random
   rights through the C core and through the reference and asks for the same answer and the same
   counts afterwards, also with altered statements and across a restart with stored tables.
3. **Never more permissive.** Where the chip is allowed to differ (chains of at most 4 rights,
   whole numbers, at most 4 summed arguments), a second set of tests feeds both sides everything
   only the reference accepts, including fractions, numbers from 2^53, six sums, chains of six and
   a clock that steps back, and asks for one thing: the chip never accepts a call the reference
   refuses and never counts less.
4. **A fuzzing harness with its own books.** `c/fuzz/fuzz_guard.c` drives one device through
   random lists of events (issue, call, withdraw, time passes, restart, raw bytes, damaged
   storage) and keeps its own count beside it. It stops when a budget is exceeded, a withdrawn
   chain is accepted, someone without standing withdraws a right, an approval works twice, a
   refusal or a dry run changes a single byte of a table, or a table holds more rows beneath a
   token than its share.
5. **One independent review** by a reviewer run that had not written the code. It read the code,
   wrote a proof of concept for each suspicion, and ran about 120,000 random steps of its own
   through both implementations. Its seven reports are the findings below.
6. **Tools.** AddressSanitizer, UndefinedBehaviorSanitizer and MemorySanitizer over the tests and
   the examples, `gcc -fanalyzer`, clang-tidy (clang-analyzer and bugprone) and cppcheck over the
   new code, builds for Cortex-M0 and Cortex-M4 with the tests run under QEMU.

Before the review, the author's own tests had already found and fixed one difference with the
reference (the order of "is there room" and "is the approval there" when both fail) and a few
remarks of the static analysers. Those are not counted as findings.

## What held

With argument names that do not begin with `$` or `~`, the reviewer's random steps found no call
that the chip accepted and the reference refused. It confirmed that an altered signature
(`S + L`, note G-19 of the earlier audit) is refused by the library the C core uses; that is now
pinned by a test. The harness and the differential tests found no way to exceed a budget through
delegation, sibling chains, a restart or a dry run, no approval that worked twice or for another
call, caller or device, no withdrawal by someone who is neither the issuer nor the holder, no
withdrawn chain that worked again after a restart, and no read or write outside a table, also
with storage that was overwritten with random bytes.

## Findings

| # | Severity | Finding | Status |
| --- | --- | --- | --- |
| K-1 | High | **A bound on an argument whose name begins with `$` or `~` was not applied by the C core.** The lookup of an argument by name treated the name in the right as text form (where `~` is an escape and `$` is reserved), while a message carries plain names. A right with `lim {"$top": [0, 10]}` therefore let `$top: 999` through; the reference refused it. The lookup is older than this work (`lim`, in the C core since v0.3.0); the guard reused it for `bud.sum` and `apr.free`, where it would have let an amount escape a budget or the four-eyes rule. Names like these are rare, which is the only thing that kept it small | **Fixed.** One rule, now in SPEC §5.2: the names in `lim`, `bud.sum` and `apr.free` are the names of the arguments as the message carries them, byte for byte. A right that bounds named arguments is refused for a call whose arguments are not a map, in C and in the reference. Tests: token vectors with `$top` and `~x` recorded from the reference, `test_guard_review` (K-1), `test_terms_name_arguments_as_the_message_carries_them`, `test_a_bound_on_arguments_that_are_not_named_is_refused`, and those names in the random tests |
| K-2 | Medium | **A clock that ran ahead for a moment erased withdrawals and counts, and nothing told the application to store the change.** Rows whose time had passed were wiped at the start of every check, also in a dry run and in a refused call, without marking the table as changed. One wrong time (a GPS glitch, a bad time message) could bring a withdrawn right back to life after the clock was set right, and memory and storage could drift apart | **Fixed in part.** A row whose time has passed is no longer wiped. It stops counting toward room, is still honoured when its right is presented, and its place is reused last, oldest first. A refusal and a dry run change nothing at all. Test: `test_guard_review` (K-2), and the harness compares every byte after every refusal. What remains is a requirement on the application, stated in `axl.h` and the README: the clock must not go backward (keep the highest time seen). The Python reference still removes ended rows eagerly; with a state directory on a server clock that is a smaller matter, and it is listed as open in SPEC §16 |
| K-3 | Low | **On a table of 8 rows the default shares make a right collapse early.** The shares by depth (256, 64, 16, 4) are scaled to the table; with 8 rows the fourth withdrawal beneath one right withdraws that right itself. That is the designed behaviour, but the example did not tell the sender, who would think only one helper's right was gone | **Stated** in `axl.h` and the README with the numbers; `axl_revoke_result.did_collapse` was already there, and the example now answers `collapsed`. An application can pass its own shares or larger tables |
| K-4 | Low | **Verbs other than a call skipped the terms.** A right with a budget could be used for `sub` (a subscription) or another verb, which no budget counts and no approval names | **Fixed.** A right with `bud` or `apr` covers `call`, `discover` and `describe`, and is refused for every other verb, in C and in the reference (SPEC §5.9). It is also refused for every verb when the table it needs is not there. Tests: `test_guard_review` (K-4), `test_a_right_with_a_budget_or_an_approval_rule_covers_calls_only`, the recorded story |
| K-5 | Low | **`axl_revoke_hit` said "not withdrawn" for a chain it cannot hold.** With no chain, or more than 4 rights, it returned 0 without looking. `axl_guard_check` refuses such chains earlier, so no call got through, but an application that used the function by itself got a wrong answer | **Fixed.** It returns `AXL_E_TOKEN`. Test: `test_guard_review` (K-5) |
| K-6 | Low | **A table that failed to start could still be used, and stored rows were hardly checked.** After `axl_table_init` returned an error the structure kept its pointers; loading accepted a count above what a budget can hold; nothing detected storage that was half written | **Fixed.** A failed start clears the table, so every later use is refused. Loading refuses counts that cannot be right, and the check refuses a found row that cannot exist (`AXL_E_FULL`, answered `unavailable`). New: `axl_table_digest`, a BLAKE2s digest over the build parameters and the rows, for the application to store beside the rows and compare at start. Tests: `test_guard_review` (K-6), `test_guard_tables_survive_storage`, the damage events of the harness |
| K-7 | Low | **The pump example answered questions before it knew who asked.** It said `unknown tool` or `invalid_args` before it checked the right, which tells a stranger what the device has; it ignored `meta.idem` and unknown `meta` keys instead of refusing them; a withdrawal with `meta` it did not know was carried out | **Fixed** in `c/examples/nano_pump.c`: the right is checked first (as a dry run) and the fault in the request is said last; `meta` it cannot honour is answered `unsupported`; a withdrawal takes only `dry`. An example, so no unit test; `make example` runs these cases and prints the answers |

## Limits that remain

- **Three intended differences with the reference.** A chip holds chains of at most 4 rights,
  counts whole numbers only (a fraction is refused, a bound from 2^53 makes the right unusable)
  and sums at most 4 arguments per right. Each one refuses more than the reference, never less.
- **The clock must not go backward**, and the application must write a changed table to storage
  before it starts the tool or answers. The core cannot check either; `nano_pump.c` shows both.
- **Storage is the application's.** The digest detects damage and half-written tables. It is not
  a key: someone who can write the chip's flash can also write a matching digest.
- **A Nano message of 512 bytes holds one right with a budget** (about 250 bytes), not a chain of
  two. A device that takes rights that were passed on needs larger messages.
- **Approvals, withdrawals and receipts are Ed25519 signatures**, not hybrid or post-quantum.
- **Not yet run on a real chip.** Sizes and stack were measured with the compiler and under QEMU
  (about 10 kB of flash, 5 kB of stack, 3.9 kB of RAM for 8 + 8 rows and the receipt buffer); a
  test on an ESP32 or RP2040 with real flash is open.
- A receipt is as strong as the device's key and its clock. It is not a qualified electronic
  signature, seal or time stamp. The pump is an example, not a medical device and not a safety
  function of a machine.
- This is not an external audit. That stays the last step of the roadmap.

## Reproduce

    cd c
    make test CFLAGS="-O2 -Werror"                # 17,087 checks, the story of 60 steps among them
    make example                                  # lamp, freezer, dosing pump
    make clean && make test example CFLAGS="-O1 -g -fsanitize=address,undefined -fno-sanitize-recover=undefined"
    make clean
    make fuzz CC=clang && PYTHONPATH=../python python3 fuzz/gen_seeds.py fuzz/corpus
    build-fuzz/fuzz_guard -max_total_time=420 fuzz/corpus/guard

    cd .. && pip install cryptography pytest && make -C c build/libaxl.so
    AXL_FUZZ=20000 PYTHONPATH=python python -m pytest -q c/tests/test_differential.py   # 63 tests
    cd python && PYTHONPATH=. python -m pytest -q                                       # the whole suite
