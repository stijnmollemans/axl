---
name: wire-change
description: Use when a change touches what travels on the wire or what both ends must agree on - the message fields, a verb, CBOR encoding, a Noise handshake, a capability token, a profile limit or a transport binding.
---

# A change to the wire

Every Volmandaat implementation must produce the same bytes. Follow these in order.

1. Write the change in SPEC.md first, in the section it belongs to, with an example in both the
   binary and the text form.
2. Change the Python reference in `python/volmandaat` and add tests in `python/tests`.
3. Regenerate the test vectors: `PYTHONPATH=python python c/tools/gen_vectors.py > c/tests/vectors.h`.
4. Change the C core in `c/src` until `make -C c test` passes on the new vectors. No malloc, C99,
   and the Nano build (`HYBRID=0`) must still compile.
5. If a model can see the change (a field, a verb, an error code), update PRIMER.md and run
   `python site/build.py`, then `git checkout site/scenarios.json`.
6. An old peer must fail closed: say in SPEC.md what a peer that does not know the change does
   with it, and test that.
7. Add the change to CHANGELOG.md under Unreleased.

Before you report, run this and include its output:

```sh
PYTHONPATH=python python c/tools/gen_vectors.py 2>/dev/null | diff -q - c/tests/vectors.h
make -C c test | tail -1
make -C c test HYBRID=0 BUILD=build-classic | tail -1
cd python && python -m pytest -q | tail -1
```
