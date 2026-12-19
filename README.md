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
| `python/tests/` | 55 tests, including RFC 8949 vectors and interop with the independent `noiseprotocol` library |
| `python/examples/lamp_demo.py` | An agent controls a lamp over UDP: Noise IK, capability check, token-hash caching |

## Try it

```sh
cd python
pip install cryptography pytest noiseprotocol==0.3.1
PYTHONPATH=. python -m pytest -q
PYTHONPATH=. python examples/lamp_demo.py
```

Demo output:

```
agent -> lamp {"on":true,"pct":40}     245 bytes on the wire | lamp says: {"on":true,"pct":40}
agent -> lamp {"pct":90}                79 bytes on the wire | lamp says: {"msg":"argument 'pct'=90 outside [0, 60]","code":"denied"}
agent -> lamp {"pct":10}                78 bytes on the wire | lamp says: {"on":true,"pct":10}
```

The first call carries the full capability token; later calls send only its 32-byte hash.

## Roadmap

1. C implementation for the Nano profile (ESP32, RP2040) and size measurements
2. Bridges: MCP ⇄ AXL and A2A ⇄ AXL
3. Acoustic binding on ggwave (Gibberlink-style AI-to-AI mode)
4. Security review of the Noise and token code

## Credit and license

AXL was conceived by **Stijn Mollemans**, non-commercially, with one wish: that this credit is kept.

- Code: Apache License 2.0 — see [LICENSE](LICENSE) and [NOTICE](NOTICE) (the NOTICE must be retained).
- Specification text: CC BY 4.0 — see [LICENSE-SPEC.md](LICENSE-SPEC.md).

---

**Nederlands:** AXL is bedacht door Stijn Mollemans: een snelle, altijd versleutelde taal waarmee AI-agents
met computers, servers, websites, IoT en elkaar praten, zonder verlies en zonder
man-in-the-middle-aanvallen.
