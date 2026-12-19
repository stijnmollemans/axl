# AXL internal audit, round 2 (2026-12-19)

| | |
| --- | --- |
| Kind | **Internal, AI-assisted audit.** Not an independent external audit and not a certification. |
| Why a second round | Round 1 ([report](2026-12-19-internal-audit.md)) changed security-relevant code and added the post-quantum handshake. This round looks at the code *as fixed*, with reviewers that had not seen round 1's reasoning. |
| Reviewed tree | commit `1747fea` (round-1 fixes, hybrid handshake, scenarios). Fixes were made on top of `80a9336` (commit `1338575`) and then merged with `b538745`, the head of `main`, which had meanwhile received v0.5 from parallel work. |
| Not in this round | The post-quantum mode of v0.5 (`pq` patterns, ML-DSA-87 identities and tokens, `python/axl/security.py`, the Rust interop peer) was written while this round ran. It has its own [report](2026-12-19-post-quantum-audit.md). This round only applied the static-key pin (R-C6) to the `pq` path and re-ran every check on the merged tree. |
| Scope | Same as round 1: SPEC.md, the Python reference (`python/axl`, 4,400 lines), the C core, Fortran binding and assembly helpers (`c/`), the MCP and A2A bridges, the example firmware, the GitHub workflows. Vendored Monocypher and BLAKE2 were scanned by the tools but not reviewed by hand. |
| Result | **29 findings: 0 critical, 0 high, 11 medium, 16 low, 2 informational. All 29 fixed, each with a regression test.** One item left open in round 1 (P12, structured data unmarked) is now closed. CodeQL: 6 alerts, 2 fixed, 4 false positives in vendored code. |
| Still open | P10 of round 1 (the audit log's last hash is not signed or anchored outside the host) and the shared bearer key of the A2A gateway. See "Limits". |
| Tag | `audit-2026-12-19-round-2`, created by the workflow "Audit tags" from [`TAGS`](TAGS), on the commit that holds this report and passed all CI workflows. |

Read this together with the [disclaimer](../../DISCLAIMER.md): AXL is experimental, has had no external
audit, and must not be used for anything safety-critical.

## Method

1. **Two independent re-reviews.** Two reviewer agents (Claude) each got one half of the code base (C
   core and firmware; Python reference and bridges), the specification and the task to break the
   round-1 fixes and find what round 1 missed. They were not given round 1's analysis, only the public
   report. Each had to deliver a working proof of concept for every finding, and a list of what it
   checked and found sound. An AI reviewing code written with AI help is weaker evidence than an
   outside team; that is why this stays labelled "internal".
2. **Triage and fixes** by the main auditor (Claude, with Stijn Mollemans as owner): every proof of
   concept was reproduced, a severity assigned, the fix written, and the proof of concept turned into a
   regression test that fails on the old code.
3. **Tools, run again on the fixed tree** (commands under "Reproduce"): CodeQL with the
   `security-extended` suite for C, Python and the workflows; seven libFuzzer targets with ASan and
   UBSan; the full C test-suite under ASan+UBSan (gcc and clang) and MemorySanitizer; cppcheck,
   clang-tidy and GCC `-fanalyzer`; a model check of the datagram replay window; differential tests
   of the C core against the Python reference; Bandit and pip-audit; all demos and the twelve scenarios.

Severity scale as in round 1. *Medium*: a realistic way to make the system do something its owner did
not allow, or to stop it working, for an attacker who already has some access (a capability, a
connection, a tool behind a bridge). *Low*: needs unusual conditions or has a small effect.

## Findings in the C core and the example firmware

| ID | Severity | Finding | Fix |
| --- | --- | --- | --- |
| R-C1 | Medium | `axl_tr_encrypt`/`axl_tr_decrypt`, the datagram functions and `axl_hello_build` worked on a transport that never completed a handshake: an all-zero key, so "encrypted" data anyone can read or forge. Reachable through a programming slip in firmware, for example using the transport before checking the handshake result. | They return `AXL_E_STATE` unless a key is set. Lengths are checked before any arithmetic (`AXL_E_LIMIT`). |
| R-C2 | Medium | The lamp firmware (`examples/nano_lamp.c`) replaced its live session when a new first handshake message arrived, before the new peer had proved anything. A recorded `KK` first message, replayed, cut off the real controller, and the peer identity of the old session stayed in place for the new one. | A new handshake goes into a second transport state and replaces the live one only after its `hello` is verified. No message is handled before the first verified `hello`. |
| R-C3 | Low | Overlap checks between caller buffers compared unrelated pointers, which is undefined behaviour in C; a compiler may remove such a check. | Comparisons go through `uintptr_t` in one helper. |
| R-C4 | Medium | `axl_token_verify` treated arguments it could not parse as "argument absent". A token with a limit (`lim`) on `amount` could then pass for a message whose arguments were not a canonical map, while the tool behind it might still read a value from them. | Arguments must be a canonical CBOR map (or the untrusted-text tag); anything else is refused with `AXL_E_TOKEN`. |
| R-C5 | Low | A token without `nbf` was accepted at a negative "now" (clock not set), where the Python reference treats an absent `nbf` as 0 and refuses. | Absent `nbf` counts as 0, as in the reference. |
| R-C6 | Medium | In `XX`, a remote static key passed in beforehand was overwritten by the key received, without comparison. A caller that passed the key as a pin got no pinning; only the later `hello` check stood between it and an impostor. | A key given beforehand is a pin: a different key received fails with `AXL_E_KEY`. The Python reference got the same rule, and `link.connect`/`accept` pass the pin for `XX` too. SPEC §5.1 states it. |
| R-C7 | Low | SPEC §5.1 requires a counter (`meta.seq`) on one-way reports, but neither implementation offered a check, so every integrator had to write it. | `axl_seq_accept` (C) and `session.accept_seq` (Python), with tests. |
| R-C8 | Low | `axl_token_issue` kept 1.1 kB of scratch on the stack on top of its 1 kB pair buffer, and `c/README.md` gave "~3 kB" peak stack where static analysis gives about 3.9 kB for the firmware's message handler. | The token body is built in the caller's output buffer. README corrected, with the advice to reserve 6 kB. |
| R-C9 | Info | The float code assumes an 8-byte `double`; with avr-gcc's default 4-byte `double` it would read out of bounds. | Compile-time check: such a target does not build. |
| R-C10 | Low | `axl_w_map_sorted(NULL, 0)` and `axl_token_verify(target = NULL)` reached `memcmp`/`memcpy` with a null pointer (undefined behaviour, flagged by UBSan). | Explicit handling; an empty map from a null pointer is valid. |
| R-C11 | Low | The lamp firmware relied on the token's limit alone for the percentage; a token without `lim` let any value through to the hardware. | The device checks its own range (0–100) as well. |
| R-C12 | Low | The Fortran helper `axl_read_reals` converted CBOR integers above 2⁶³ to negative reals. | Such values are refused. Not run locally (no gfortran in the audit container); the CI job covers it. |
| R-C13 | Low | After a failed handshake the ephemeral private key and chaining key stayed in memory. The test hook `axl_hs_fixed_ephemeral` was part of every build. | A failed handshake is wiped and stays failed. `-DAXL_NO_TEST_HOOKS` removes the hook; the firmware size job builds with it. |

## Findings in the Python reference and the bridges

| ID | Severity | Finding | Fix |
| --- | --- | --- | --- |
| R-P1 | Medium | `meta.idem` promises "not run twice", but the key was released whenever the final reply was not a plain result or tool error: a plan whose second step was refused after the first step had paid; a `meta.pick` that turned out malformed after the tool ran; a backend that answered too late (`unavailable`). A retry with the same key then ran the tool again. | The reply is stored as soon as any tool was started, whatever follows. `meta.pick` is validated before anything runs and applied to a copy, so the stored reply keeps all fields. SPEC §15.3 rewritten. |
| R-P2 | Medium | The quota for `meta.idem` keys was per peer identity. A capability holder can delegate to as many fresh identities as it likes; 1,024 of them pushed every other caller's keys out of the store, after which the victim's retry ran again. | The quota belongs to the principal (holder of the root token). A key whose call is still running is never dropped; a full store answers `unavailable` and runs nothing. |
| R-P3 | Medium | `DeviceBridge` re-sent a call when the connection dropped or timed out after sending. The device had often already acted: one tool call from the model, two payments. | A call that has left is never sent again; the model is told that the outcome is unknown. A connection the device closed while idle is noticed and replaced *before* sending. `discover`, `describe` and dry runs are still repeated once. |
| R-P4 | Medium | The connection limit of round 1 (256) could be filled by anyone: a handshake and `hello` need no permission, and idle connections were kept for ever. | At most 32 connections per IP address, and connections are closed after 300 s of silence (both configurable). Many senders can still fill the total; the documentation says to put a firewall in front. |
| R-P5 | Medium | The sentence form (`explain`, meant for approval screens) still printed sender-chosen text unquoted in places round 1 did not cover: `meta.idem`, `meta.pick`, the tool name, the error code, `each`, and the inside of untrusted text. A key such as `k; dry run: nothing is executed` made a real payment read like a dry run. | Everything the sender chose is quoted unless it is a plain name, with control characters escaped; untrusted text cannot close its own quotation marks. SPEC §15.6 makes it a rule. |
| R-P6 | Medium | `approve` for AXL devices showed the short schema *sent by the device*, which the pinned hash does not cover, and never showed property descriptions and defaults, which the model does read. A device could show a harmless schema to the person and instructions to the model. A device-chosen name was also printed raw to the terminal. | The short schema is computed locally from the hashed JSON Schema; the full schema is shown whenever the short form leaves something out; all diagnostics are escaped. |
| R-P7 | Medium | Outside text crossed the bridges unmarked: a device result shaped like an MCP result (content blocks, resource links) was passed through as the bridge's own; error texts of MCP servers reached AXL peers as plain `err.msg`. | The bridge builds every MCP result itself. Error text from an MCP server is `{"$untrusted": ...}`. |
| R-P8 | Low | A JSON Schema from an MCP server or device could keep the host busy: 30 definitions that each reference the next one twice mean 2³⁰ steps in `to_mini` and `validate`; a `pattern` such as `^(a+)+$` stalls every thread for minutes on 30 characters. | A work budget per schema operation; patterns are applied only when their worst case is bounded, and to text short enough for it. Anything else rejects the value with a clear message. |
| R-P9 | Low | `--peer name=host:port@` (an empty pin, for example from an unset shell variable) passed the "pin required" check of round 1. | An empty or malformed pin is refused. |
| R-P10 | Low | The per-connection cache of verified capability chains had no bound: a peer that kept sending new, large delegated chains made the host keep all of them for as long as the connection lived. | The 16 most recent chains are kept; a forgotten one is asked for again. |
| R-P11 | Low | Audit log: with `log_args=False` the refusal text still quoted argument values; a lone surrogate in a result made the log write fail after the tool had run. | Refusal text is hashed too; encoding is robust and reads back identically; if a write fails, the finished call is answered truthfully and nothing more runs until the log is repaired. |
| R-P12 | Low | The A2A server kept the tasks of all bearer keys in one list of 1,000: one key pushed out another key's tasks, and each task kept its request (up to 1 MiB). | 256 tasks per key; a request over 64 kB is not kept in the history. |
| R-P13 | Low | The A2A gateway returned the remote agent's task id and context id unmarked; a value such as `b64:!!` even broke the reply after the remote skill had run. | Both are marked untrusted. |
| R-P14 | Low | `Connection.request(timeout=...)` applied the timeout per received frame; a peer that keeps sending other messages held the caller for ever. | One deadline for the whole exchange; the connection is closed when it passes. |
| R-P15 | Low | Two device tools could get the same MCP name after sanitising or cutting at 64 characters (`door.open` and `door_open`); the model then saw one name for two tools. | Colliding names get a suffix derived from the full name; SPEC §13 forbids shared names. |
| R-I1 | Info | `KKhfs` in AXL is `e, es, e1, ss`; the table in the "hfs" draft lists `e, e1, es, ss`, against the draft's own rule that `e1` follows the DH so the key is encrypted. | AXL keeps the rule; SPEC §5.5 now states the difference. |

Closed from round 1: **P12** (first half). Text values inside MCP `structuredContent` and A2A data
parts are now marked untrusted, like plain text results (`McpGateway(mark_data=False)` switches it off
for a server the operator runs).

## CodeQL

Run locally with the CodeQL CLI bundle (`security-extended`), before and after the fixes; the same
analysis runs in CI and since this round prints its results in the public job log.

| Language | Before | After | Notes |
| --- | --- | --- | --- |
| Python (50 rules) | 0 | 0 | |
| Workflows (23 rules) | 2 | 0 | `actions/unpinned-tag` for two third-party actions. Fixed: every action in every workflow is pinned to a commit hash. |
| C (95 rules) | 4 | 4 (the same) | All four are `cpp/integer-multiplication-cast-to-long` in vendored `third_party/monocypher/monocypher.c`, lines 339–342 (Poly1305). False positives: one factor (`s4`) is at most 5 and the other (`rr0`…`rr3`, from the clamped key) is below 2²⁹, so the 32-bit product cannot overflow; this is Monocypher's audited reference code and is left untouched. The maintainer can dismiss them in the Security tab. The CodeQL build now also compiles the tests and the example firmware. |

## Checked and found sound

The reviewers were asked to say what they tried without success, because that is evidence too:

- C: CBOR integer and length handling at every boundary; the replay window for window sizes 64 to
  4,096 against a reference model (324,000 packets each, now `make window-model`); 150,000 random
  messages decoded identically by C and Python; token chain rules (attenuation, `prf`, `rsc`, time);
  constant-time comparison; the assembly helpers; key handling and the random source.
- Python: the reservation of `meta.idem` keys under concurrency; the plan size limit of round 1;
  the datagram guard; the hybrid handshake (transcripts, ML-KEM key checks, no downgrade); message
  decoding under fuzzing; the A2A origin checks; line splitting of the stdio transport; the channel
  binding of `hello`.

## Results of the re-runs on the fixed tree

| Check | Result |
| --- | --- |
| Python tests | 301 passed, 1 skipped on the merged tree (37 new in `test_audit_round2.py`); the skipped test needs the Rust interop peer, which CI builds |
| Scenarios | 87 of 87 checks in 13 scenarios |
| C tests, gcc and clang with ASan+UBSan; clang with MemorySanitizer | 14,611 checks, 0 failed (each) |
| C tests with assembly hot paths | 111,919 checks, 0 failed |
| Test vectors (`c/tools/gen_vectors.py`) | identical to `c/tests/vectors.h` |
| Differential tests C against Python (`AXL_FUZZ=20000`) | 18 passed |
| Replay window against the model | agree for W = 64, 72, 200, 1000, 2048, 4096 |
| cppcheck, clang-tidy, GCC `-fanalyzer`, `-Werror` builds | clean |
| Bandit | 0 medium or high; 3 low (the same as round 1: `subprocess` for MCP stdio servers, one `try/except/pass`) |
| pip-audit | no known vulnerabilities |
| Fuzzing, 240 s per target, ASan+UBSan | no crash in the library. Runs: cbor 11.3 M, msg 8.9 M, token 1.8 M, token_signed 0.24 M, noise 0.09 M, roundtrip 0.03 M, issue 0.05 M. The new `issue` target stopped once on its own assumption (it expected a token without `nbf` to be valid before 1970, which R-C5 now refuses, as the reference does); the harness was corrected and the run repeated. |

The two new fuzz targets come from the C reviewer's own harnesses: `roundtrip` (decode, re-encode,
compare) and `issue` (issue a token from fuzzed fields, then verify it and a delegated copy).

## Reproduce

```sh
# Python
pip install cryptography pytest noiseprotocol==0.3.1 "a2a-sdk[http-server]==1.4.1" uvicorn
PYTHONPATH=python python -m pytest -q python/tests                 # all tests
PYTHONPATH=python python -m pytest -q python/tests/test_audit_round2.py
PYTHONPATH=python python python/examples/scenarios.py

# C (as in .github/workflows/security.yml)
cd c
make test CC=clang CFLAGS="-O1 -g -fsanitize=address,undefined -fno-sanitize-recover=all" LDLIBS="-fsanitize=address,undefined"
make test CC=clang CFLAGS="-O1 -g -fsanitize=memory -fsanitize-memory-track-origins" LDLIBS="-fsanitize=memory"
make window-model
PYTHONPATH=../python python fuzz/gen_seeds.py fuzz/corpus && make fuzz CC=clang
for t in cbor msg token token_signed noise roundtrip issue; do
  mkdir -p fuzz/corpus/$t && build-fuzz/fuzz_$t -max_total_time=240 -max_len=4096 fuzz/corpus/$t
done

# CodeQL (CLI bundle from github.com/github/codeql-action/releases)
codeql database create db-cpp --language=cpp --command="make -C c all example"
codeql database analyze db-cpp codeql/cpp-queries:codeql-suites/cpp-security-extended.qls --format=sarif-latest --output=cpp.sarif
python3 .github/scripts/sarif_summary.py .          # the same summary CI prints
```

Every push to `main` runs these in GitHub Actions: workflows "Security checks", "CodeQL", "C core",
"Python reference", "A2A interop" and "OpenSSF Scorecard". The run for the commit of this report is
the public record that the checks passed on exactly this tree.

## Limits

- **Still internal.** Author, reviewers and auditor are the same kind of AI model, steered by one
  person. Blind spots are shared. Round 2 finding 29 issues after round 1 fixed 15 shows how much one
  pass misses; a third pass would very likely find more. The remarks under "Getting an external
  audit" in the [round-1 report](2026-12-19-internal-audit.md) stand.
- **No formal proof** of the protocol (Tamarin or ProVerif), no side-channel measurement on hardware,
  no test on physical chips. The Fortran change (R-C12) and the ARM firmware were not run locally;
  the CI jobs cover them.
- **Open by design for now.** P10: the audit log's hash chain shows edits, but its last hash is not
  signed or stored outside the host, so someone with write access to the file can cut off the tail.
  Copy the last hash to a second place (documented in `docs/mcp-bridge.md`). The A2A gateway uses one
  bearer key towards a remote agent for all AXL peers, so the remote agent cannot tell them apart.
- **Firmware size.** The extra checks cost flash: the lamp firmware is now 39.0 kB on Cortex-M4 and
  48.3 kB on Cortex-M0 (CI job "microcontrollers"), the latter 0.3 kB above the provisional 48 kB
  Nano target of the specification.
- **Availability.** A host reachable from the internet can still be filled with connections from many
  addresses (R-P4). AXL does not replace a firewall.
- **Patterns.** The safe subset for `pattern` (R-P8) refuses some harmless expressions, for example a
  repeat inside a repeat such as `^([a-z]+\.)+[a-z]+$`. Values then fail closed with a message that
  names the pattern.
- **Tags.** The tag of round 2 is created by a GitHub workflow; the tag of round 1 through a GitHub
  pre-release (a workflow may not tag a commit whose workflow files differ from those on `main`).
  Neither is signed with the maintainer's key. A maintainer who wants signed tags can add them by hand
  (`git tag -s audit-2026-12-19-round-2-signed <commit>`).
