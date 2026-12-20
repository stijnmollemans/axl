# AXL audit on budgets, approvals, withdrawals and receipts — 2026-12-20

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
| Audited | What v0.7.0 adds: budgets (`bud`), approval of one action (`apr`, `ext.apr`), withdrawing a right (`axl.revoke`) and signed receipts (`meta.rcpt`); SPEC §5.9 to §5.12 |
| Baseline | The working tree before the first commit of this work. It was not committed separately, so there is no baseline hash; every confirmed finding is kept as a regression test instead |
| Fixes | The commit that adds this report (see `git log -- docs/audits/2026-12-20-certainty-audit.md`) |
| Auditor | Claude Fable 5.2 (AI), for Stijn Mollemans |
| Result | 19 findings: 0 critical, 2 high, 4 medium, 6 low, 7 informational. 15 fixed in code or documentation, each code fix with a regression test; 1 fixed in part, the rest stated as a limit; 3 are limits or notes, now written down |

## Why this work was done

A comparison with other protocols ([landscape-2026-12-20.md](../landscape-2026-12-20.md)) showed
four everyday cases that almost none of them solve on the device itself: stopping a stolen right,
a second signature on one exact action, a budget over many calls, and a receipt a third party can
check. AXL 0.7 adds all four. They are security features, so they were reviewed before they were
published.

## Scope

| Area | Files |
| --- | --- |
| Specification | `SPEC.md` §5.2 (new fields), §5.9 to §5.12 |
| Tokens | `python/axl/token.py`: fields `bud` and `apr`, `chain_terms`, `chain_links`, the `terms` flag of `verify_chain` |
| Guards | `python/axl/guard.py`: approvals, receipts, withdrawals, the three bounded tables and their files |
| Host | `python/axl/bridge.py`: `ToolHost._verify`, `_revoke`, `_call`, `_call_meta`, `_plan`, the `Door` |
| Tests | `python/tests/test_guard.py`, `python/examples/scenarios.py` (scenarios 18 to 21) |

Out of scope: the C core (it does not implement these features; it refuses a token that carries
`bud` or `apr`, which was checked), the cryptographic library, everything audited before.

## Method

1. **One independent review** of the new code by a reviewer run that had not written it. It read
   the code, wrote a proof of concept for each suspicion, and separated what it could reproduce
   (11 reports) from what it only suspected by reading (5 reports). One of the 11 held four
   small points; they are numbered separately below, which gives 19.
2. **Attack tests**, kept as regression tests: a holder that fills the device's tables through
   throw-away keys, a disk that cannot be written, a dry run of an irreversible act, numbers that
   no message can carry, a verifier that does not know the new rules, a side door with its own
   root.
3. **Concurrency.** The reviewer ran 60 threads against one budget of 10 calls and against one
   approval: exactly 10 calls and exactly 1 call ran.

## What held

The reviewer found no way to exceed a budget (delegation, sibling chains, plans with `each`,
repeated answers, dry runs, booleans, NaN, infinity, negative and hidden amounts), no way to run
a call without the required approval or to use an approval twice or for another call, agent or
device, no confusion between tokens, approvals, receipts, withdrawals and `hello` signatures, no
way for someone without standing to withdraw a right, and no way to make a withdrawn right work
again through a remembered chain, a stored answer, `discover` or the MCP gateway.

## Findings

| # | Severity | Finding | Status |
| --- | --- | --- | --- |
| G-1 | High | **Any holder could fill the list of withdrawn rights.** Room was charged to "the signer's own token", but a holder can make such tokens for free: delegate to a throw-away key and let that key withdraw its own token. After 4,096 records (3 seconds) the owner's withdrawal of a stolen right was answered `unavailable` and the right kept working; an honest issuer with one earlier record lost its own right through the rule that was meant to make room. A chain that could never be used also took room | **Fixed.** Room is now bounded beneath every token (256, 64, 16, 4 by depth), whoever signs. When there is no room beneath a token, that token itself is withdrawn in place of the records beneath it, so a flood only costs the subtree it comes from. The owner's records count against no token and have a reserved quarter of the list. A token is never withdrawn because someone else's records filled the list. A chain must be usable (narrowing checked). Tests: `test_throw_away_holders_cannot_fill_the_withdrawal_list`, `test_a_deep_holder_only_loses_its_own_branch`, `test_an_honest_issuer_is_never_collapsed_by_someone_elses_records`, `test_a_chain_that_could_never_be_used_takes_no_room` |
| G-2 | High | **The same trick filled the budget table and the table of used approvals.** A holder delegated 4,096 tokens to itself, each with a budget of one call, or named its own key as approver and signed its own approvals for a day. Every other budgeted or four-eyes call was then answered `unavailable` | **Fixed** with the same room rule in both tables. Tests: `test_delegated_budgets_cannot_fill_the_table_for_others`, `test_self_made_approval_rules_cannot_fill_the_table_for_others` |
| G-3 | Medium | **A withdrawal was lost when the state file could not be written, and a retry reported success.** Memory was changed first; the error escaped as `internal` without a log entry; the retry found "already withdrawn"; after a restart the right worked again. The same order of steps could use up an approval for a call that never ran | **Fixed.** A change that cannot be saved is undone and answered `unavailable`, with a log entry; an approval is released again if the budget cannot be saved. The directory is synced as well. Test: `test_a_change_that_cannot_be_saved_is_undone_and_refused` |
| G-4 | Medium | **A dry run of `axl.revoke` carried out the withdrawal**, which cannot be taken back, while the sentence form told the supervising person that nothing would happen | **Fixed.** `meta.dry` checks record and chain and stores nothing; every other `meta` key is refused on this tool. Test: `test_a_dry_run_of_a_withdrawal_withdraws_nothing` |
| G-5 | Medium | **`verify_chain` used on its own accepted a right with a budget or an approval rule and enforced neither.** A program built on that function alone would wave such rights through | **Fixed.** `verify_chain` refuses such a chain unless the caller states that it enforces the rules itself (`terms=True`, as `ToolHost` does). SPEC §5.2 makes it a rule for every verifier. Test: `test_a_verifier_that_does_not_enforce_the_rules_refuses_the_right` |
| G-6 | Medium | **Receipts did not name one run.** A retry that asked for a receipt the first call had not asked for got a new one with a later time, any number of times; two runs of the same call in one second without a log gave identical receipts; `verify_receipt` with arguments but no tool name checked nothing about the call | **Fixed.** A call with `meta.idem` gets its one receipt when the tool has run, kept with the stored reply; every receipt holds 12 random bytes; tool name and arguments must be given together. That a receipt covers the whole result, also with `meta.pick`, is now stated in SPEC §5.12. Tests: `test_a_retry_gets_the_same_receipt_byte_for_byte`, `test_two_runs_of_the_same_call_have_different_receipts` |
| G-7 | Low | Numbers that no message can carry (10^400 or 2^64 from an earlier plan step, a budget of 2^64) raised unexpected errors, answered `internal` without a log entry, in one case after a tool had run | **Fixed.** They are refused as `over_budget` or `invalid_args` with a log entry; a receipt that cannot be made never undoes a finished call. Test: `test_numbers_no_message_can_carry_are_refused_not_crashed_on` |
| G-8 | Low | The log entry of a withdrawal named the peer that delivered it, not who signed it, and the signed record was kept nowhere | **Fixed.** The entry holds the signer and the record itself. Test: `test_the_log_keeps_who_withdrew_and_the_signed_record` |
| G-9 | Low | A dry run of a plan checked every step alone, so a plan whose steps together exceed a budget passed its dry run | **Fixed.** A dry run adds the steps up. Steps whose arguments depend on earlier results are still reported as `partial`. Test: `test_a_dry_run_of_a_plan_adds_the_budget_up` |
| G-10 | Low | Through a side door with its own root (`Door`), the owner's withdrawals were refused, and the door's root could fill the list without limit | **Fixed.** The owner's withdrawals are taken in through every door; records under a door's root do not use the reserved room. Test: `test_withdrawals_through_a_side_door` |
| G-11 | Low | In the post-quantum mode an approval, a withdrawal and a receipt are still Ed25519 signatures. A forged approval there would let a four-eyes call through | **Fixed in part.** A right that needs an approval is refused on a post-quantum channel. A forged withdrawal can only take rights away and a forged receipt changes nothing on the device; both are stated as limits (SPEC §5.10, §16). Test: `test_the_post_quantum_mode_refuses_a_right_that_needs_an_approval` |
| G-12 | Low | The state files are written by one process. Two hosts on one state directory would overwrite each other's counts | **Stated** in the guide: one host per state directory. The file is replaced atomically and the directory synced |
| G-13 | Info | `discover` with a withdrawn right answered `denied` instead of `revoked` | **Fixed.** Test: `test_discover_says_that_a_right_was_withdrawn` |
| G-14 | Info | The A2A gateway could not keep the tables across a restart | **Fixed** (`state` argument) |
| G-15 | Info | Code cited SPEC §5.9 to §5.12 before they were written; the new error codes were not in the list | **Fixed** (the sections and the list exist) |
| G-16 | Info | Sums used 28 significant digits, so absurdly large budgets could lose small amounts | **Fixed.** Sums are exact fractions; a budget is below 2^64 |
| G-17 | Info | A call in the microseconds around a token's expiry can pass the validity check and the withdrawal check with different clocks | **Accepted.** Both checks refuse from the next call on |
| G-18 | Info | An approval is bound to the call, the caller and the device, not to a token; the `over_budget` text shows a helper what is left of the budget above it | **Stated** in SPEC §5.10 |
| G-19 | Info | Single use and withdrawal by hash rely on the Ed25519 library refusing altered signatures (`S + L`). The one used here does | **Noted** for the C core, which must refuse them too when it gets these features |

## Limits that remain

- These four features exist in the Python reference only. A Nano device refuses a right with a
  budget or an approval rule and keeps no list of withdrawn rights.
- A device that is offline cannot hear a withdrawal. Short lifetimes stay the first defence.
- A budget is counted per device. Bind the right to one device (`rsc`) when it must hold overall.
- A receipt is as strong as the device's key and its clock. It is not a qualified electronic
  signature or time stamp.
- Without a state directory the tables live in memory and a restart empties them.

## Reproduce

    cd python && pip install cryptography pytest
    PYTHONPATH=. python -m pytest -q tests/test_guard.py          # 55 tests, one or more per finding
    PYTHONPATH=. python examples/scenarios.py                     # 21 scenarios, 170 checks
    PYTHONPATH=. python -m pytest -q                               # the whole suite
