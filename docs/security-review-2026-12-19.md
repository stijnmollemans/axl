# Security review — 2026-12-19

Scope: Python reference implementation v0.1.0 (cbor, message, noise, token, session, demo) and SPEC.md.
Method: independent code review with reproducers, checked against the Noise Protocol Framework rev 34,
RFC 8949 §4.2.1, the CBOR CDE draft (draft-ietf-cbor-cde-13), UCAN 1.0-rc.1 and WireGuard practice.
Every finding has a regression test in `python/tests/test_review_fixes.py`.

| # | Severity | Finding | Fix |
| --- | --- | --- | --- |
| 1 | High | `hello` could be reflected back to its sender (same signed data on both sides) | Sign label + role byte + handshake hash + Noise static key; reject own key |
| 2 | High | One lost/reordered UDP packet broke the channel (implicit nonces) | Datagram mode: explicit 8-byte counter + 2048-entry replay window |
| 3 | High | 0-RTT payloads (IK/KK/K/N first message) replayable | Only `hello`/`discover` allowed as early data (`accept_early`); `meta.seq` for one-way reports |
| 4 | High | Type confusion in tokens crashed the device (`"90"`, int target, garbage CBOR) | Full schema check; every failure is a `TokenError`; demo never crashes on one packet |
| 5 | Medium | CBOR keys `1`/`true`/`1.0` merged in Python | Map keys restricted to int, text, bytes |
| 6 | Medium | `v: true`, `v: 1.0`, negative op codes accepted | Strict `int` types, op range check |
| 7 | Medium | Text form lossy (nested int keys, `$untrusted` collision, fractional time, NaN) | Text-only nested keys, `~` escape for `$`/`~` keys, whole-second time, finite floats |
| 8 | Medium | Lenient base64 | Canonical base64url only |
| 9 | Medium | Noise: no failed state, bare `ValueError` on low-order points, no size limit, one-way not enforced | `failed` flag, `NoiseError` everywhere, 65535 limit, one-way enforced, keys checked at start |
| 10 | Medium | Malformed tokens crashed or slipped through | Schema validation |
| 11 | Medium | Token valid at every device of the same owner (confused deputy) | Optional `rsc` (device key), random `nce` |
| 12 | Medium | `accept_hello` crashed on malformed input; identity not tied to Noise key | Input validation; Noise static key in signed data |
| 13 | Low | Profile limits did not fit Noise / framing limits | Core/Full 65519 B, Nano 512 B |
| 14 | Low | `err`, `cap` shapes and duplicate JSON keys not validated | Validated |
| 15 | Low | Demo lamp accepted any argument | Argument whitelist with types |

Not yet addressed: token revocation, external audit, constant-time review of the C implementation (planned).
