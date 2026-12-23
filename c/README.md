# AXL C core

**Originated by Stijn Mollemans.** Portable C99 implementation of AXL for every class of computer,
from a Cortex-M0 sensor to a server: the Nano profile and up.

- No `malloc`, no global mutable state, all buffers owned by the caller.
- Byte-compatible with the Python reference in `python/volmandaat`, checked on every build.
- Cryptography from audited libraries only: [Monocypher 4](https://monocypher.org) (X25519, Ed25519,
  ChaCha20-Poly1305) and the official [BLAKE2](https://blake2.net) reference code (BLAKE2s).
  The C core composes them (HMAC, Noise) but implements no primitive itself. The hybrid
  handshakes add ML-KEM-768 from [mlkem-native](https://github.com/pq-code-package/mlkem-native)
  (portable C, FIPS 203), and can be left out.
- Optional assembly hot paths per architecture with a portable C fallback, plus a Fortran binding.

## What it does

| Area | API | Notes |
| --- | --- | --- |
| Deterministic CBOR | `axl_writer`, `axl_w_*`, `axl_cbor_check`, `axl_reader` | Shortest ints and floats, sorted keys, strict UTF-8, depth ≤ 16; `axl_w_map_sorted` sorts for you |
| Messages | `axl_msg_encode`, `axl_msg_decode`, `axl_msg_simple` | Accepts exactly what the reference accepts; the encoder re-validates its own output |
| Noise | `axl_hs_*`, `axl_tr_*`, `axl_dg_*` | `25519_ChaChaPoly_BLAKE2s`, prologue `AXL/1`; 17 patterns: classic N, K, NN, KK, IK, XX, the same six with a pre-shared key, hybrid NNhfs, KKhfs, IKhfs, XXhfs, and NNpsk2 to reopen a channel (see "Security modes" below); datagram mode with 8-byte counter and 2048-packet replay window |
| Capabilities | `axl_token_verify`, `axl_token_issue`, `axl_cap_chain` | Offline chain verification (narrowing, `rsc`, limits, time); issuing is byte-identical to Python. `axl_token_verify` refuses a right that carries a budget or an approval rule, because it does not enforce them: use `axl_guard_check` for those |
| Certainty around one action (SPEC §5.9 to §5.12) | `axl_guard_check`, `axl_table_init`, `axl_table_digest`, `axl_revoke_add`, `axl_revoke_args`, `axl_receipt_make`, `axl_receipt_verify`, `axl_approval_make`, `axl_revoke_make`, `axl_token_issue_terms`, `axl_act_hash` | Budgets over many calls, a second signature on one exact call, withdrawing a right with everything passed on from it, receipts signed by the device. Counted and remembered on the chip itself, in rows the application writes to flash. See "Budgets, approvals, withdrawals and receipts on the chip" below |
| Sessions | `axl_hello_build`, `axl_hello_verify`, `axl_accept_early`, `axl_frame` | Channel-bound, role-bound hello; early data limited to hello/discover |
| Pico (SPEC §5.7) | `axl_pico_device`, `axl_pico_gateway`, `axl_pico_open`, `axl_pico_accept`, `axl_pico_finish`, `axl_pico_seal`, `axl_pico_unseal` | For 8-bit chips: an installed key instead of a handshake, XChaCha20-Poly1305 from Monocypher, sessions of 18 + 34 bytes, messages up to 128 bytes. Gives up forward secrecy: read [docs/pico.md](../docs/pico.md) first |

## Build and test

```sh
cd c
make test                 # library + test-suite (vectors from the Python reference)
make test ASM=1           # with assembly hot paths for the host CPU
make fortran              # Fortran binding test (gfortran)
make example              # Nano lamp controller, Pico freezer and a dosing pump that keeps count, end to end
make bench ASM=1          # micro-benchmarks, C vs assembly
cmake -B build && cmake --build build && ctest --test-dir build   # MSVC, MinGW, IDEs
```

Cross builds: `make CC=aarch64-linux-gnu-gcc`, `make CC=arm-none-eabi-gcc CFLAGS="-Os -mcpu=cortex-m4 -mthumb -DAXL_NO_OS_RNG"`.
On bare metal, register the hardware random generator once with `axl_set_random()`.

Build switches: `HYBRID=0` for `make` or `-DAXL_HYBRID=OFF` for CMake (leave the hybrid handshakes
and ML-KEM out; with your own build system, define `AXL_HYBRID` and add
`third_party/mlkem-native/axl_mlkem.c` to have them), `-DAXL_NO_OS_RNG` (no operating-system random
source), `-DAXL_NO_TEST_HOOKS` (leaves out `axl_hs_fixed_ephemeral` and `axl_hs_fixed_kem`, which
exist only for test vectors: use it for every firmware build),
`-DAXL_REPLAY_WINDOW=<bits>` (datagram replay window, a multiple of 8, default 2048),
`-DAXL_MAX_SORT=<n>` (most map entries `axl_w_map_sorted` sorts on the stack, default 32),
`-DAXL_NO_FLOAT` (no floating-point code: a message with a float is refused with `AXL_E_UNSUPPORTED`;
for the Pico profile on 8-bit chips, where `double` is 4 bytes).

Checks beyond the test-suite (all in CI, `.github/workflows/security.yml`): eight libFuzzer targets
(`make fuzz CC=clang`: `cbor`, `msg`, `token`, `token_signed`, `noise`, `roundtrip`, `issue`, `pico`) with
ASan and UBSan, MemorySanitizer, cppcheck, clang-tidy, GCC `-fanalyzer`, and `make window-model`,
which runs the replay window against a simple reference model for six window sizes.

## Verified platforms

Every row below runs the full test-suite (16,512 checks; 113,820 with assembly) unless marked "build".

| Platform | How it is checked |
| --- | --- |
| Linux x86-64 (GCC, Clang), with x86-64 assembly | native, plus ASan/UBSan, plus differential fuzzing against Python |
| Linux AArch64, with NEON assembly | native runner in CI, QEMU locally |
| Linux RISC-V 64, with RV64 assembly | QEMU |
| Linux ARMv7 (armhf), i686, ppc64le, s390x (big-endian) | QEMU |
| Old processor families: Motorola 68k (68020), MIPS (big-endian), PowerPC 32-bit, SPARC64, Alpha, PA-RISC, SuperH SH-4 | QEMU in CI (job `cross`); see [docs/old-devices.md](../docs/old-devices.md) |
| 8-bit AVR (ATmega1284P) | the two crypto libraries only, timed under simavr (`make avr-measure`, CI job `avr-8bit`): X25519 4.5 s, Ed25519 verify 6.1 s, one encrypted message 15 ms. Too slow and too large for the Nano profile: such chips use the Pico profile (next row) or get an adapter |
| 8-bit AVR (ATmega328P), **Pico profile** | the example device `examples/pico_freezer.c` as firmware: 24.8 kB of flash and 0.6 kB of fixed RAM (avr-gcc 7.3). Under simavr (`make avr-pico`, CI job `avr-8bit`, on an ATmega1284P so that the test packets fit next to it): every answer byte for byte the same as the Python reference, 9 ms to open a session, about 30 ms per request, at most 0.8 kB of stack |
| Cortex-M4 with Thumb-2 assembly, Cortex-M0 (C) | full suite under QEMU (semihosting), with and without the hybrid handshakes; stack and state measured there |
| macOS (Apple Silicon) | CI |
| Windows x64 (MSVC, MinGW with Win64-ABI assembly), Windows ARM64 (MSVC) | CI |
| ESP32 (Xtensa) and ESP32-C3 (RISC-V) | build in CI (ESP-IDF toolchain) |

## Numbers

Measured 2026-12-19 on one x86-64 cloud core, `-O2`:

| Operation | Time |
| --- | --- |
| Decode and validate a 29-byte `call` | 0.5 µs |
| Encrypt 64 B / 1 KiB | 0.5 µs / 3.1 µs |
| NN handshake, both sides | 0.41 ms |
| Verify a 2-token capability chain (2 Ed25519 checks) | 0.31 ms |

Assembly vs C (same machine): constant-time compare of 4 KiB 2,650 → 125 ns (21×); ASCII scan of
4 KiB 1,490 → 190 ns (8×). On AArch64 and RISC-V (QEMU, relative only) the gain is 4–6×. These are
helpers; Monocypher's portable C dominates the total cost.

Nano firmware (the lamp example's device side: KK responder, hello, token verification, replies;
`-Os`, `--gc-sections`, newlib-nano):

| Target | Flash | Static RAM | Peak stack (approx.) |
| --- | --- | --- | --- |
| Cortex-M4 | 40.1 kB | 2.7 kB | ~4 kB |
| Cortex-M0 | 49.3 kB | 2.7 kB | ~4 kB |

(Without the guard of the next section. A device that also counts budgets, takes withdrawals and
signs receipts needs about 13 kB more flash and its tables in RAM.)

Measured by the CI job "microcontrollers" for v0.6.0 (GCC 14.2, built with
`-DAXL_NO_TEST_HOOKS`, without the hybrid handshakes); it prints the current figures on every push.
The checks of audit round 2 cost 0.7 kB of flash on Cortex-M4 and 1.6 kB on Cortex-M0; the
pre-shared key patterns, reopening and the checks of the audit on compaction cost another 1.0 kB.
Cortex-M0 is now 1.3 kB above the provisional 48 kB Nano target. The device keeps a second transport state so that a new handshake replaces the
running session only after its `hello` is verified. The stack figure is the worst case of
`nano_device_handle` (decoding a message and verifying a three-token chain, about 3.9 kB by static
analysis): reserve 6 kB of stack on a classic device, and 24 kB where the hybrid handshake runs
(see "Security modes in the C core").

So the Nano target in the spec (48 kB flash, 8 kB RAM) holds on Cortex-M4 and for RAM; Cortex-M0
(no Thumb-2) is 1.3 kB above it. Most of the flash is Ed25519: a device that signs `hello` needs
both signing and verification.

## Budgets, approvals, withdrawals and receipts on the chip

Since v0.8 the C core has the four things of SPEC §5.9 to §5.12 (`src/axl_guard.c`), so a device
enforces them itself and no gateway has to be trusted with them:

| | What the device does | Bytes |
| --- | --- | --- |
| Budget (`bud`) | counts calls and amounts per right, for every right in the chain, in all or per period (`bud.per`) | a row of 224 B per counted right |
| Approval (`apr`, `ext.apr`) | checks a second person's signature on this exact call, or that of a deputy (`apr.or`, at most three), or those of several people (`apr.n`; who is still missing is in `wanted` in the report), and remembers that it was used | approval 247 B, a row of 176 B |
| Withdrawal (`axl.revoke`) | takes in a signed record and refuses the right and all passed on from it | record 147 B, a row of 176 B |
| Receipt (`meta.rcpt`) | signs what it ran, for whom, with what result and when | 246 B (284 B with a log entry) |

`axl_guard_check` replaces `axl_token_verify` for every message that carries a capability. It
checks the chain, the withdrawals, the budgets of every token and the approval rules in one call,
and with `AXL_GUARD_RUN` it counts the call and uses up the approvals, all or nothing.

**The rule for the application.** The tables are plain arrays that you own and store. Every change
sets `table.dirty`. Write a dirty table to storage *before* you start the tool or send the answer;
if the write fails, do not start the tool and answer `unavailable`. Store `axl_table_digest` with
the rows and compare it after a restart, so that a half-written table is not read back as "nothing
used". [`examples/nano_pump.c`](examples/nano_pump.c) shows the whole order, including a flash
that refuses to write and a restart.

Cost, measured (GCC 13.2 `-Os`, `--gc-sections`, the lamp example with and without the pump
example added; the CI job "microcontrollers" prints the current figures):

| Target | Flash for the guard and the pump's handler | Stack in `axl_guard_check` (two rights, two budgets, one approval) | Stack for a withdrawal | Stack for a receipt |
| --- | --- | --- | --- | --- |
| Cortex-M4 | 12.6 kB | 5.1 kB | 4.1 kB | 2.3 kB |
| Cortex-M0 | 13.6 kB | 5.3 kB | 4.3 kB | 2.5 kB |

RAM is what you give the tables: 8 budgets and 8 withdrawals are 3.2 kB. `make stack` measures
the stack on the host.

What a chip does differently from the Python reference, on purpose. In each case the chip may
refuse what the reference accepts; it never accepts, counts less or keeps a right alive where
the reference refuses, counts more or stops it (tested both ways, see below):

- **Chains of at most 4 tokens** (`AXL_GUARD_CHAIN`; the reference: 8). Every row stores the
  hashes of the tokens above it, whole, and this keeps a row small.
- **Budgets count whole numbers** (cents, millilitres), as SPEC §5.9 advises. A counted argument
  that is not a whole number below 2^53 is refused; a maximum such as 99.5 counts as 99.
- **At most 4 counted arguments per budget** (`AXL_GUARD_SUMS`; the reference: 8). A right that
  asks for more is refused: a device never honours a right whose terms it cannot enforce.
- **A row is not wiped when its time has passed.** It stops taking room and its place is given
  away last. When a clock ran ahead and is set right after the place of a withdrawal was given
  away, the device answers `unavailable` until the time of that row has passed. It remembers this in
  memory only. A budget per period that was used at that moment goes on in the later period.
- **Rows stored by 0.8.** A budget row got a field `start`. Copy the old fields and leave it 0; the rows of
  withdrawals and approvals did not change.

Things to know before you build on it:

- **The clock must not go backward.** Rows are kept until the right they belong to has ended, and
  `now` decides when that is. Store the highest time you have seen; after an empty battery use
  that, or refuse until the time is known again.
- **Room is small on a small device.** Every token may have a share of the rows beneath it; when
  that is used up, a new withdrawal beneath it withdraws that token itself in its place
  (`did_collapse`, which the sender must be told), and a new budget beneath it is refused. With 8
  rows and the default shares that happens at the fourth withdrawal beneath one right. Size the
  tables for what you expect, issue rights that end soon, or pass your own shares.
- **A Nano message (512 bytes) holds one such right**, not a chain of two: a right with a budget
  is about 250 bytes. A device that takes rights that were passed on needs larger messages.
- **A right with a budget or an approval rule covers calls** (and `discover` and `describe`), no
  other verb: a subscription cannot be counted, so it is refused.
- The names in `lim`, `bud.sum` and `apr.free` are the names of the arguments as the message
  carries them, byte for byte (an argument called `$top` is found under `$top`).
- Approvals, withdrawals and receipts are Ed25519 signatures. They are not in the hybrid or
  post-quantum family; the reference refuses approvals on a post-quantum channel.

Tested: every build replays a story of 80 steps recorded from the Python reference (budgets,
approvals, withdrawals, a restart), on the host, big-endian targets and Cortex-M under QEMU;
`tests/test_differential.py` sends random calls through C and Python and asks for the same answer
and the same counts, and, with everything only the reference accepts, that the chip is never the
more permissive one; `fuzz/fuzz_guard.c` runs the device through random lists of events with its
own books beside it. Reviewed in
[docs/audits/2026-12-20-c-guard-audit.md](../docs/audits/2026-12-20-c-guard-audit.md), an
AI-assisted internal audit, not an external one.

## Security modes in the C core

The user chooses the mode on both ends; it is never negotiated (SPEC §5.5).

| | Patterns | Extra flash (Cortex-M4, `-Os`) | Handshake state | Worst stack in a handshake | `XX` handshake on the wire |
| --- | --- | --- | --- | --- | --- |
| Classic | `AXL_NOISE_N` ... `AXL_NOISE_XX` | 0 | 0.4 kB without ML-KEM built in | 2.0 kB (M4), 2.2 kB (M0) | 192 B |
| Classic with a pre-shared key (SPEC §5.5.3) | `AXL_NOISE_NPSK0` ... `AXL_NOISE_XXPSK3` | about 0.6 kB | same | same | 208 B |
| Hybrid, X25519 + ML-KEM-768 (SPEC §5.5.1) | `AXL_NOISE_NNHFS` ... `AXL_NOISE_XXHFS` | about 9 kB | 2.9 kB | 17.2 kB | 2,480 B |
| Reopening a channel (SPEC §5.8) | `AXL_NOISE_NNPSK2` with `axl_hs_ticket` | included | same as classic | same as classic | 128 B |
| Post-quantum (`pq`) | not in the C core | | | | |

- **Classic stays.** `make HYBRID=0` builds a core without ML-KEM for chips that have no room for
  it; that core is the Nano firmware measured above. A chip that cannot do more can add a
  pre-shared key: `axl_hs_set_psk`, or `axl_hs_set_psk_fn` when a device serves several peers and
  chooses the key once it knows who is calling.
- **Hybrid needs memory.** Reserve **24 kB of stack** for a task that runs a hybrid handshake
  (measured worst case 17.2 kB on Cortex-M4 and M0, GCC `-Os`; more without optimisation), plus
  2.9 kB for the `axl_handshake` itself. For classic handshakes 2.5 kB of stack is enough. After
  the handshake the channel costs the same in every mode. `make stack` measures this on the host;
  the CI job "microcontrollers" measures it under QEMU on every push.
- **One setting for library and application.** `sizeof(axl_handshake)` depends on `AXL_HYBRID`.
  `axl_hs_init` checks the caller's size and returns `AXL_E_BUILD` when the application was built
  with another setting than the library, before anything is written.
- **Reopening.** After a full handshake `axl_hs_ticket` gives a 16-byte id and a 32-byte key. Keep
  them only once the peer's `hello` is verified. Later, the original initiator runs `NNpsk2` with
  the id as payload of the first message and the key as pre-shared key, then sends one message; the
  responder sends nothing before it has decrypted that message (the transport enforces this). A
  ticket is used once and each reopened channel gives the next one. The rules are in the header and
  in SPEC §5.8; the store and its limits are the application's (the Python reference has one).
- The hybrid handshakes give the same bytes as the Python reference for fixed keys and randomness
  (`tests/vectors.h`), and ML-KEM-768 is compared with OpenSSL and `kyber-py`. A wipe of an
  abandoned handshake is the caller's: `axl_wipe(&hs, sizeof hs)`.

Internal audit of this part: [docs/audits/2026-12-19-compaction-audit.md](../docs/audits/2026-12-19-compaction-audit.md)
(AI-assisted, not external).

## Assembly hot paths

| Architecture | File | Functions |
| --- | --- | --- |
| x86-64 (SSE2), System V and Win64 ABIs | `asm/x86_64/axl_hot.S` | `axl_ct_equal_asm`, `axl_ascii_prefix_asm` |
| AArch64 (NEON) | `asm/aarch64/axl_hot.S` | same |
| RISC-V RV64 | `asm/riscv64/axl_hot.S` | same |
| Cortex-M3/M4/M7/M33 (Thumb-2) | `asm/armv7m/axl_hot.S` | same |

Only non-cryptographic helpers are in assembly: constant-time comparison of keys and tags (branch-free
in the data, which a compiler cannot be forced to keep in C) and the ASCII fast path of UTF-8 validation.
Hand-written assembly for the ciphers themselves would break the "no home-made crypto" rule; Monocypher
stays the only implementation. MSVC builds use the C fallback.

## Fortran

`fortran/axl.f90` is a Fortran 2008 module on `ISO_C_BINDING`: CBOR writer and reader, messages,
Noise handshakes (classic, pre-shared key, hybrid) and transport, plus helpers `axl_w_reals` / `axl_read_reals` for sending numeric
vectors. `fortran/test_axl.f90` runs an encrypted session that carries a `real(8)` vector.

## Compatibility notes (for spec v0.1.2)

The C decoder mirrors the reference exactly, including three permissive cases worth tightening in the spec:
`to` may be a byte string or a time value; `cap.chain` items may be text; `args`, `meta` and `ext` may be
an untrusted-text tag instead of a map. Each is accepted by `python/volmandaat` today, so the C core accepts it too.

## Layout

```
include/axl.h            public API
src/                     CBOR, messages, Noise, tokens, session, crypto wrappers, Pico (axl_pico.c)
asm/<arch>/axl_hot.S     optional hot paths
fortran/                 Fortran binding and test
tests/                   C test-suite, vectors.h (generated), differential tests (Python ctypes)
tools/gen_vectors.py     regenerates tests/vectors.h from python/volmandaat
examples/nano_lamp.c     Nano device + host demo
examples/pico_freezer.c  Pico device (8-bit chip, installed key) + host demo
tools/avr_measure.c      what the cryptography costs on an 8-bit AVR (make avr-measure)
tools/avr_pico.c         the Pico example as AVR firmware, measured against the Python packets (make avr-pico)
bench/bench.c            benchmarks
vendor/axl_monocypher.c  Monocypher as one file, with a signature check as strict as the one of the
                         Python reference; build it in place of third_party/monocypher/monocypher.c
third_party/             Monocypher 4, BLAKE2 reference code and mlkem-native (see third_party/README.md)
```
