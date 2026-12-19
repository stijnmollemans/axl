# AXL — Agent eXchange Language

**Originated by Stijn Mollemans.** A compact, always-encrypted language that lets AI agents (Claude, Grok,
local and spawned agents) talk to computers, servers, websites, IoT devices and each other —
without loss and without man-in-the-middle attacks.

> Status: v0.1, experimental. Not yet audited. Do not use for anything safety-critical.

## Why

Agent protocols such as MCP and A2A are easy for AIs but need JSON, HTTP and OAuth, which do not
fit a microcontroller. IoT protocols such as CoAP and MQTT are compact but know nothing about agents,
tools or capabilities. AXL is one thin language on proven building blocks for both worlds.

| | AXL | MCP-style JSON-RPC |
| --- | --- | --- |
| "Read the temperature" request | **15 bytes** | 86 bytes |
| Encryption | always (Noise) | delegated to TLS |
| Rights | signed, attenuable capability tokens, verified offline | OAuth server |
| Smallest target | microcontroller (Nano profile) | PC / server |

## What is in this repository

| Path | Content |
| --- | --- |
| [SPEC.md](SPEC.md) | Specification v0.1 |
| [PRIMER.md](PRIMER.md) | Paste-into-the-prompt text that teaches any LLM to speak AXL |
| `python/axl/` | Reference implementation: deterministic CBOR, message codec, Noise (NN, KK, IK, XX, N, K), capability tokens, channel-bound sessions |
| `python/tests/` | 160 tests, including RFC 8949 vectors, interop with the official MCP Python SDK (both directions, MCP 2025-11-25 and 2026-07-28), interop with the independent `noiseprotocol` library, and regression tests for every finding of the security review |
| `python/axl/bridge.py`, `mcp.py`, `schema.py`, `link.py` | [MCP ⇄ AXL bridge](docs/mcp-bridge.md): MCP servers as AXL tools and AXL devices as MCP tools for Claude, with capability checks, schema validation, description pinning and a hash-chained audit log; JSON Schema ⇄ mini-notation; AXL over TCP |
| `python/axl/a2a.py` | [A2A ⇄ AXL bridge](docs/a2a-bridge.md) (A2A v1.0, JSON-RPC): A2A agents as AXL tools and AXL devices as one A2A agent with an Agent Card, per-key skill allow-lists, untrusted-text marking, skill pinning and audit; interop-tested with the official `a2a-sdk` |
| `python/examples/a2a_bridge_demo.py` | An A2A client books a Belgian invoice (21 % VAT, OGM) and moves a robot arm through AXL; the device's token refuses a move outside its limits |
| `python/examples/mcp_bridge_demo.py` | Belgian bookkeeping MCP server used by an AXL agent (invoice limit EUR 5,000 in the token), and a robot arm used from MCP |
| [`c/`](c/README.md) | C core for every chip (Nano profile and up): C99, no malloc, byte-compatible with Python, Monocypher crypto; Fortran binding; assembly hot paths for x86-64, AArch64, RISC-V and Cortex-M; tested on Linux, macOS, Windows, ARM, RISC-V, big-endian and Cortex-M0/M4 |
| `python/examples/lamp_demo.py` | An agent controls a lamp over UDP: Noise IK, datagram mode, mutual hello, device-bound capability, token-hash caching |

## Try it

```sh
cd python
pip install cryptography pytest noiseprotocol==0.3.1
PYTHONPATH=. python -m pytest -q
PYTHONPATH=. python examples/lamp_demo.py
PYTHONPATH=. python examples/mcp_bridge_demo.py
```

Demo output:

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

Repetitive work where time savings and certainty matter: robotics and machines, and white-collar
processes such as administration, finance and legal.

## Roadmap

1. C implementation for the Nano profile, portable to ARM and non-ARM, Windows and Linux, with size measurements (done, see [c/README.md](c/README.md))
2. Fortran binding and assembly hot paths per architecture (done)
3. Bridges: MCP ⇄ AXL (done, see [docs/mcp-bridge.md](docs/mcp-bridge.md)) and A2A ⇄ AXL (done, see [docs/a2a-bridge.md](docs/a2a-bridge.md))
4. Acoustic binding on ggwave (Gibberlink-style AI-to-AI mode)
5. External security audit

## Community

- [Contributing](CONTRIBUTING.md) · [Code of conduct](CODE_OF_CONDUCT.md) · [Security policy](SECURITY.md) · [Changelog](CHANGELOG.md)
- Cite AXL with [CITATION.cff](CITATION.cff)
- Wiki source: [docs/wiki](docs/wiki/Home.md)

## Credit and license

AXL was conceived by **Stijn Mollemans**, non-commercially, with one wish: that this credit is kept.

- Code: Apache License 2.0 — see [LICENSE](LICENSE) and [NOTICE](NOTICE) (the NOTICE must be retained).
- Specification text: CC BY 4.0 — see [LICENSE-SPEC.md](LICENSE-SPEC.md).

---

**Nederlands:** AXL is bedacht door Stijn Mollemans: een snelle, altijd versleutelde taal waarmee AI-agents
met computers, servers, websites, IoT en elkaar praten, zonder verlies en zonder
man-in-the-middle-aanvallen.
