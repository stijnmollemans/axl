# AXL post-quantum audit — 2026-12-19

> **What this is, honestly.** An **AI-assisted internal audit**, carried out by Claude (Anthropic,
> model Claude Fable 5.2) at the request of the project originator, Stijn Mollemans. It is **not an
> independent external audit**: the auditor wrote the code under review on the same day, and nobody
> outside the project has checked these results. Treat it as a careful self-review with reproducible
> evidence, not as a certification. It builds on the
> [internal audit of the core](2026-12-19-internal-audit.md) and uses the same method and severity
> scale.

| | |
| --- | --- |
| Date | 2026-12-19 |
| Audited | The security modes of v0.5.0: hybrid (`*hfs`), post-quantum (`pq*`), ML-DSA-87 signatures, the `security=` choice |
| Baseline | `a784bb5` (first complete version of the post-quantum mode) |
| Fixes | In the commit that adds this report (see `git log -- docs/audits/2026-12-19-post-quantum-audit.md`) |
| Auditor | Claude Fable 5.2 (AI), for Stijn Mollemans |
| Result | 6 findings: 0 critical, 0 high, 0 medium, 5 low, 1 informational. All fixed, each with a regression test. 4 design limits are listed as open. |

## Scope

| Area | Files |
| --- | --- |
| Specification | `SPEC.md` §5.5 (security modes, hybrid and post-quantum handshakes), §5.6 (ML-DSA-87 on `hello` and tokens) |
| Handshakes | `python/axl/noise.py`: `pqNN`, `pqXX`, `pqIK`, `pqKK`, `KemKeyPair`, `MixKeyAndHash`, the existing `*hfs` patterns |
| Identity and rights | `python/axl/session.py` (`hello` with `pqk`/`pqs`), `python/axl/token.py` (`pqk`, `apq`, `pqs`, `PQSigner`, chain rules) |
| Choice and plumbing | `python/axl/link.py` (`security=`, pins), `python/axl/bridge.py` (keys, `--security`, token checks), `python/axl/security.py` |
| Test tooling | `interop/clatter` (Rust peer), `python/tests/test_pq*.py` |

Out of scope: the ML-KEM and ML-DSA implementations themselves (OpenSSL, through the `cryptography`
package, version 50.0.1 here), the C core (it has no hybrid or post-quantum code), the website.

## Method

1. **Design review** against the threat model of SPEC §5 plus two quantum attackers: one who
   records traffic now and decrypts it later, and one who, at some later date, can forge Ed25519
   signatures and break X25519 while a connection is being made.
2. **Cross-implementation test.** The four post-quantum patterns were run against the Rust library
   `clatter` 2.2.0 (an independent PQNoise implementation with the RustCrypto ML-KEM), with Python
   as initiator and as responder: handshake messages, payloads, handshake hash, the peer's static
   key and one transport message in each direction. 8 of 8 combinations agree, on the first run.
3. **Attack tests** written as regression tests (`python/tests/test_pq.py`, 57 tests): mixing modes,
   tampering with every part of every message, truncation, invalid ML-KEM keys, an initiator that
   claims a static key it does not own, stripped or swapped post-quantum signatures, and a forger
   who holds every Ed25519 private key but no ML-DSA key.
4. **Randomised damage.** 400,000 handshakes (two runs of 25,000 per pattern for the four `pq` and
   the four `hfs` patterns) in which one message was truncated, extended, bit-flipped, partly
   zeroed or replaced by random bytes. Every case ended in a clean `NoiseError` or in a channel
   that cannot carry a message; no other exception occurred. A smaller version (360 cases) is part
   of the test suite.
5. **Tools.** Bandit on `python/axl` (no medium or high findings), pip-audit on the Python
   dependency (none), cargo-audit on the Rust peer (see PQ-4), the full Python suite (272 tests),
   the 13 scenarios (87 checks), the C suite (14,558 checks) and the check that the C test vectors
   generated from Python are unchanged.

## Findings

| ID | Severity | Finding | Fix |
| --- | --- | --- | --- |
| PQ-1 | Low | In `pqXX`, `pqIK` and `pqKK` a static key is proven by being able to decrypt, not by a signature, and the last handshake message comes from the responder. Right after the handshake the responder therefore holds an initiator key that is not yet proven. AXL's own link reads the initiator's `hello` first, but code that used `Handshake` directly could send to, or act for, an unproven peer. (The impostor could not read what was sent: the keys depend on the secret it cannot decapsulate.) | `Transport` on such a responder refuses to send, in stream and datagram mode, until one message from the initiator has been decrypted (`peer_confirmed`). SPEC §5.5.2 states the rule. Tests `test_pq1_*`. |
| PQ-2 | Low | A token chain was verified again for every tool in `discover` and for every plan step. With ML-DSA-87 chains that is 6 ms per check: a `discover` over 100 tools with a chain of 8 took 430 ms of CPU per request from one authenticated peer. | Signatures are checked once per token per connection (a bounded set of token hashes); every other rule (time, limits, holder, chain links, `rsc`) is still checked every time. Same request: 57 ms. Test `test_pq2_*`. |
| PQ-3 | Low | `--peer alias=host:port@key+pq_id` accepted pins of any length. A mistyped pin could never match, so the connection failed closed, but with a misleading error. | Pins must be 32 bytes; clear error before any connection. Test `test_pq3_*`. |
| PQ-4 | Low | The Rust test peer pulled in the PQClean bindings through `clatter`'s default features. RustSec lists them as unmaintained (RUSTSEC-2026-0161, RUSTSEC-2026-0162). Test tooling only; nothing of it ships in AXL. | Default features switched off; only ChaCha20-Poly1305, BLAKE2 and the RustCrypto ML-KEM remain. `cargo audit`: no advisories. `Cargo.lock` is committed and CI builds with `--locked`. |
| PQ-5 | Info | The audit log named a peer by its Ed25519 key only. On a post-quantum channel that key alone does not say who called: a refused attempt by someone presenting the same Ed25519 name with another ML-DSA key looked like the real holder's. (Such a peer gets no call through: the leaf token is bound to the holder's pq id, and that check comes before the exactly-once store is consulted.) | Log entries carry `peer_pq` when the peer proved a post-quantum identity. Test `test_pq5_*`. |
| PQ-6 | Low | Found by the test run on GitHub after publication (one job in nine failed): the command line refused a key or pq id that starts with `-`. Keys are written in base64url, so one key in 64 does; argparse then read the key as an option and `issue`, `expose-mcp` stopped with "expected one argument". No security impact (nothing was issued), but a user with such a key could not issue rights, and the test that used fresh keys failed at random. | `--holder`, `--holder-pq`, `--rsc`, `--owner-pub` and `--owner-pq` accept such values. Test `test_keys_that_start_with_a_dash_work_on_the_command_line`. |

### Checked and found sound

- **No downgrade.** The three modes have different protocol names and message layouts; all six
  cross-mode combinations fail before a channel exists (`test_three_modes_never_mix`, scenario 13).
  The mode is configuration, never negotiated.
- **Hybrid.** The ML-KEM secret is mixed into the chaining key next to the X25519 results; `e1` and
  `ekem1` are covered by the transcript hash and encrypted once a key exists; the ML-KEM private key
  is used once.
- **Post-quantum handshake.** Token order and processing follow PQNoise and match `clatter` byte
  for byte. Public keys are validated on receipt (FIPS 203 modulus check, via OpenSSL). Ephemeral
  keys are dropped after use. A wrong ciphertext gives another secret and the next authenticated
  decryption fails. Early data keeps the §5.1 limits.
- **Identity.** The ML-DSA signature in `hello` covers the role, the handshake hash, the Ed25519 key
  and the static key, with its own label and context string; it cannot be moved to another channel,
  identity or role, and a `hello` with our own key is refused. On a `pq` channel a `hello` without
  it is refused, and the link refuses an Ed25519-only pin there.
- **Tokens.** The ML-DSA signature covers everything but the two signatures; the Ed25519 signature
  covers the ML-DSA key, the holder's pq id and the ML-DSA signature, so neither can be stripped or
  swapped alone. With post-quantum signatures required, a forger holding every Ed25519 key fails at
  the root (wrong pq id), in a delegation (wrong issuer key) and as holder (wrong pq id)
  (`test_attacker_with_the_ed25519_keys_cannot_forge_a_pq_token`). A host that does not know its
  owner's pq id refuses every call on a `pq` channel. The longest chain (8 tokens, 60 kB) fits one
  message.
- **Unchanged behaviour.** Classic tokens, `hello` and handshakes produce the same bytes as before
  (C test vectors regenerated and identical; interop with `noiseprotocol` still passes).

## Open design limits (not fixed, stated for the user)

1. **Secrecy of the `pq` mode rests on ML-KEM alone.** That is what the mode is for, and why
   `hybrid` is the recommended one for most users (SPEC §5.5, `docs/security-modes.md`).
2. **In `hybrid`, device keys and, unless `require_pq` is set, identities and rights stay
   classical.** A quantum computer that exists when a connection is made could impersonate a device.
   Recorded traffic stays safe. Users who want more set `require_pq=True` or choose `pq`.
3. **Suite strength.** ML-KEM-1024 and ML-DSA-87 are NIST category 5, but the transcript hash is
   BLAKE2s (128-bit collision resistance) and the suite is not on the CNSA 2.0 list. The `pq` mode
   is not a CNSA 2.0 certification.
4. **Python reference only.** No constant-time or memory-wiping guarantees beyond those of OpenSSL;
   private keys live in Python objects. The C core has no hybrid or post-quantum code yet. One-way
   patterns have no post-quantum form. The first message of `pqXX` shows an ML-KEM public key in the
   clear, which makes AXL post-quantum traffic recognisable.

## Reproduce

```sh
pip install "cryptography>=48" pytest noiseprotocol==0.3.1 bandit pip-audit
cargo build --release --locked --manifest-path interop/clatter/Cargo.toml
cd python
AXL_REQUIRE_PQ=1 PYTHONPATH=. python -m pytest -q tests/test_pq.py tests/test_pq_hybrid.py tests/test_pq_interop.py
PYTHONPATH=. python -m pytest -q                      # everything: 272 tests
PYTHONPATH=. python examples/scenarios.py             # 13 scenarios, 87 checks
PYTHONPATH=. python -m axl.security                   # the three modes measured on your machine
bandit -r axl -ll
(cd ../interop/clatter && cargo audit)
```

On GitHub the cross-implementation test runs in the job `pq-interop` of
[`.github/workflows/python.yml`](../../.github/workflows/python.yml) on every change to the Python
code; Bandit, pip-audit and CodeQL run in `security.yml` and `codeql.yml`.

## Limits of this audit

- The auditor is an AI that wrote the code hours earlier: shared blind spots are likely.
- The design combines standard parts (FIPS 203, FIPS 204, Noise HFS, PQNoise) in a new way. It was
  reviewed, tested and compared with one independent implementation. It was not proven: there is
  no Tamarin or ProVerif model of the handshake together with `hello` and the token rules.
- The hybrid `hfs` patterns have no independent implementation to compare with (the Noise HFS
  extension is a draft, and `clatter`'s hybrid patterns are built differently).
- No side-channel measurement and no test on constrained hardware.

For real assurance see [Getting an external audit](2026-12-19-internal-audit.md#getting-an-external-audit)
in the core audit; the post-quantum design should be part of that scope.

---
AXL was originated by Stijn Mollemans. This report is licensed like the specification (CC BY 4.0).
