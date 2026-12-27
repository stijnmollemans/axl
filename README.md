# Volmandaat

**Your AI assistant does the work. You sign.**

[![Security checks](https://github.com/stijnmollemans/axl/actions/workflows/security.yml/badge.svg)](https://github.com/stijnmollemans/axl/actions/workflows/security.yml)
[![CodeQL](https://github.com/stijnmollemans/axl/actions/workflows/codeql.yml/badge.svg)](https://github.com/stijnmollemans/axl/actions/workflows/codeql.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/stijnmollemans/axl/badge)](https://scorecard.dev/viewer/?uri=github.com/stijnmollemans/axl)
[![Audit: internal, AI-assisted, 7 reports, 2026-12-22](https://img.shields.io/badge/audit-internal%20(AI--assisted)%2C%207%20reports%2C%202026--12--22-blue)](docs/audits/2026-12-22-rc1-audit.md)

With Volmandaat an AI assistant can check e-invoices, book them and prepare payments. You sign what it
may do and up to which amount, and the program at the other end checks every request against that. For
anything more, it waits until you sign that one action. Volmandaat is made for Belgian accounting offices
and shops. It works with Claude and other MCP clients through [the bridge](docs/mcp-bridge.md).

**Nederlands:** [eerste stappen](docs/eerste-stappen.md), [kantoorwerk](docs/kantoor.md), [waarom Volmandaat](docs/waarom-volmandaat.md) · **Français :** [premiers pas](docs/premiers-pas.md), [travail de bureau](docs/bureau.md), [pourquoi Volmandaat](docs/pourquoi-volmandaat.md) · **Website:** https://stijnmollemans.github.io/axl/

![A payment waits for a decision. The end of the new account number is hidden](docs/img/person-en.png)

> Volmandaat 1.0 is experimental. We reviewed it seven times ourselves, with the help of AI ([reports](docs/audits)). No outside expert has audited it yet. Do not connect it to real payments or client files, and do not use it where a mistake can put people in danger. You use it at your own risk, see the [disclaimer](DISCLAIMER.md).

## What it does in an office

| Job | What happens |
| --- | --- |
| [E-invoices](docs/office.md) (Peppol, UBL) | The program at the other end reads them and recalculates every amount and the VAT. An invoice with a wrong total is set aside |
| [Payments](docs/person.md) | The assistant pays alone up to your limit. Above it, or for a new account number, you get a question first |
| [Bank statements](docs/office.md) (CODA) | An invoice is marked as paid when there is a line for it on the statement. The assistant's word is not enough |
| [Till tickets](docs/till.md) and [time clock](docs/clock.md) | The till signs each ticket, and the clock and the worker both sign each punch. Others can check those signatures |

The [app](docs/own-office.md) has a view for your own client files. Your assistant proposes bookings and payments there, you
approve them as one list, in the window or on your telephone, and then you get a file for your bookkeeping or your bank.

The customers and invoices in the examples are made up. We test every job again with each change, see the [scenarios](docs/scenarios.md).

## The name

This project was called AXL until December 2026. Other projects have that name too. *Volmandaat* comes from
two Dutch words, *volmacht* and *mandaat*. Both mean that you let someone act for you, and here you also set the
limits.

The message format is still called `AXL/1`, so devices that speak it go on working. That is why you
still see `axl.plan` in messages and `axl_` in the C core. Did you use AXL before? Write `import volmandaat`
instead of `import axl`, and use the command `volmandaat` instead of `axl`.

## Start here

| You are | Start with | Then |
| --- | --- | --- |
| Someone who uses an assistant | [First steps](docs/first-steps.md) ([Nederlands](docs/eerste-stappen.md), [français](docs/premiers-pas.md)) | The [website](https://stijnmollemans.github.io/axl/) |
| A developer | [Quickstart](docs/quickstart.md) | [SPEC.md](SPEC.md), the [MCP bridge](docs/mcp-bridge.md), the [C core](c/README.md) |
| A language model | [PRIMER.md](PRIMER.md) (about 1,300 tokens) and [llms.txt](site/llms.txt) | [axl.schema.json](site/axl.schema.json), [errors.json](site/errors.json) |

Would you rather not use Python or a terminal? [Download the app](https://stijnmollemans.github.io/axl/#download) for
Windows, macOS or Linux. You can try 13 jobs from daily work in it, and have it check your own e-invoices
([what is in the app](app/README.md)).

With Python 3.10 or newer, type these two lines:

```sh
pip install "https://github.com/stijnmollemans/axl/archive/refs/heads/main.zip#subdirectory=python"
python -m volmandaat demo          # --lang nl or --lang fr
```

You see an assistant that may switch a lamp. The lamp does what is allowed, refuses the rest and signs a
receipt. When you withdraw the right, it stops listening to the assistant. The lamp is simulated. The keys, the
encrypted channel and the checks are real.

## Questions you answer yourself

The assistant does small things alone. For the rest you get a question on a page on your own computer. You
say yes or no, or you change the value and say yes to that. The device waits until you have signed.

```sh
python -m volmandaat person demo   # --lang nl or --lang fr
```

You decide how many questions an assistant may ask. When an invoice has a new account number, the page hides
its last four characters. You look them up in your own records and type them in. With one button you stop
an assistant and take back its rights. Claude and other MCP clients can use this through the bridge. Read
[the guide](docs/person.md) ([Nederlands](docs/persoon.md), [français](docs/personne.md)).

## Three ways to protect a connection

Someone who records your traffic today may be able to read it later, with a quantum computer. That is why
you can choose how a connection is protected. You set the same mode on both ends. The two ends do not
negotiate about it, so nobody can talk them into a weaker one.

| | Post-quantum (`security="pq"`) | Hybrid (`security="hybrid"`) | Classic (default) |
| --- | --- | --- | --- |
| Key exchange | ML-KEM-1024 only | X25519 + ML-KEM-768 | X25519 |
| Stays secret if | ML-KEM holds | X25519 **or** ML-KEM holds | X25519 holds |
| Identity and rights | Ed25519 + ML-DSA-87 | Ed25519, ML-DSA-87 optional | Ed25519 |
| Opening a channel | 24 kB, 1.2 ms | 2.8 kB, 0.8 ms | 0.5 kB, 0.5 ms |
| Reopening it later, with a ticket | 128 bytes | 128 bytes | 128 bytes |
| In the C core for chips | not yet | yes, with about 20 kB of free memory | yes, from the smallest chips up |
| Choose it when | your rules ask for post-quantum only (CNSA 2.0, ISM) | data must stay secret for years (BSI, ANSSI, EU guidance) | Nano chips, LoRa, sound |

A device that can only do classic can also use a shared key of 32 bytes, or you put it behind a gateway with a
separate entrance for classic devices. Run `python -m volmandaat.security --keep-years 10 --rules eu` to compare the
modes on your own machine and get advice. More about the choice: [docs/security-modes.md](docs/security-modes.md)
([Nederlands](docs/beveiligingsmodi.md), [français](docs/modes-de-securite.md)).

## What we measured

MCP and A2A work well for AI apps, but they need JSON, HTTP and usually OAuth, and that does not fit on a
microcontroller. CoAP and MQTT are compact, but they have no agents, tools or rights. Volmandaat is one small
language for both. A machine gets a message in binary, an AI gets it as JSON, and a person can read it as a
sentence.

| Measure | MCP-style | Volmandaat | Gain |
| --- | --- | --- | --- |
| Input tokens for an agent to book 50 invoices | 28,420 (best case) – 902,022 | 2,069 | −93 % to −99.8 % |
| Time for that task (estimate) | 85–358 s | 6 s | ~15× to ~60× |
| Tokens to show 20 tools to the model | 1,430 | 649 (178 scoped) | −55 % (−88 %) |
| Bytes for one invoice booking, encrypted | 1,116 | 180 | −84 % |
| Bytes and round trips to open a secure channel | 4,268, 2 | 444, 1 | −90 % |

![Tokens to book 50 invoices](docs/img/tokens-workflow.svg)

The biggest gain comes from plans. The assistant sends the whole routine in one message, the device checks
each step against the signed rights, and the model only gets the summary back. How we measured, and what the
numbers do not say: [bench/README.md](bench/README.md). More examples: [docs/why-volmandaat.md](docs/why-volmandaat.md).

## What is in this repository

| Path | Content |
| --- | --- |
| [SPEC.md](SPEC.md) | Specification v1.0 |
| [PRIMER.md](PRIMER.md) | Text that teaches a language model to speak Volmandaat. See [which models learned it](docs/models.md) |
| `python/volmandaat/` | Reference implementation: deterministic CBOR, messages, Noise, signed rights, sessions |
| `python/volmandaat/__main__.py` | The command `volmandaat`: `demo`, `person`, `desk`, `ticket`, `clock`, `check`, `explain`, `encode`, `decode`, `primer`, `schema`, `errors`, `bridge`, `security` |
| `python/volmandaat/noise.py`, `token.py`, `security.py` | The three security modes, the pre-shared key, reopening in 128 bytes, the classic door (SPEC §5.5 to §5.8) |
| `python/volmandaat/plan.py`, `explain.py` | Plans, dry runs, exactly-once calls (SPEC §15), and the sentence form in English, Dutch and French |
| `python/volmandaat/guard.py`, `c/src/axl_guard.c` | Budget (in all or per day, week or month), signature of one or more others, withdrawing a right, signed receipt (SPEC §5.9 to §5.12, [guide](docs/certainty.md)) |
| `python/volmandaat/person.py` | [The page with questions](docs/person.md), where someone signs yes, no or another value (SPEC §7.2) |
| `python/volmandaat/ws.py` | [The channel over a WebSocket](docs/websocket.md), directly or behind a web server (SPEC §7.3) |
| `python/volmandaat/bridge.py`, `mcp.py`, `a2a.py` | [MCP bridge](docs/mcp-bridge.md) and [A2A bridge](docs/a2a-bridge.md), tested against the official SDKs |
| `python/volmandaat/invoice.py`, `bank.py`, `followup.py`, `desk.py` | [Office work](docs/office.md): e-invoices, bank statements (CODA), a follow-up list for the next session, and a local page for a browser (SPEC §7.1) |
| `python/volmandaat/till.py` | [Signed till tickets](docs/till.md): the till signs every sale, refund and daily report, and a customer, an employer or a bookkeeper can check them |
| `python/volmandaat/clock.py` | [A time clock](docs/clock.md) with signatures of the worker and the employer. Payroll gets minutes per day |
| `python/volmandaat/sound.py`, `gibberlink.py` | [Volmandaat over sound](docs/sound.md) and a Gibberlink translator. Tested with audio in memory, not yet with real loudspeakers |
| `python/volmandaat/legacy.py`, `car.py` | Adapters for [old equipment](docs/old-devices.md) (Modbus, serial) and [cars](docs/cars.md) (OBD-II) |
| `python/volmandaat/pico.py`, `c/src/axl_pico.c` | [Pico form](docs/pico.md) for 8-bit chips, with an installed key instead of a handshake. This gives up forward secrecy |
| [`c/`](c/README.md) | C core for chips (C99, no malloc, the same bytes as Python), a Fortran binding and some assembly for speed |
| [`interop/clatter/`](interop/clatter/src/main.rs) | A Rust program on another library. CI compares the post-quantum patterns with it byte for byte |
| `python/tests/`, `python/examples/` | Over 1,000 tests, and examples from a lamp to bookkeeping through the bridges |
| [`bench/`](bench/README.md), [`site/`](site/index.html) | The benchmark with its charts, and the website with `llms.txt` |
| [`docs/landscape-2026-12-20.md`](docs/landscape-2026-12-20.md) | Other protocols: what they lack and where they are ahead |

## Try it

```sh
git clone https://github.com/stijnmollemans/axl && cd axl/python
pip install -e ".[test]"            # Python 3.10 or newer, adds the command `volmandaat`
volmandaat demo                         # an assistant that may switch a lamp
volmandaat check '{"op":"call","tool":"lamp.set","arguments":{"pct":40}}'   # names what is wrong and repairs it
python examples/quickstart.py       # a device, a right and an agent in forty lines
python examples/scenarios.py        # thirty-nine cases from daily practice
python -m pytest -q
cd ../c && make test                # the C core. Cross builds and Windows: c/README.md
```

You can also run it without installing. Type `pip install cryptography pytest noiseprotocol==0.3.1`, then put `PYTHONPATH=.`
in front of each command (PowerShell: `$env:PYTHONPATH="."`) and write `python -m volmandaat` for `volmandaat`.

## Tested scenarios

The test suite plays thirty-nine cases from start to finish. In the office, for example: a month of purchase
invoices, the bank statement that shows which ones were paid, a forged account number, a stolen laptop, a
payment that two of three partners sign, and a shop's time clock. There are also cases with Home
Assistant, field sensors over LoRa, a care home, cars and a hotel room. Read the
[descriptions](docs/scenarios.md) or the [code](python/examples/scenarios.py). The bank, the ledger and the
devices are simulated. The messages, rights, encryption and logs are real.

## Old equipment, cars and the smallest chips

The C core passes its tests on old 32-bit and 64-bit processors, such as the 68000, MIPS, SPARC and PowerPC.
Some devices run a program that you cannot change, and a car is one of them. You put a small adapter
next to those: see [old equipment](docs/old-devices.md) ([Nederlands](docs/oude-toestellen.md)) and
[cars](docs/cars.md) ([Nederlands](docs/wagens.md)). For 8-bit chips there is the [Pico form](docs/pico.md)
([Nederlands](docs/pico-vorm.md), [français](docs/forme-pico.md)). We measured it in a simulator, not yet
on a real chip.

## Roadmap

We still have to test on real chips and with real loudspeakers, and make versions for phones, tablets and Macs.
The external security audit comes last, and an independent party has to do it. The [roadmap](docs/wiki/Roadmap.md)
shows what is done and in which order the rest follows.

## Community

[Contributing](CONTRIBUTING.md) · [How a change is made](docs/sdlc.md) · [Code of conduct](CODE_OF_CONDUCT.md) · [Security policy](SECURITY.md) · [Changelog](CHANGELOG.md) · [CITATION.cff](CITATION.cff) · [Wiki source](docs/wiki/Home.md)

## Credit and license

Volmandaat was conceived by **Stijn Mollemans**, non-commercially, with one wish: that this credit is kept.

- Code: Apache License 2.0, see [LICENSE](LICENSE) and [NOTICE](NOTICE) (the NOTICE must be retained).
- Specification text: CC BY 4.0, see [LICENSE-SPEC.md](LICENSE-SPEC.md).
