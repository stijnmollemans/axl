# AXL — Agent eXchange Language

[![Security checks](https://github.com/stijnmollemans/axl/actions/workflows/security.yml/badge.svg)](https://github.com/stijnmollemans/axl/actions/workflows/security.yml)
[![CodeQL](https://github.com/stijnmollemans/axl/actions/workflows/codeql.yml/badge.svg)](https://github.com/stijnmollemans/axl/actions/workflows/codeql.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/stijnmollemans/axl/badge)](https://scorecard.dev/viewer/?uri=github.com/stijnmollemans/axl)
[![Audit: internal, AI-assisted, 7 reports, 2026-12-22](https://img.shields.io/badge/audit-internal%20(AI--assisted)%2C%207%20reports%2C%202026--12--22-blue)](docs/audits/2026-12-22-rc1-audit.md)

A compact, always-encrypted language that lets AI agents (Claude, Grok, local and spawned agents)
talk to computers, servers, websites, IoT devices and each other, without loss and without
man-in-the-middle attacks. Conceived by Stijn Mollemans.

> Status: v1.0, release candidate 1. [What is fixed and what is still an experiment](SPEC.md#10-versioning). Reviewed in seven internal, AI-assisted audits ([reports](docs/audits)); no independent external audit. Do not use for anything safety-critical. Use at your own risk: see the [disclaimer](DISCLAIMER.md).
>
> **Website:** https://stijnmollemans.github.io/axl/ (English, Nederlands, français) · **Nederlands:** [waarom AXL](docs/waarom-axl.md) · **Français :** [pourquoi AXL](docs/pourquoi-axl.md)

## Start here

| You are | Start with | Then |
| --- | --- | --- |
| Someone who uses an assistant | [First steps](docs/first-steps.md) ([Nederlands](docs/eerste-stappen.md), [français](docs/premiers-pas.md)) | The [website](https://stijnmollemans.github.io/axl/) |
| A developer | [Quickstart](docs/quickstart.md) | [SPEC.md](SPEC.md), the [MCP bridge](docs/mcp-bridge.md), the [C core](c/README.md) |
| A language model | [PRIMER.md](PRIMER.md) (about 1,300 tokens) and [llms.txt](site/llms.txt) | [axl.schema.json](site/axl.schema.json), [errors.json](site/errors.json) |

No Python and no terminal? [Download the app](https://stijnmollemans.github.io/axl/#download) for Windows, macOS or Linux: a window
with 14 jobs from daily work to try, a checker for messages and your own e-invoices, the primer, and the command `axl` ([what is in it](app/README.md)).

With Python 3.10 or newer, two lines show it working on your own machine:

```sh
pip install "https://github.com/stijnmollemans/axl/archive/refs/heads/main.zip#subdirectory=python"
python -m axl demo          # --lang nl or --lang fr
```

A lamp carries out what an assistant's right allows, refuses the rest, signs a receipt and stops
when the right is withdrawn. The lamp is a stand-in; the keys, the encrypted channel and the
checks are real.

## The person decides, the device enforces

An assistant may do a lot on its own. For the rest the device waits for your signature on that exact
action, and the question arrives on a page on your own computer: yes, no, or yes to something else.

```sh
python -m axl person demo   # --lang nl or --lang fr
```

![A payment waits for a decision; the end of the new account number is hidden](docs/img/person-en.png)

You set how many questions an assistant may ask. A new account number is compared with your own
records before you can say yes. One button stops an assistant and withdraws its rights. It works for
Claude and other MCP clients through the bridge: [the guide](docs/person.md)
([Nederlands](docs/persoon.md), [français](docs/personne.md)).

## Choose your security mode: post-quantum or hybrid

Traffic recorded today can be decrypted later by a quantum computer. You choose how a connection
is protected; both ends get the same setting and nothing is negotiated on the wire, so a
connection cannot be talked down to a weaker mode.

| | Post-quantum (`security="pq"`) | Hybrid (`security="hybrid"`) | Classic (default) |
| --- | --- | --- | --- |
| Key exchange | ML-KEM-1024 only | X25519 + ML-KEM-768 | X25519 |
| Stays secret if | ML-KEM holds | X25519 **or** ML-KEM holds | X25519 holds |
| Identity and rights | Ed25519 + ML-DSA-87 | Ed25519, ML-DSA-87 optional | Ed25519 |
| Opening a channel | 24 kB, 1.2 ms | 2.8 kB, 0.8 ms | 0.5 kB, 0.5 ms |
| Reopening it later, with a ticket | 128 bytes | 128 bytes | 128 bytes |
| In the C core for chips | not yet | yes, with about 20 kB of free memory | yes, from the smallest chips up |
| Choose it when | your rules ask for post-quantum only (CNSA 2.0, ISM) | data must stay secret for years (BSI, ANSSI, EU guidance) | Nano chips, LoRa, sound |

A device that can only do classic can add a pre-shared key of 32 bytes, or sit behind a gateway
with a separate classic door. `python -m axl.security --keep-years 10 --rules eu` compares the
modes on your machine and advises. How to weigh it: [docs/security-modes.md](docs/security-modes.md)
([Nederlands](docs/beveiligingsmodi.md), [français](docs/modes-de-securite.md)).

## Why

MCP and A2A are easy for AIs but need JSON, HTTP and OAuth, which do not fit a microcontroller.
CoAP and MQTT are compact but know nothing about agents, tools or rights. AXL is one thin language
for both worlds. One message has an exact binary form for machines, a JSON form for AIs and a
sentence form for people.

| Measure | MCP-style | AXL | Gain |
| --- | --- | --- | --- |
| Input tokens for an agent to book 50 invoices | 28,420 (best case) – 902,022 | 2,069 | −93 % to −99.8 % |
| Time for that task (estimate) | 85–358 s | 6 s | ~15× to ~60× |
| Tokens to show 20 tools to the model | 1,430 | 649 (178 scoped) | −55 % (−88 %) |
| Bytes for one invoice booking, encrypted | 1,116 | 180 | −84 % |
| Bytes and round trips to open a secure channel | 4,268, 2 | 444, 1 | −90 % |

![Tokens to book 50 invoices](docs/img/tokens-workflow.svg)

The biggest gain comes from **plans**: one message carries a whole routine, the device checks
every step against the agent's signed rights, and only the summary goes back to the model.
Method and limits: [bench/README.md](bench/README.md). More: [docs/why-axl.md](docs/why-axl.md).

## What is in this repository

| Path | Content |
| --- | --- |
| [SPEC.md](SPEC.md) | Specification v1.0, release candidate 1 |
| [PRIMER.md](PRIMER.md) | Text that teaches a language model to speak AXL; [which models learned it](docs/models.md) |
| `python/axl/` | Reference implementation: deterministic CBOR, messages, Noise, signed rights, sessions |
| `python/axl/__main__.py` | The command `axl`: `demo`, `person`, `desk`, `ticket`, `clock`, `check`, `explain`, `encode`, `decode`, `primer`, `schema`, `errors`, `bridge`, `security` |
| `python/axl/noise.py`, `token.py`, `security.py` | The three security modes, the pre-shared key, reopening in 128 bytes, the classic door (SPEC §5.5 to §5.8) |
| `python/axl/plan.py`, `explain.py` | Plans, dry runs, exactly-once calls (SPEC §15); the sentence form in English, Dutch and French |
| `python/axl/guard.py`, `c/src/axl_guard.c` | Budget (in all or per day, week or month), signature of one or more others, withdrawing a right, signed receipt (SPEC §5.9 to §5.12, [guide](docs/certainty.md)) |
| `python/axl/person.py` | [The person decides](docs/person.md): the screen on which someone reads a question and signs yes, no or another value (SPEC §7.2) |
| `python/axl/ws.py` | [The channel over a WebSocket](docs/websocket.md), directly or behind a web server (SPEC §7.3) |
| `python/axl/bridge.py`, `mcp.py`, `a2a.py` | [MCP bridge](docs/mcp-bridge.md) and [A2A bridge](docs/a2a-bridge.md), tested against the official SDKs |
| `python/axl/invoice.py`, `bank.py`, `followup.py`, `desk.py` | [Office work](docs/office.md): e-invoices read and recomputed, bank statements (CODA) that prove a payment, a follow-up list that a later session picks up, a local door for a browser (SPEC §7.1) |
| `python/axl/till.py` | [A till ticket that proves itself](docs/till.md): the till signs every sale, refund and daily report; a customer, an employer and a bookkeeper each check them alone |
| `python/axl/clock.py` | [A time clock that worker and employer can both prove](docs/clock.md): both sign each punch and each correction, and payroll gets minutes per day |
| `python/axl/sound.py`, `gibberlink.py` | [AXL over sound](docs/sound.md) and a Gibberlink translator; tested on audio in memory, not on real loudspeakers |
| `python/axl/legacy.py`, `car.py` | Adapters for [old equipment](docs/old-devices.md) (Modbus, serial) and [cars](docs/cars.md) (OBD-II) |
| `python/axl/pico.py`, `c/src/axl_pico.c` | [Pico form](docs/pico.md) for 8-bit chips: an installed key instead of a handshake; gives up forward secrecy |
| [`c/`](c/README.md) | C core for chips: C99, no malloc, byte-compatible with Python; Fortran binding; assembly hot paths |
| [`interop/clatter/`](interop/clatter/src/main.rs) | A Rust peer on an independent library; CI checks the post-quantum patterns byte for byte |
| `python/tests/`, `python/examples/` | Over 800 tests; examples from a lamp to bookkeeping through the bridges |
| [`bench/`](bench/README.md), [`site/`](site/index.html) | The benchmark with its charts; the website with `llms.txt` |
| [`docs/landscape-2026-12-20.md`](docs/landscape-2026-12-20.md) | What else exists, what it lacks and where others are ahead |

## Try it

```sh
git clone https://github.com/stijnmollemans/axl && cd axl/python
pip install -e ".[test]"            # Python 3.10 or newer; adds the command `axl`
axl demo                            # a lamp, an assistant and a right, in plain words
axl check '{"op":"call","tool":"lamp.set","arguments":{"pct":40}}'   # names what is wrong and repairs it
python examples/quickstart.py       # a device, a right and an agent in forty lines
python examples/scenarios.py        # thirty-nine cases from daily practice
python -m pytest -q
cd ../c && make test                # the C core; cross builds and Windows: c/README.md
```

Without installing: `pip install cryptography pytest noiseprotocol==0.3.1`, then put `PYTHONPATH=.`
in front of each command (PowerShell: `$env:PYTHONPATH="."`) and write `python -m axl` for `axl`.

## Tested scenarios

Thirty-nine cases run end to end in the test suite, from bank reconciliation and a payment run with a
poisoned invoice to a Home Assistant routine, field sensors over LoRa, a care home, a stolen
laptop, car dashboards, a hotel room, a month of purchase invoices, the bank statement that proves they
were paid and a shop's till, an invoice with a false account number and a manager on leave,
a budget per day, two of three partners who sign and a shop's time clock: [description](docs/scenarios.md),
[code](python/examples/scenarios.py). The backends are simulated; the messages, rights,
encryption and logs are real.

## Old equipment, cars and the smallest chips

The C core passes its tests on old 32-bit and 64-bit processors (68000, MIPS, SPARC, PowerPC and
others). A device whose program cannot be changed, a car included, gets an adapter on the last
metre of cable: [old equipment](docs/old-devices.md) ([Nederlands](docs/oude-toestellen.md)),
[cars](docs/cars.md) ([Nederlands](docs/wagens.md)). An 8-bit chip speaks the [Pico form](docs/pico.md)
([Nederlands](docs/pico-vorm.md), [français](docs/forme-pico.md)), measured in a simulator and not
yet on a real chip.

## Roadmap

Done: the C core, the Fortran binding and assembly paths, the MCP and A2A bridges, sound, hybrid
on the chip, reopening a channel in 128 bytes, and budgets, second signatures, withdrawals and
receipts in Python and C.

Open: tests on real chips and real loudspeakers, ports for phones, tablets and Macs, and an
external security audit (last; needs an independent party). Order and reasons: [roadmap](docs/wiki/Roadmap.md).

## Community

[Contributing](CONTRIBUTING.md) · [How a change is made](docs/sdlc.md) · [Code of conduct](CODE_OF_CONDUCT.md) · [Security policy](SECURITY.md) · [Changelog](CHANGELOG.md) · [CITATION.cff](CITATION.cff) · [Wiki source](docs/wiki/Home.md)

## Credit and license

AXL was conceived by **Stijn Mollemans**, non-commercially, with one wish: that this credit is kept.

- Code: Apache License 2.0, see [LICENSE](LICENSE) and [NOTICE](NOTICE) (the NOTICE must be retained).
- Specification text: CC BY 4.0, see [LICENSE-SPEC.md](LICENSE-SPEC.md).
