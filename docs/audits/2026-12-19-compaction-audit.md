# AXL audit on compaction — 2026-12-19

> **What this is, honestly.** An **AI-assisted internal audit**, carried out by Claude (Anthropic,
> model Claude Fable 5.2) at the request of the project originator, Stijn Mollemans. It is **not an
> independent external audit**: the code under review was written by the same AI on the same day,
> and nobody outside the project has checked these results. Two separate reviewer runs, which had
> not written the code and were given the code and not its author's conclusions, did the review;
> that reduces shared blind spots, it does not remove them. Treat it as a careful self-review with
> reproducible evidence, not as a certification. It builds on the
> [audit of the core](2026-12-19-internal-audit.md), its
> [second round](2026-12-19-internal-audit-round-2.md) and the
> [post-quantum audit](2026-12-19-post-quantum-audit.md), with the same severity scale.

| | |
| --- | --- |
| Date | 2026-12-19 |
| Audited | What v0.6.0 adds: the hybrid handshake in the C core, the pre-shared key on the classic mode, reopening a channel with a ticket, and the classic listener next to a hybrid or post-quantum one |
| Baseline | `0b571c9` (first complete version of all four) |
| Fixes | `acd119b`, and the commit that adds this report (see `git log -- docs/audits/2026-12-19-compaction-audit.md`) |
| Auditor | Claude Fable 5.2 (AI), for Stijn Mollemans |
| Result | 23 findings: 0 critical, 0 high, 4 medium, 10 low, 9 informational. 22 fixed in code or documentation, each code fix with a regression test; 1 is a design limit, now stated in the specification. 5 design limits are listed as open. |

## Why this work was done

Opening an AXL channel costs 468 bytes in the classic mode, 2,756 in hybrid and 24,264 in
post-quantum. The request was to bring that cost down again, to keep the classic mode open for
small, old and other devices that cannot do more, and to audit the result. The sizes of ML-KEM
keys and ML-DSA signatures are fixed by their standards, so the first contact cannot shrink. What
can shrink is every contact after the first: a channel is now reopened in 128 bytes in every mode.

## Scope

| Area | Files |
| --- | --- |
| Specification | `SPEC.md` §5.5.3 (pre-shared key), §5.5.4 (classic stays available), §5.8 (reopening a channel) |
| Handshakes, Python | `python/axl/noise.py`: `psk` patterns, `NNpsk2`, ticket derivation, the rule that a responder waits for the initiator's first message |
| Tickets and listeners | `python/axl/link.py`: `Tickets`, `_resume`, `_resume_accept`, `connect`, `accept`, `Server` |
| Bridge | `python/axl/bridge.py`: `--psk`, `--resume`, `--classic-listen`, `Door`, the rights cache carried over a reopening |
| C core | `c/src/axl_noise.c`, `c/include/axl.h`: 17 patterns, hybrid (`*hfs`) with the vendored mlkem-native (`c/third_party/mlkem-native`, `axl_mlkem.c`), `axl_hs_set_psk`, `axl_hs_ticket`; `c/src/axl_token.c` |
| Build and tests | `c/Makefile`, `c/CMakeLists.txt`, `c/fuzz/`, `c/tests/`, `.github/workflows/` |

Out of scope: the inside of mlkem-native and of OpenSSL's ML-KEM (both are compared with each
other and with the independent `kyber-py` here, not reviewed line by line), the sound binding, the
adapters for old equipment and the Pico form of SPEC §5.7 (other work of the same day, merged
after this review; the test counts under "Reproduce" include their tests), the website.

## Method

1. **Two independent reviews** of the baseline, one of the Python side and one of the C side. Each
   reviewer read the code, wrote proofs of concept for what it suspected, and reported only what it
   could show.
2. **Cross-implementation tests.** All six `psk` patterns and `NNpsk2` were run against the
   independent Python library `noiseprotocol` 0.3.1, from the Python reference and from the C core,
   in both roles. The C hybrid handshakes are compared byte for byte with the Python reference
   through fixed test vectors (17 patterns) and live in both roles; ML-KEM-768 key generation is
   compared with OpenSSL and encapsulation with `kyber-py` 1.2.0.
3. **Attack tests**, kept as regression tests: a stranger who read a ticket id from the wire, a
   ticket used twice and at the same moment, an old ticket, a wrong key, a recorded reopening, a
   changed configuration, a full store, a peer that never confirms, a classic caller with rights
   meant for the post-quantum listener.
4. **Sanitizers and fuzzing.** The C suite under AddressSanitizer, UndefinedBehaviorSanitizer and
   MemorySanitizer. libFuzzer on the handshake reader with seeds for all 17 patterns in both roles
   and, after finding T-C12, for the third message of the `XX` forms: 7 minutes on the baseline and
   5 minutes (123,988 runs) after the fixes, no crash.
5. **Static analysis** with the same commands as CI: cppcheck, clang-tidy (Clang static analyzer
   and bugprone checks), `gcc -fanalyzer`, strict `-Werror` builds with GCC and Clang, with and
   without ML-KEM and with and without test hooks; Bandit on the Python code. All clean after the
   fixes.
6. **Small chips.** The whole C suite under QEMU on a Cortex-M4 (with the assembly hot paths) and
   a Cortex-M0, with and without the hybrid handshakes, and a measurement of state and stack.

## Findings and fixes

Severity: medium = a realistic way to get more than was granted or to make a device fail, under
conditions an attacker can arrange; low = needs unusual conditions or gives little; informational =
no direct harm, but worth fixing or stating.

### Python side

| ID | Severity | Finding | Fix |
| --- | --- | --- | --- |
| T-P1 | Medium | A post-quantum gateway with a classic listener next to it accepted, on that classic listener, rights for every tool: rights bound to a post-quantum identity that nobody on the classic side had proven, and rights with an Ed25519 signature only. The weaker entrance reached everything the stronger one did. | A classic listener is a `Door` with its own rules: an allow-list of tools that must be given (`--classic-allow`; nothing is reachable without it), refusal of rights bound to a post-quantum identity, and optionally its own owner key (`--classic-owner-pub`). `discover` shows only what the door allows. SPEC §5.5.4. Tests `test_tp1_*`. |
| T-P2 | Medium | The list of rights a peer has shown, which is carried over a reopening so that the short form keeps working, was limited in count but not in bytes: a peer could make a gateway hold about 0.8 GB. A token could also be padded to any size with a long `nce`. | The list is limited to 64 kB per peer as well; `nce` longer than 32 bytes is refused, in Python and in C. Test `test_tp2_*`, C test in `test_audit_compaction`. |
| T-P3 | Low | A ticket was not bound to the listener that gave it, to the static key, or to a stricter demand for post-quantum identities: a ticket from one listener of a server reopened a channel at another. | The ticket stores the listener (a random value per server), both static keys and the demand; `fits` refuses any difference on either end. SPEC §5.8. Tests `test_tp3_*`. |
| T-P4 | Low | Anyone can make new identities for free, and each got its place in the ticket store, so strangers could push out the tickets of real peers (they then pay the full handshake again; no loss of safety). | When the store is full, tickets of peers that have never shown a valid right go first. Test `test_tp4_*`. |
| T-P5 | Low | The responder used up the ticket and stored the next one as soon as it read a request, before the caller had shown that it holds the ticket key: someone who read a ticket id from the wire could destroy that ticket. The time limit of the handshake was also replaced too early by the longer idle limit. | A third message (16 bytes) confirms the key. The responder changes nothing and sends nothing until it has decrypted it, and the handshake deadline covers it. Two confirmations of one ticket at the same time open one channel. SPEC §5.8. Tests `test_tp5_*`. |
| T-P6 | Low | A function that chooses the pre-shared key per peer and raised an error (unknown peer, damaged key file) ended the server thread of that connection with a traceback instead of a refusal. | Any failure of that function is a refusal (`NoiseError`); `serve_connection` closes the connection on every error of `accept`. Test `test_tp6_*`. |
| T-P7 | Low | A client lost its ticket when the TCP connection could not be made, though nothing had been sent. | The ticket goes back into the store in that case. Test `test_tp7_*`. |
| T-P8 | Info | The audit log did not say in which mode, through which listener and on a new or reopened channel a call arrived. | Log entries carry `mode`, `door` and `resumed`. Test `test_tp8_*`. |
| T-P9 | Info | Expired tickets stayed in memory until their name was used again. | Every use of the store drops expired tickets. Test `test_tp9_*`. |
| T-P10 | Info | A pre-shared key of the wrong type or length was noticed only in the middle of a handshake; a key file readable by other users was accepted silently. | The key is checked when the handshake object is made; the bridge warns about such a file. Test `test_tp10_*`. |
| T-P11 | Info | Design: a reopened hybrid or post-quantum channel has no fresh ML-KEM exchange; against a quantum attacker it rests on the ticket key. | Not a defect, but it was not written down. Now stated in SPEC §5.8 with the reason for the limited lifetime, and listed as open limit 1 below. |

### C side

| ID | Severity | Finding | Fix |
| --- | --- | --- | --- |
| T-C1 | Medium | The handshake state is 2.9 kB with ML-KEM and 0.4 kB without. A library built with `AXL_HYBRID` and an application built without it (a forgotten compiler flag) disagreed about that size, and `axl_hs_init` wrote 2.5 kB past the application's variable. | `axl_hs_init` is now a macro that passes the caller's `sizeof(axl_handshake)` to `axl_hs_init_sized`; a mismatch returns the new `AXL_E_BUILD` before a single byte is written. Bindings that take the size from `axl_sizeof_handshake()` keep calling the function. C test `test_audit_compaction`, differential test. |
| T-C2 | Medium | The stack need of the hybrid handshake (17.2 kB on a Cortex-M4) was only in the changelog; the C README still said to reserve 6 kB. A firmware written from the README would overflow its stack in the field. | README, header and SPEC give the measured numbers and the advice to reserve 24 kB of stack for the hybrid handshake (2.5 kB for classic); CI measures them on every push (`make stack`, QEMU). |
| T-C3 | Low | `blake2s_final` of the vendored BLAKE2 reference left the full hash in a temporary buffer on the stack; in AXL that hash is often key material. | One added line wipes the buffer; noted in `c/third_party/README.md`. |
| T-C4 | Low | The header said an `XXpsk3` or `IKpsk2` responder can choose the pre-shared key once it knows the caller, but the API had no moment to do so: the key had to be set before the message that reveals the caller. | New `axl_hs_set_psk_fn`: a function that receives the caller's static key at the `psk` token and gives the key or refuses (`AXL_E_KEY`). C tests, and a differential test against the Python reference. |
| T-C5 | Low | The header claimed more for the pre-shared key than it gives: in `IKpsk2` the first message and in `XXpsk3` both static keys are not covered by it. | Header and SPEC §5.5.3 say exactly what is covered per pattern. |
| T-C6 | Low | A failed `axl_hs_init` left the state as it was, so a caller who ignored the return value continued with a half-made or old handshake; `pattern` and `step` from the state indexed tables without a range check. | A refused init clears the state and marks it failed (every later call returns `AXL_E_STATE`); read, write, split and the key setters check the ranges. C tests. |
| T-C7 | Low | The ticket API did not say when a ticket may be kept (only after the peer's `hello` is verified) nor that only the original initiator may reopen (a device that does both could be made to talk to itself). | Rules in the header and in SPEC §5.8; the Python reference follows them. |
| T-C8 | Info | `axl_hs_set_psk` after the key had been used returned success without effect, and the key stayed in the state until the end of the handshake. | The key is wiped as soon as it is mixed in; setting it afterwards returns `AXL_E_STATE`. C tests. |
| T-C9 | Info | `make DEFS=...` on the command line silently dropped `-DAXL_HYBRID` while still compiling ML-KEM in (the situation of T-C1 inside one build). | The Makefile adds the define with `override`. |
| T-C10 | Info | The 1,088-byte ML-KEM ciphertext stayed on the stack after decapsulation (it is public, but it sat next to secrets and the rest is wiped). | Wiped. |
| T-C11 | Info | `plen + 16` in `axl_hs_write` could wrap on a compiler with a 16-bit `size_t` (not reproduced; no such target is in CI). | The payload length is limited before any arithmetic. C test. |
| T-C12 | Info | Gaps: SPEC had no section for the new parts, the C README listed six patterns, and the fuzz target never reached the third message of `XX`. | SPEC §5.5.3, §5.5.4 and §5.8 written; README updated; the fuzz target has a mode that runs an honest first and second message and reads the input as the third, with seeds for `XX`, `XXpsk3` and `XXhfs`. |

## What was checked and found in order

- **Pre-shared key patterns.** Token order, `MixKeyAndHash` and the extra `MixKey` after every `e`
  follow Noise rev 34 §9 and agree with `noiseprotocol` in all six patterns and both roles, from
  Python and from C. A wrong key fails like a forged message.
- **Hybrid in C.** The four `*hfs` patterns give the same bytes as the Python reference for fixed
  keys and randomness, and complete live in both roles. Public keys are checked as FIPS 203 asks;
  a changed ciphertext gives another secret and the next authenticated decryption fails; the
  ML-KEM private key is used once and wiped. No reads or writes outside buffers under the three
  sanitizers, on 64-bit and on 32-bit ARM.
- **Reopening.** A ticket opens one channel; the next ticket replaces it; an old, expired, wrong or
  foreign ticket leads to the full handshake and never to a weaker channel. The ticket is
  independent of the transport keys. A recorded reopening stays closed without the ticket key, and
  a later ticket does not open an earlier recording as long as the earlier ticket was erased.
  Pins, identities, mode, pre-shared key and listener are enforced from the ticket. Rights are
  checked again on every call on a reopened channel.
- **No downgrade.** A hybrid or post-quantum client cannot be moved to the classic listener: the
  mode is configuration on both ends and the handshakes do not fit each other.
- **Unchanged behaviour.** The classic handshakes, `hello` and tokens give the same bytes as
  before (test vectors regenerated and identical for the existing patterns).

## Open design limits (not fixed, stated for the user)

1. **A reopened channel has no fresh ML-KEM exchange** (T-P11). In hybrid and post-quantum its
   protection against a quantum attacker rests on the 256-bit ticket key, which descends from the
   ML-KEM secret of the full handshake. Tickets are used once, end at most 7 days (12 hours by
   default) after the full handshake, and live in memory only. Whoever needs a fresh ML-KEM
   exchange on every connection leaves reopening off; it is off by default.
2. **The first contact did not shrink.** 2,756 bytes (hybrid) and 24,264 bytes (post-quantum) are
   almost entirely ML-KEM keys and ML-DSA signatures, whose sizes are fixed by FIPS 203 and 204.
3. **The pre-shared key is only as good as its handling.** It must be random, installed safely
   and stored like a private key; in `IKpsk2` and `XXpsk3` it does not hide the identities.
4. **The hybrid handshake in C needs about 20 kB of free RAM** (2.9 kB state and 17.2 kB stack on
   a Cortex-M4). Chips below that use classic, with a pre-shared key where recorded traffic
   matters. The post-quantum mode (`pq`) is not in the C core.
5. **mlkem-native is vendored as portable C without its assembly back ends**; its constant-time
   behaviour is that of the upstream project and of the compiler used, and was not measured here.

## Reproduce

```sh
pip install "cryptography>=48" pytest noiseprotocol==0.3.1 kyber-py==1.2.0 bandit
make -C c test                         # 16,512 checks, hybrid built in
make -C c clean && make -C c test HYBRID=0
make -C c clean && make -C c test CC=clang CFLAGS="-O1 -g -fsanitize=address,undefined -fno-sanitize-recover=all"
make -C c clean && make -C c build/libaxl.so
PYTHONPATH=python python -m pytest -q c/tests/test_differential.py        # C against Python, 50 tests
cd python
PYTHONPATH=. python -m pytest -q tests/test_resume.py tests/test_psk.py   # 68 tests
PYTHONPATH=. python -m pytest -q                                          # everything: 463 tests
PYTHONPATH=. python examples/scenarios.py                                 # 17 scenarios, 132 checks
PYTHONPATH=. python -m axl.security                                       # the modes and reopening, measured here
bandit -r axl -ll
cd .. && PYTHONPATH=python python c/fuzz/gen_seeds.py c/fuzz/corpus
make -C c fuzz CC=clang && c/build-fuzz/fuzz_noise -max_total_time=300 c/fuzz/corpus/noise
```

On GitHub the same checks run in `c.yml` (all platforms, Cortex-M4 and M0 under QEMU, stack
measurement), `python.yml`, `security.yml` (analysers, sanitizers, fuzzing, the audit regression
tests) and `codeql.yml`.

## Limits of this audit

- The reviewers are runs of the same AI model that wrote the code. They were separate and worked
  from the code, but a blind spot of the model is a blind spot of both.
- Reopening combines standard parts (Noise `NNpsk2`, HKDF) in the way TLS 1.3 session tickets and
  WireGuard-style pre-shared keys do, but the combination with `hello`, capability tokens and
  listeners is AXL's own. It was reviewed and tested, not proven: there is no Tamarin or ProVerif
  model.
- No side-channel measurement, and no run on real hardware yet (QEMU only).
- The classic listener was tested with the reference bridge; other deployments may combine
  listeners in ways that were not tried.

For real assurance see
[Getting an external audit](2026-12-19-internal-audit.md#getting-an-external-audit) in the core
audit. An external audit is the last step of the roadmap, after the remaining design work, so that
it covers the final design; reopening and the classic listener should be part of its scope.

---
AXL was originated by Stijn Mollemans. This report is licensed like the specification (CC BY 4.0).
