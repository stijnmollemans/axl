# AXL — Agent eXchange Language

[![Security checks](https://github.com/stijnmollemans/axl/actions/workflows/security.yml/badge.svg)](https://github.com/stijnmollemans/axl/actions/workflows/security.yml)
[![CodeQL](https://github.com/stijnmollemans/axl/actions/workflows/codeql.yml/badge.svg)](https://github.com/stijnmollemans/axl/actions/workflows/codeql.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/stijnmollemans/axl/badge)](https://scorecard.dev/viewer/?uri=github.com/stijnmollemans/axl)
[![Audit: internal, AI-assisted, 6 reports, 2026-12-20](https://img.shields.io/badge/audit-internal%20(AI--assisted)%2C%206%20reports%2C%202026--12--20-blue)](docs/audits/2026-12-20-c-guard-audit.md)

**Originated by Stijn Mollemans.** A compact, always-encrypted language that lets AI agents (Claude, Grok,
local and spawned agents) talk to computers, servers, websites, IoT devices and each other —
without loss and without man-in-the-middle attacks.

> Status: v0.8, experimental. Internal AI-assisted audits done ([core, round 1](docs/audits/2026-12-19-internal-audit.md), [core, round 2](docs/audits/2026-12-19-internal-audit-round-2.md), [post-quantum](docs/audits/2026-12-19-post-quantum-audit.md), [hybrid in C, pre-shared key and reopening](docs/audits/2026-12-19-compaction-audit.md), [budgets, approvals, withdrawals and receipts](docs/audits/2026-12-20-certainty-audit.md), [the same on a chip](docs/audits/2026-12-20-c-guard-audit.md)); no independent external audit yet. Do not use for anything safety-critical. Use at your own risk: see the [disclaimer](DISCLAIMER.md).
>
> **Website:** https://stijnmollemans.github.io/axl/ (English, Nederlands, français) · **For AIs:** [llms.txt](site/llms.txt) · **Nederlands:** [waarom AXL](docs/waarom-axl.md) · **Français :** [pourquoi AXL](docs/pourquoi-axl.md)

## Start here

| You are | Start with | Then |
| --- | --- | --- |
| Someone who uses an assistant at work or at home | [First steps](docs/first-steps.md) ([Nederlands](docs/eerste-stappen.md), [français](docs/premiers-pas.md)): what AXL does for you, without jargon, and what it cannot do yet | The [website](https://stijnmollemans.github.io/axl/), with the questions people ask |
| A developer | [Quickstart](docs/quickstart.md): a device, a signed right and an agent in ten minutes | [SPEC.md](SPEC.md), the [MCP bridge](docs/mcp-bridge.md), the [C core](c/README.md) |
| A language model, or someone who gives AXL to one | [PRIMER.md](PRIMER.md) (about 1,000 tokens) and [llms.txt](site/llms.txt) | [axl.schema.json](site/axl.schema.json) (a message), [errors.json](site/errors.json) (what to do after each error) |

Two lines show it working on your own machine (Python 3.10 or newer):

```sh
pip install "https://github.com/stijnmollemans/axl/archive/refs/heads/main.zip#subdirectory=python"
python -m axl demo          # --lang nl or --lang fr
```

An owner gives an assistant a right on a lamp, up to 60 %. The lamp carries out 40 %, refuses 90 %,
checks a trial run without running it, signs a receipt, refuses a stranger who copied the right,
and refuses everything once the right is withdrawn. The lamp is a stand-in; the keys, the
encrypted channel and the checks are real.

## Choose your security mode: post-quantum or hybrid

Traffic recorded today can be decrypted later by a quantum computer. AXL lets **you** choose how a
connection is protected; both ends get the same setting and nothing is negotiated on the wire, so a
connection cannot be talked down to a weaker mode.

| | Post-quantum (`security="pq"`) | Hybrid (`security="hybrid"`) | Classic (default) |
| --- | --- | --- | --- |
| Key exchange | ML-KEM-1024 only | X25519 + ML-KEM-768 | X25519 |
| Stays secret if | ML-KEM holds | X25519 **or** ML-KEM holds | X25519 holds |
| Identity and rights | Ed25519 + ML-DSA-87 | Ed25519, ML-DSA-87 optional | Ed25519 |
| Opening a channel | 24 kB, 1.2 ms | 2.8 kB, 0.8 ms | 0.5 kB, 0.5 ms |
| Reopening it later, with a ticket | 128 bytes | 128 bytes | 128 bytes |
| In the C core for chips | not yet | yes, with about 20 kB of free memory | yes, from the smallest chips up |
| Choose it when | your rules ask for post-quantum only (CNSA 2.0, ISM), or identities and rights must resist a quantum computer too | data must stay secret for years: what European guidance (BSI, ANSSI, EU) recommends | Nano chips, LoRa, sound |

```sh
python -m axl.security --keep-years 10 --rules eu     # compares the modes on your machine and advises
```

**Classic stays** for small, old and other devices that cannot do more. Such a device can add a
pre-shared key of 32 bytes, which keeps recorded traffic secret from a quantum computer at no cost
in bytes, or sit behind a gateway that has a separate classic door with its own list of allowed
tools. **The large first contact is paid once:** with reopening switched on, every later
connection costs 128 bytes in each mode, instead of 0.5, 2.8 or 24 kB.

How to weigh it, in plain words: [docs/security-modes.md](docs/security-modes.md)
([Nederlands](docs/beveiligingsmodi.md), [français](docs/modes-de-securite.md)). Specification: [SPEC §5.5](SPEC.md#55-security-modes-classic-hybrid-post-quantum).

## Why

Agent protocols such as MCP and A2A are easy for AIs but need JSON, HTTP and OAuth, which do not
fit a microcontroller. IoT protocols such as CoAP and MQTT are compact but know nothing about agents,
tools or capabilities. AXL is one thin language on proven building blocks for both worlds.

AXL is an interpreter: one message has an exact binary form for machines, a JSON form for AIs
and a sentence form for people.

### Measured gains

| Measure | MCP-style | AXL | Gain |
| --- | --- | --- | --- |
| Input tokens for an agent to book 50 invoices | 28,420 (best case) – 902,022 | 2,069 | −93 % to −99.8 % |
| Time for that task (estimate) | 85–358 s | 6 s | ~15× to ~60× |
| Tokens to show 20 tools to the model | 1,430 | 649 (178 scoped) | −55 % (−88 %) |
| Bytes for one invoice booking, encrypted | 1,116 | 180 | −84 % |
| Bytes and round trips to open a secure channel | 4,268, 2 | 444, 1 | −90 % |

![Tokens to book 50 invoices](docs/img/tokens-workflow.svg)

![Time to book 50 invoices](docs/img/time-workflow.svg)

The biggest gain for AI comes from **plans**: one message carries a whole routine, the device or
service checks every step against the agent's signed rights, and only the summary goes back to the
model. Method and limits: [bench/README.md](bench/README.md). Use cases: [docs/why-axl.md](docs/why-axl.md).
Why these changes: [docs/re-evaluation-2026-12-19.md](docs/re-evaluation-2026-12-19.md).

## What is in this repository

| Path | Content |
| --- | --- |
| [SPEC.md](SPEC.md) | Specification v0.8 |
| [PRIMER.md](PRIMER.md) | Paste-into-the-prompt text that teaches any LLM to speak AXL |
| `python/axl/__main__.py`, `check.py`, `demo.py` | The command `axl` (or `python -m axl`): `demo` plays a first story in English, Dutch or French; `check` says what is wrong with a message and prints the repair, also for a JSON-RPC tool call from another protocol; `explain`, `encode`, `decode`, `primer`, `schema`, `errors`; `bridge` and `security` as before |
| [`docs/quickstart.md`](docs/quickstart.md), [`docs/first-steps.md`](docs/first-steps.md) | Two ways in: for developers and people who build with AI, and for people who use an assistant ([Nederlands](docs/eerste-stappen.md), [français](docs/premiers-pas.md)) |
| `python/axl/` | Reference implementation: deterministic CBOR, message codec, Noise (NN, KK, IK, XX, N, K), capability tokens, channel-bound sessions |
| `python/axl/noise.py`, `token.py`, `security.py` | The three security modes (SPEC §5.5, §5.6): hybrid `*hfs` patterns (X25519 + ML-KEM-768), post-quantum `pq*` patterns (ML-KEM-1024), ML-DSA-87 signatures on `hello` and tokens; `python -m axl.security` compares them and advises (English, Dutch, French); pre-shared key patterns (§5.5.3); `link.Tickets` reopens a channel in 128 bytes (§5.8); `bridge.Door` is the classic door of a gateway (§5.5.4) |
| [`interop/clatter/`](interop/clatter/src/main.rs) | A small Rust peer on the independent `clatter` library; CI checks that Python and Rust agree byte for byte on the post-quantum patterns |
| `python/axl/plan.py`, `explain.py` | Plans, dry runs, exactly-once calls, result projection (SPEC §15); sentence form in English, Dutch and French; model view of `discover` |
| `python/axl/guard.py`, `c/src/axl_guard.c`, [`docs/certainty.md`](docs/certainty.md) | Certainty around one action (SPEC §5.9 to §5.12): a budget over many calls, a second signature on one exact call (four eyes), withdrawing a right with everything passed on from it, and a receipt signed by the device that anyone can check offline. In the Python reference and, since v0.8, in the C core: a chip counts, checks and signs by itself for about 10 kB of program memory (example `c/examples/nano_pump.c`) |
| [`docs/landscape-2026-12-20.md`](docs/landscape-2026-12-20.md) | What else exists (MCP, A2A, DCP, µACP, LAP, SLIM, IronMesh, the IETF working group), what it lacks, and where the others are ahead |
| [`docs/more-use-cases-2026-12-20.md`](docs/more-use-cases-2026-12-20.md) | A second search for cases other agent protocols do not cover: what was found, nine cases built and tested (scenarios 22 to 30), and what AXL cannot do yet. Nederlands: [`meer-toepassingen-2026-12-20.md`](docs/meer-toepassingen-2026-12-20.md) |
| [`bench/`](bench/README.md) | Reproducible benchmark and the charts |
| [`site/`](site/index.html) | The website, with `llms.txt` for AIs |
| `python/tests/` | Over 500 tests, including RFC 8949 vectors, interop with the official MCP Python SDK (both directions, MCP 2025-11-25 and 2026-07-28), interop with the independent `noiseprotocol` library, and regression tests for every finding of the security review |
| `python/axl/bridge.py`, `mcp.py`, `schema.py`, `link.py` | [MCP ⇄ AXL bridge](docs/mcp-bridge.md): MCP servers as AXL tools and AXL devices as MCP tools for Claude, with capability checks, schema validation, description pinning and a hash-chained audit log; JSON Schema ⇄ mini-notation; AXL over TCP |
| `python/axl/a2a.py` | [A2A ⇄ AXL bridge](docs/a2a-bridge.md) (A2A v1.0, JSON-RPC): A2A agents as AXL tools and AXL devices as one A2A agent with an Agent Card, per-key skill allow-lists, untrusted-text marking, skill pinning and audit; interop-tested with the official `a2a-sdk` |
| `python/examples/a2a_bridge_demo.py` | An A2A client books a Belgian invoice (21 % VAT, OGM) and moves a robot arm through AXL; the device's token refuses a move outside its limits |
| `python/examples/mcp_bridge_demo.py` | Belgian bookkeeping MCP server used by an AXL agent (invoice limit EUR 5,000 in the token), and a robot arm used from MCP |
| [`c/`](c/README.md) | C core for every chip (Nano profile and up): C99, no malloc, byte-compatible with Python, Monocypher crypto; classic, pre-shared key and hybrid handshakes (ML-KEM-768 from mlkem-native, can be left out) and reopening; Fortran binding; assembly hot paths for x86-64, AArch64, RISC-V and Cortex-M; tested on Linux, macOS, Windows, ARM, RISC-V, big-endian and Cortex-M0/M4 |
| `python/axl/sound.py`, `gibberlink.py`, [`docs/sound.md`](docs/sound.md) | AXL over sound (ggwave tones): beacon, handshake, `hello` and messages between a loudspeaker and a microphone, with replay and damage checks; and a translator between Gibberlink text and AXL in both directions. Tested on real ggwave audio in memory, not yet on real loudspeakers. Dutch guide: [docs/geluid.md](docs/geluid.md) |
| `python/axl/legacy.py`, `car.py` | Adapters for equipment that cannot run AXL itself: Modbus RTU controllers and serial line devices ([old equipment](docs/old-devices.md)), and cars through an OBD-II adapter ([cars](docs/cars.md)); both also tested against emulators written by other people |
| `python/axl/pico.py`, `c/src/axl_pico.c`, [`docs/pico.md`](docs/pico.md) | Pico profile (SPEC §5.7) for 8-bit chips that are too small for a handshake: an installed key, XChaCha20-Poly1305, sessions of two short packets. Fits an ATmega328P (24.8 kB of 32 kB; 9 ms to open a session). It gives up forward secrecy and identity by signature, and the guide says so first ([Nederlands](docs/pico-vorm.md), [français](docs/forme-pico.md)) |
| `python/examples/lamp_demo.py` | An agent controls a lamp over UDP: Noise IK, datagram mode, mutual hello, device-bound capability, token-hash caching |

## Try it

```sh
git clone https://github.com/stijnmollemans/axl && cd axl/python
pip install -e ".[test]"            # Python 3.10 or newer; adds the command `axl`
axl demo                            # a lamp, an assistant and a right, in plain words
axl check '{"op":"call","tool":"lamp.set","arguments":{"pct":40}}'   # names what is wrong and repairs it
python -m pytest -q
python examples/quickstart.py       # a device, a right and an agent in forty lines
python examples/lamp_demo.py        # the same over UDP, at the level of packets
python examples/mcp_bridge_demo.py
python examples/plan_demo.py
```

Without installing: `pip install cryptography pytest noiseprotocol==0.3.1`, then put `PYTHONPATH=.`
in front of each command (PowerShell: `$env:PYTHONPATH="."`) and write `python -m axl` for `axl`.

Output of `lamp_demo.py`:


```
agent -> lamp {"on":true,"pct":40}     308 bytes on the wire | lamp says: {"on":true,"pct":40}
agent -> lamp {"pct":90}                87 bytes on the wire | lamp says: {"msg":"argument 'pct'=90 outside [0, 60]","code":"denied"}
agent -> lamp {"pct":10}                86 bytes on the wire | lamp says: {"on":true,"pct":10}
```

The first call carries the full capability token; later calls send only its 32-byte hash.
Each UDP packet carries an 8-byte counter so lost or reordered packets do not break the channel.

C core (any platform with a C99 compiler; see [c/README.md](c/README.md) for cross builds and Windows):

```sh
cd c
make test && make example && make fortran
```

## Focus

Repetitive work where time savings and certainty matter: robotics and machines, white-collar
processes such as administration, finance and legal, and also homes, farms, care, factories,
logistics, IT operations, old equipment and cars (see the tested scenarios below).

## Tested scenarios

Thirty cases from daily practice run end to end in the test suite ([description](docs/scenarios.md),
[code](python/examples/scenarios.py)): bank reconciliation, a payment run with a poisoned invoice,
shelf labels, charging points under a peak limit, a cobot cell over a lossy link, a GDPR access
request, a Home Assistant evening routine, field sensors and a valve over LoRa, a night round in a
care home, a maintenance window on one machine, a parcel locker, IT operations, one filing in the
three security modes, a 1990s controller and a shop scale behind an adapter, the dashboards of
twenty car makes through the diagnostic socket, the screen in the car with the maker's cloud, an
8-bit chip of a few euros that speaks AXL itself with an installed key (Pico), payments with a
second signature and a day budget, a stolen laptop whose rights are withdrawn, a signed receipt
for a filing, a dosing pump that counts what it gave, and nine cases that a second search showed
other agent protocols do not cover ([docs/more-use-cases-2026-12-20.md](docs/more-use-cases-2026-12-20.md),
[Nederlands](docs/meer-toepassingen-2026-12-20.md)): home charging of a company car with a receipt
signed by the wallbox, a pump station without a network, a battery water meter that sleeps, robots
of two makers in one old lift, a school lab, a home battery that helps the grid, the cold chain at
the loading dock, an auditor who reads one financial year, and a hotel room for the guest's own
assistant.
The backends are simulated; the messages, capabilities, encryption and logs are real.

    cd python && PYTHONPATH=. python examples/scenarios.py

## Old equipment and cars

AXL runs as it is on old 32-bit and 64-bit processors: the C core passes its full test-suite on
the 68000 family, MIPS, SPARC, PA-RISC, PowerPC, Alpha and SuperH. Devices whose program cannot be
changed get an adapter on the last metre of cable. A car is such a device: the adapter reads the
dashboard of every make through the diagnostic socket. What was measured and what is still open:
[docs/old-devices.md](docs/old-devices.md) ([Nederlands](docs/oude-toestellen.md)) and
[docs/cars.md](docs/cars.md) ([Nederlands](docs/wagens.md)).

Chips that are too small for the handshake (an 8-bit chip needs about 40 seconds for it) speak the
**Pico** form: a key is installed once, and a session then opens in 9 milliseconds. The whole
firmware of the example fits an ATmega328P, the chip of an Arduino Uno. Pico gives up forward
secrecy: whoever reads the key out of the chip can read every recording of that device. When to
use it and when not: [docs/pico.md](docs/pico.md) ([Nederlands](docs/pico-vorm.md),
[français](docs/forme-pico.md)). Measured in a simulator, not yet on a real chip.

## Roadmap

1. C implementation for the Nano profile, portable to ARM and non-ARM, Windows and Linux, with size measurements (done, see [c/README.md](c/README.md))
2. Fortran binding and assembly hot paths per architecture (done)
3. Bridges: MCP ⇄ AXL (done, see [docs/mcp-bridge.md](docs/mcp-bridge.md)) and A2A ⇄ AXL (done, see [docs/a2a-bridge.md](docs/a2a-bridge.md))
4. Sound binding on ggwave with a Gibberlink translator in both directions (done in Python, see [docs/sound.md](docs/sound.md); tests on real loudspeakers and a C example for small chips are open)
5. Hybrid protection in the C core, and a pre-shared key for chips too small for it (done, see [c/README.md](c/README.md))
6. Certainty around one action: withdrawing a right (token revocation), a second signature on one exact call, budgets over many calls, signed receipts (done: in Python in v0.7 and in the C core for chips in v0.8, see [docs/certainty.md](docs/certainty.md); a test on a real chip is open)
7. Phones, tablets and Macs: WebSocket and HTTP, AXL in the browser, serial, Bluetooth LE, QR and NFC discovery (planned)
8. Smaller hybrid and post-quantum messages: a channel is reopened in 128 bytes in every mode; checked, audited internally and on the sites (done for every contact after the first, see [docs/security-modes.md](docs/security-modes.md); the first contact cannot shrink below the size of the keys and signatures)
9. External security audit (last; needs an independent party)

The classic mode stays available in every step, for small, old or otherwise incompatible devices.

The order, the reason each step is still needed and the design notes are in the [roadmap](docs/wiki/Roadmap.md), last reviewed on 2026-12-20.

## Community

- [Contributing](CONTRIBUTING.md) · [Code of conduct](CODE_OF_CONDUCT.md) · [Security policy](SECURITY.md) · [Changelog](CHANGELOG.md)
- Cite AXL with [CITATION.cff](CITATION.cff)
- Wiki source: [docs/wiki](docs/wiki/Home.md)

## Disclaimer

Use AXL at your own risk. It is experimental and offered as is, without warranty; to the extent
the law allows, the author and contributors accept no liability for damage from its use (Apache
2.0, sections 7 and 8). The audit is internal and AI-assisted, not an external certification.
Full text in English and Dutch: [DISCLAIMER.md](DISCLAIMER.md).

## Credit and license

AXL was conceived by **Stijn Mollemans**, non-commercially, with one wish: that this credit is kept.

- Code: Apache License 2.0 — see [LICENSE](LICENSE) and [NOTICE](NOTICE) (the NOTICE must be retained).
- Specification text: CC BY 4.0 — see [LICENSE-SPEC.md](LICENSE-SPEC.md).

---

**Nederlands:** AXL is bedacht door Stijn Mollemans: een snelle, altijd versleutelde taal waarmee AI-agents
met computers, servers, websites, IoT en elkaar praten, zonder verlies en zonder
man-in-the-middle-aanvallen.
