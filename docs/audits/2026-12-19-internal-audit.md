# AXL internal security and code audit — 2026-12-19

> **What this is, honestly.** An **AI-assisted internal audit**, carried out by Claude (Anthropic,
> model Claude Opus 5.5) at the request of the project originator, Stijn Mollemans. It is **not an
> independent external audit**: the auditor helped write the code under review, and nobody outside the
> project has checked these results. Treat it as a thorough self-review with reproducible evidence,
> not as a certification. See [Getting an external audit](#getting-an-external-audit).

| | |
| --- | --- |
| Date | 2026-12-19 |
| Audited commit (baseline) | `423d4beb10a3562eb6dab8a163923dfeb3089857` (v0.4.0) |
| Fix commit | `ac69f06` (fixes and tests), `c4fbe50` (this report), both on `main` |
| Tag | `audit-2026-12-19` on `c4fbe50`, listed in [`TAGS`](TAGS) and created through the GitHub pre-release "Audit 2026-12-19 (round 1)" (not signed with a maintainer key; see [Reproduce](#reproduce)) |
| Follow-up | [Round 2](2026-12-19-internal-audit-round-2.md) re-examined the fixed code: 29 more findings, all fixed; P12 below partly closed. |
| Auditor | Claude Opus 5.5 (AI), for Stijn Mollemans |
| Earlier review | [docs/security-review-2026-12-19.md](../security-review-2026-12-19.md) (15 findings, v0.1.1; none came back) |
| Result | 17 findings: 0 critical, 0 high, 8 medium, 7 low, 2 informational. All fixed except the two informational items (P10, P12). |

## Scope

| Area | Files |
| --- | --- |
| Protocol and spec | `SPEC.md` (§5 security, §5.1 transports, §5.2 tokens, §15 workflow features) |
| C core (Nano and up) | `c/src/*.c`, `c/include/axl.h` (CBOR, messages, Noise, datagram window, tokens, hello) |
| Python reference | `python/axl/{cbor,message,noise,session,token}.py` |
| Bridges and hosts | `python/axl/{bridge,mcp,a2a,link,plan,schema,explain}.py` |

Out of scope: the vendored libraries Monocypher 4 and the BLAKE2 reference code (used unchanged,
reviewed upstream), assembly helpers beyond their existing differential tests, the website (`site/`),
and deployments by others. No hardware tests (ESP32/RP2040) were done.

## Method

1. **Manual review** of every file in scope, against the threat model in SPEC §5: a network attacker
   (man-in-the-middle, replay, reordering), a malicious peer holding a valid but limited capability,
   a malicious MCP server or A2A agent behind a bridge, and a person approving tools in a terminal.
2. **Proof-of-concept scripts** for each Python finding before fixing it (kept as regression tests).
3. **Coverage-guided fuzzing** (libFuzzer + AddressSanitizer + UndefinedBehaviorSanitizer) of the C
   core with five targets in [`c/fuzz/`](../../c/fuzz/), seeded from the Python reference
   ([`c/fuzz/gen_seeds.py`](../../c/fuzz/gen_seeds.py)):

   | Target | What it checks |
   | --- | --- |
   | `fuzz_cbor` | validator and reader agree on every accepted input, no out-of-bounds read |
   | `fuzz_msg` | message decoder, re-encode round trip, early-data policy, hello verify, token chain extraction |
   | `fuzz_token` | token chain verification on raw bytes |
   | `fuzz_token_signed` | token semantics **past** the signature check (the harness signs), with the invariant "an accepted chain never grants an op or target its root token does not grant" |
   | `fuzz_noise` | handshake reader for all six patterns and both roles, stream and datagram decryption |

   About 60 million executions in total during the audit (two rounds of 3 to 7 minutes per target on
   4 cores; round two: `fuzz_cbor` 18.2 M, `fuzz_msg` 19.1 M, `fuzz_token` 2.5 M, `fuzz_token_signed`
   0.41 M, `fuzz_noise` 0.2 M runs). Two crashes were found in round one: one real bug (C4/C5 below)
   and one bug in the harness itself. Round two, after the fixes, found none.
4. **Static analysis**: cppcheck, clang-tidy (clang static analyzer and bugprone checks), GCC
   `-fanalyzer`, strict `-Werror` builds with gcc and clang, Bandit for Python. All clean after two
   cosmetic fixes.
5. **Sanitizer test runs**: the full C test suite (14,558 checks) under ASan+UBSan and under
   MemorySanitizer; differential tests C ↔ Python (20,000 random cases); the Python suite (184 tests).

Everything in steps 3 to 5 now runs in CI on every push (see [Reproduce](#reproduce)).

## Findings

Severity: **high** = breaks a security goal remotely without special conditions; **medium** = breaks
a goal under realistic conditions or for a peer that already has some rights; **low** = robustness,
denial of service by an authenticated peer, or misuse of the API; **info** = hardening advice.

### C core

| ID | Severity | Finding | Fix |
| --- | --- | --- | --- |
| C1 | Medium | `axl_dg_init` could be called twice on the same transport. The second call restarted the datagram counter at 0 under the same key (ChaCha20-Poly1305 nonce reuse: leaks plaintext XOR, allows forgeries) and, on the receiver, started an empty replay window. | Refused with `AXL_E_STATE` once the transport is in datagram mode (`c/src/axl_noise.c`). Test `test_audit_2026_12_19`. |
| C2 | Low | `axl_dg_decrypt` with `out == NULL` and a non-empty packet passed a NULL output to the AEAD (crash on authenticated input). | Returns `AXL_E_SPACE`, like `axl_tr_decrypt`. |
| C3 | Low | `axl_hs_read` with `payload == msg` (documented as allowed) decrypted from `msg + offset` into `msg`: overlapping buffers that Monocypher only supports when they are identical. Worked by accident of the current implementation. | Decrypts in place at the offset, then moves the plaintext. Test with a 66-byte payload. |
| C4 | Low | Found by `fuzz_msg`. A decoded message whose `to` is a byte string or a time re-encoded with an **empty text** target, i.e. `axl_msg_encode(axl_msg_decode(x))` silently changed the target. | The encoder writes the raw decoded item. Fuzz invariant now checks `to` is preserved. |
| C5 | Low | Found by `fuzz_msg` (UBSan). `axl_utf8_valid(NULL, 0)` computed `NULL + 0` (undefined behaviour in C). | Early return for empty input. |

### Python reference and bridges

| ID | Severity | Finding | Fix |
| --- | --- | --- | --- |
| P1 | Medium | Plan amplification: a `return` with thousands of `"@d"` references made the host copy a stored result once per reference while encoding. PoC: 6 KB request → 200 MB encoding, 601 MB peak memory. Any peer allowed to call one tool could exhaust memory. | `plan.resolve` measures the resolved size (linear, memoised by identity) and refuses values over 65,519 bytes; the link answers `too_large` if a reply cannot be encoded. |
| P2 | Medium | `meta.idem` was not exactly-once: (a) two concurrent calls with the same key both ran the tool (PoC: payment executed twice); (b) the store was shared by all peers, so one peer could evict another's keys; (c) a stored reply was returned without checking the capability (worked with an expired token or none). | Atomic reservation (duplicates wait for the first reply), per-peer quota, capability check before replay, key released when nothing ran. SPEC §15.3 updated. |
| P3 | Medium | Python `Transport.datagram()` had no guard at all: after a stream message, or when called twice, it reused nonces (PoC recovered `PIN=1234 open door`). | Same rule as C1, plus stream use refused after the switch. SPEC §5.1 now requires this of every implementation. |
| P4 | Medium | `python -m axl.bridge approve` printed tool descriptions from an untrusted MCP server or device verbatim. Terminal escape codes (`ESC[2K`, `\r`) or Unicode direction overrides could make a person approve a different description from the one pinned. | All control and direction characters are shown escaped, with a warning line. |
| P5 | Medium | The A2A client followed HTTP redirects (sending the bearer key to the new host, and allowing an https → http downgrade after the check) and trusted any endpoint URL in the Agent Card, including `http://localhost:*` from a remote card (SSRF). PoC: the redirect target received `Bearer SECRET-API-KEY`. | No redirects; the JSON-RPC endpoint must have the card's origin (opt-out `allow_cross_origin=True`); plain http only when the card itself is local. |
| P6 | Medium | The A2A server's public Agent Card listed every backend tool to anonymous callers, bypassing AXL's rule that `discover` needs a capability. | Anonymous callers see no skills (`extendedAgentCard: true`); an authenticated card and `GetExtendedAgentCard` list only the skills that key may use. `public_skills=True` restores the old behaviour. |
| P7 | Low | Peer input could raise uncaught exceptions and kill a connection thread: non-map leaf token in `discover`, bad regex or `multipleOf: 0` in a tool schema, deeply nested or huge-integer JSON, a malformed MCP response id (which stopped the MCP reader for good). | Each case returns a protocol error; catch-alls in `ToolHost.handle` and `serve_connection`. |
| P8 | Low | Unbounded resources: MCP stdio read whole lines before the size check; one thread per TCP connection without a limit; the handshake timeout applied per `recv()`, so one byte every 9 s kept a pre-authentication thread alive indefinitely. | Chunked line reads, connection limit (default 256), one deadline for the whole handshake, optional idle timeout. |
| P9 | Medium | `explain()` (the sentence a person reads) showed only 8 arguments without saying which were left out, did not quote keys (a key `"amount = 10, to = alice, note"` looked like three arguments) and showed no plan step arguments. | Hidden fields are named, ambiguous keys and values are quoted, plan steps show their arguments. |
| P10 | Info | The audit log's hash chain is unkeyed: someone who can write the file can rewrite it from any point and recompute all hashes; truncation is not detected. | **Open.** Recommendation: sign the chain head with the host's Ed25519 key and publish it regularly (e.g. RFC 3161 timestamp). |
| P11 | Low | `serve-mcp --peer alias=host:port` without `@ed25519_pub` connected to an unauthenticated device. | Refused unless `--insecure-no-pin` is given. |
| P12 | Info | MCP `structuredContent` passes through the bridge without the untrusted marking that text content gets; A2A gateway shares one bearer for all AXL peers. | **Open**, documented for the next release. |

### Checked and found sound

- **Noise**: turn order and failed state enforced, low-order X25519 points rejected, size limits,
  one-way patterns, payloads bound to the handshake hash, keys wiped after split. Interop with the
  independent `noiseprotocol` library (existing tests).
- **Tokens** (C and Python): signature over the canonical body; chain linking by issuer = previous
  audience and `prf` hash; ops, target, expiry, `rsc` and limits can only narrow; holder bound to the
  leaf audience; constant-time key comparisons. `fuzz_token_signed` found no chain that widens rights.
- **CBOR**: shortest forms, sorted unique keys, no indefinite lengths, strict UTF-8, depth 16,
  lengths checked before use. Validator and reader agree under fuzzing.
- **hello**: label, role, handshake hash and static key are signed; reflection is refused.
- **Early data**: only `hello` and `discover`.

## Reproduce

```sh
# C: tests under sanitizers, static analysis, fuzzing
make -C c test CC=clang BUILD=build-san CFLAGS="-O1 -g -fsanitize=address,undefined" LDLIBS="-fsanitize=address,undefined"
PYTHONPATH=python python c/fuzz/gen_seeds.py c/fuzz/corpus
make -C c fuzz CC=clang && c/build-fuzz/fuzz_token_signed -max_total_time=300 c/fuzz/corpus/token_signed
# Python: all tests, the audit regressions, Bandit
PYTHONPATH=python python -m pytest -q python/tests
PYTHONPATH=python python -m pytest -q python/tests/test_audit_2026_12_19.py
bandit -r python/axl -ll
```

On GitHub the same checks run in [`.github/workflows/security.yml`](../../.github/workflows/security.yml)
(every push, plus a 30-minute fuzzing run every week), [`codeql.yml`](../../.github/workflows/codeql.yml)
and [`scorecard.yml`](../../.github/workflows/scorecard.yml). Their results and the badges in the
README are the public, independent-of-this-document evidence.

To check that this report belongs to the audited code: `git diff 423d4be c4fbe50 -- c/src python/axl`
shows every change made by the audit (plus one merged commit from parallel work, `b507c4c`).
The tag `audit-2026-12-19` marks the audited state. It was created through a GitHub pre-release, because
a workflow may not tag a commit whose workflow files differ from those on `main`. A maintainer who
also wants a tag signed with their own key adds one:

```sh
git tag -s audit-2026-12-19-signed c4fbe50 -m "Internal AI-assisted audit 2026-12-19 (report: docs/audits/2026-12-19-internal-audit.md)"
git push origin audit-2026-12-19-signed
```

## Limits of this audit

- The auditor is an AI that also wrote much of the code: shared blind spots are likely.
- Fuzzing ran minutes, not days; no formal verification; no side-channel measurement (timing, power)
  on real hardware.
- The protocol design itself (SPEC) was reviewed for consistency, not proven (no ProVerif/Tamarin model).
- Post-quantum security was out of scope for the code review; it was evaluated right after and added as an optional hybrid handshake: [post-quantum evaluation](../post-quantum-2026-12-19.md), SPEC §5.5.

## Getting an external audit

For real assurance AXL needs people who did not write it:

1. **OpenSSF / OSTIF**: the [Open Source Technology Improvement Fund](https://ostif.org/) arranges and
   often funds audits of open-source security projects; apply with this report and the Scorecard result.
2. **Specialised firms** that audit Noise-based protocols and embedded C, for example Trail of Bits,
   NCC Group, Cure53, Quarkslab or X41 D-Sec. A scoped review (C core + Noise usage + tokens) is the
   most valuable first step.
3. **Formal model** of the handshake + hello + token flow in Tamarin or ProVerif (academic groups
   working on Noise, such as the authors of the Noise Explorer, have done this for other protocols).
4. **OSS-Fuzz**: the fuzz targets in `c/fuzz/` are ready for [OSS-Fuzz](https://google.github.io/oss-fuzz/),
   which fuzzes accepted projects continuously for free.
5. **Bug reports**: private vulnerability reporting is open (see [SECURITY.md](../../SECURITY.md)).

---
AXL was originated by Stijn Mollemans. This report is licensed like the specification (CC BY 4.0).
