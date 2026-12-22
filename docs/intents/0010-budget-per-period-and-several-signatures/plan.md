# Plan: budget per period, several signatures

From [spec.md](spec.md).

## Files

| File | Change |
| --- | --- |
| `SPEC.md` | §5.9, §5.10, §10, §16 |
| `python/axl/token.py`, `guard.py`, `bridge.py`, `person.py`, `explain.py` | the rules, the commands, the asking side |
| `c/src/axl_guard.c`, `c/include/axl.h` | the same on the chip |
| `c/tools/guard_model.py`, `gen_vectors.py`, `c/tests/`, `c/fuzz/fuzz_guard.c` | model, vectors, differential test, fuzzer |
| `python/tests/test_guard.py`, scenarios 37 and 38 | tests |
| `docs/certainty.md`, `zekerheid.md`, the site, README, CHANGELOG, wiki source | text |

## Steps

1. SPEC, then Python with tests, then C with vectors.
2. Random rights and calls through both, until they give the same answer.
3. Fuzzing with sanitizers, an independent review, guides, all checks.

## Risks

- A clock set back opens a period again. The latest period that was seen stays in force.
- One person holds two keys. A device cannot see that; the guide says it.
- A chip without a clock cannot know the period. It already had to refuse rights with an end date.

## Proof

- `python -m pytest -q tests/test_guard.py` and `c/tests/test_differential.py -k guard`.
- `make -C c test`, also without hybrid and with address and undefined-behaviour sanitizers.
- Not done: a run on a real chip with real flash.
