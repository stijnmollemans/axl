---
name: security-change
description: Use when a change touches a security property - handshakes, keys, signatures, capability checks, budgets, approvals, withdrawals, receipts, the replay window, limits on size or time, or the handling of text from outside.
---

# A change to security

1. Write the test first. It must fail on the code as it is and pass after the change. Put it with
   the regression tests (`python/tests`, and `c/tests/test_axl.c` when the C core is touched).
2. Never loosen a check to make something work. If a check is in the way, the design is wrong:
   stop and write that down as an open question in the intent.
3. Compare secrets in constant time (`hmac.compare_digest`, `axl_ct_equal` in C). Check every
   length before use.
4. A stranger learns nothing: before the peer is known, a failure closes the connection without
   a reason. Error text that names a key, a token or a path stays on this side.
5. Text that came from outside stays marked `$untrusted`, also in error messages.
6. No new mandatory dependency, no cryptography in assembly, no edits in `c/third_party`.
7. A finding from an audit keeps its id (for example R-C6) in the test name and in the commit.
8. Record the change in CHANGELOG.md, and in the audit report in `docs/audits` when it answers a finding.

Before you report, run this and include its output:

```sh
cd python && python -m pytest -q tests/test_audit_2026_12_19.py tests/test_audit_round2.py tests/test_guard.py | tail -1
bandit -r python/volmandaat -ll | tail -3
make -C c test CFLAGS="-O1 -g -fsanitize=address,undefined -fno-sanitize-recover=all" LDLIBS="-fsanitize=address,undefined" BUILD=build-san | tail -1
```
