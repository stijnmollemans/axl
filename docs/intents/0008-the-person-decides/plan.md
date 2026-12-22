# Plan: the person decides

From [spec.md](spec.md).

## Files

| File | Change |
| --- | --- |
| `SPEC.md` | §3 strict types, §5.10 deputies, §7.2 the person as a party, §10 what is fixed |
| `python/axl/token.py`, `guard.py`, `bridge.py`, `message.py` | deputies; strict types; `add_tool(raw=True)`; `--person` |
| `c/src/axl_guard.c`, `axl_msg.c`, `c/include/axl.h`, the models, vectors and fuzzer | the same in C |
| `python/axl/desk.py` | the guards of the local page in a class of their own |
| `python/axl/person.py`, `__main__.py` | the screen, the page, the asking side, the command |
| `python/tests/test_person.py`, `test_guard.py`, `test_message.py`; scenarios 34 to 36 | tests |
| `docs/person.md`, `persoon.md`, `personne.md`, the site, README, CHANGELOG, wiki source | text |

## Steps

1. Deputies and strict types: SPEC, Python, C, vectors, differential test.
2. The screen and its tests, then the page, then the bridge.
3. A round of attacks on the screen by its maker, then the scenarios.
4. Guides, site, version 1.0.0 release candidate 1; run every command of CLAUDE.md.

## Risks

- A person signs something else than they read. The screen shows every value, computes the hash from
  what it shows, writes hidden characters out and refuses what is too long.
- The assistant tells the person what to type. Everything that holds the hidden characters is hidden
  with them, also in the report of the day.
- The person's key signs receipts for any call, so a plan can return a made-up decision with a real
  signature under it. The asking side checks the receipt against `person.answer`.
- Asking on until someone tires: budget, eight open questions, a repeated question is the same one.
- The key lies on the person's computer. Whoever reads that file can sign. The guide says so first.

## Proof

- `python -m pytest -q tests/test_person.py tests/test_guard.py tests/test_message.py tests/test_scenarios.py`.
- `test_a_plan_on_the_screen_cannot_forge_a_signed_yes`, `test_a_new_account_number_must_come_from_the_persons_own_source`,
  `test_the_report_is_no_place_to_copy_an_unknown_number_from`, `test_stop_closes_withdraws_and_survives_a_restart`.
- Python and C on generated rights with deputies: `c/tests/test_differential.py -k guard`.
- The demo was driven in Chromium by a script: change, wrong number, right number, yes, stop.
- Not done: use by a person at real work, a real bank or shelf label, an outside review.
