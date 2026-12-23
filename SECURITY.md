# Security policy

Volmandaat is a security protocol, so we take reports seriously and handle them quickly.

## Supported versions

| Version | Supported |
| --- | --- |
| 1.0.0 and newer (main) | Yes |
| 1.0.0rc1 | No: update, the audit of 2026-12-22 found faults in it |
| 0.x | No |

Volmandaat is experimental. Do not use it for safety-critical systems until an external audit is done.
Use is at your own risk: see [DISCLAIMER.md](DISCLAIMER.md).

## Reporting a vulnerability

**Do not open a public issue for security problems.**

Report privately through GitHub:
[report a vulnerability](https://github.com/stijnmollemans/volmandaat/security/advisories/new)
(GitHub private vulnerability reporting; the same form is behind **Report a vulnerability** on the
**Security** tab of this repository).

Please include:
- the affected component (spec section, Python module, C file) and version or commit
- a minimal reproducer or proof of concept
- the impact you expect (for example: identity spoofing, replay, crash, key leak)

## What to expect

| Step | Target time |
| --- | --- |
| Acknowledgement | within 72 hours |
| First assessment | within 7 days |
| Fix or mitigation for high severity | within 30 days |

We credit reporters in the release notes unless they prefer to stay anonymous.

## Scope

In scope: the specification (SPEC.md), the reference implementations in this repository, and the
example code. Out of scope: third-party libraries (report those upstream), and deployments by others.

## Security design summary

- Noise `25519_ChaChaPoly_BLAKE2s`, one fixed suite per security mode, no negotiation and so no
  downgrade. The user chooses the mode (SPEC §5.5): classic; hybrid (X25519 + ML-KEM-768, `*hfs`
  patterns); or post-quantum (ML-KEM-1024, `pq*` patterns, with ML-DSA-87 signatures next to
  Ed25519 on identities and tokens). Hybrid and post-quantum are for Core and Full
- Channel-bound, role-bound `hello` against man-in-the-middle and reflection
- Datagram mode with explicit counters and a replay window
- Early data limited to `hello` and `discover`
- Signed, attenuable capability tokens, optionally bound to one device (`rsc`)

Past reviews:
- [docs/audits/2026-12-22-rc1-audit.md](docs/audits/2026-12-22-rc1-audit.md):
  internal, AI-assisted audit of the whole of 1.0.0rc1 by five reviewers that had not written it
  (73 findings: 9 high, 30 medium, 33 low, 1 note; 72 fixed, 1 fixed in part; 16 faults
  in the first version of the repairs, all fixed). Not an external audit.
- [docs/audits/2026-12-20-c-guard-audit.md](docs/audits/2026-12-20-c-guard-audit.md):
  internal, AI-assisted audit of what v0.8.0 adds: budgets, approval of one action, withdrawing
  a right and signed receipts in the C core for chips (7 findings: 1 high, 1 medium, 5 low;
  5 fixed, 1 fixed in part, 1 stated as a limit). The high one was older than this work: the C
  core since v0.3.0 did not apply a bound (`lim`) to an argument whose name begins with `$` or
  `~`. Not an external audit.
- [docs/audits/2026-12-20-certainty-audit.md](docs/audits/2026-12-20-certainty-audit.md):
  internal, AI-assisted audit of what v0.7.0 adds: budgets, approval of one action, withdrawing
  a right and signed receipts (19 findings: 2 high, 4 medium, 6 low, 7 informational; 15 fixed,
  1 fixed in part, 3 stated as limits or notes). Not an external audit.
- [docs/audits/2026-12-19-compaction-audit.md](docs/audits/2026-12-19-compaction-audit.md):
  internal, AI-assisted audit of what v0.6.0 adds: the hybrid handshake in the C core, the
  pre-shared key, reopening a channel with a ticket and the classic listener (23 findings, none
  critical or high, 22 fixed and 1 design limit stated). Not an external audit.
- [docs/audits/2026-12-19-post-quantum-audit.md](docs/audits/2026-12-19-post-quantum-audit.md):
  internal, AI-assisted audit of the hybrid and post-quantum code of v0.5.0 (6 findings, fixed).
  Not an external audit.
- [docs/audits/2026-12-19-internal-audit-round-2.md](docs/audits/2026-12-19-internal-audit-round-2.md):
  second internal, AI-assisted round on the fixed code, by two reviewers that had not seen the first
  round (29 findings, none critical or high, all fixed; CodeQL results listed). Not an external audit.
- [docs/audits/2026-12-19-internal-audit.md](docs/audits/2026-12-19-internal-audit.md): internal,
  AI-assisted audit of v0.4.0 (17 findings, fixed; reproducible checks in CI). Not an external audit.
- [docs/security-review-2026-12-19.md](docs/security-review-2026-12-19.md): first review (v0.1.1).

Continuous checks: `.github/workflows/security.yml` (sanitizers, fuzzing, static analysis),
`codeql.yml` (its results are also printed in the public job log) and `scorecard.yml`. Every action
is pinned to a commit. Each audit report has a tag (`audit-*`, listed in `docs/audits/TAGS`).
