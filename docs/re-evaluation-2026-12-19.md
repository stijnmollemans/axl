# AXL re-evaluation, 19 December 2026

Originated by **Stijn Mollemans**. Written by Claude (Opus 5.5) at Stijn's request: compare AXL with
similar projects, look at it again from the point of view of an AI model that has to use it, change
what needs changing, and measure the result.

## 1. What else exists

| Project | What it is | Encoding | Security | Smallest target | What AXL takes or does differently |
| --- | --- | --- | --- | --- | --- |
| [MCP](https://modelcontextprotocol.io) | Tools and data for one AI host | JSON-RPC over stdio or HTTP | TLS + OAuth, left to the deployment | PC / server | AXL bridges to it 1:1 (`docs/mcp-bridge.md`); AXL adds end-to-end encryption, offline-verifiable rights and chips |
| [A2A](https://a2a-protocol.org) | Agent-to-agent tasks | JSON-RPC, gRPC, REST | TLS + OAuth / API keys | server | Bridged (`docs/a2a-bridge.md`); AXL adds per-call limits and audit |
| ANP | Decentralised agent network | JSON-LD, DID | DID-based | server | Same goal of identity without a central server; AXL uses raw Ed25519 keys, which fit a chip |
| [Agora](https://arxiv.org/abs/2410.11905) | Meta-protocol: agents negotiate a protocol document, then use routines | natural language → routines | not specified | server | Same idea as AXL plans: move repetitive exchanges out of the model. AXL makes the routine a checked, signed data structure |
| [µACP](https://datatracker.ietf.org/doc/html/draft-mallick-muacp-03) (IETF draft, expired) | Agent messaging for IoT, 4 verbs | 8-byte header + TLV, CBOR/JSON payload | OSCORE / EDHOC | ~8 kB RAM, 25 kB flash | Closest in size. No capabilities, no tool description, no AI bridge |
| [ACCP](https://datatracker.ietf.org/doc/html/draft-benzing-accp-00) (IETF draft, expired) | Compressed text frames between agents | one-line text with abbreviations | none of its own | n/a | Claims 60–90 % fewer tokens through abbreviations. AXL gets its token savings without a cryptic text format, and stays readable |
| [MCP-AX](https://datatracker.ietf.org/doc/html/draft-abbott-mcp-ax-00) (IETF draft, expired) | Tree of MCP servers down to embedded devices | MCP JSON, CBOR on serial links | per-hop | stub < 4 KiB RAM | Same reach to devices, but by extending MCP; AXL is end-to-end instead of per hop |
| CoAP + OSCORE, MQTT | IoT messaging | binary | OSCORE / TLS | microcontroller | Proven on chips, but no notion of tools, agents or rights. AXL can ride on them |
| [Gibberlink](https://techcrunch.com/2025/03/05/gibberlink-lets-ai-agents-call-each-other-in-robo-language) | Two voice agents switch to sound data | ggwave | none | phone | AXL §8 adds encryption and identity to the same idea |
| [Code execution with MCP](https://www.anthropic.com/engineering/code-execution-with-mcp) (Anthropic) | Agent writes code against tools instead of calling them one by one | code | sandbox needed | server | Measured 150,000 → 2,000 tokens. AXL plans aim at the same saving without running generated code |

Conclusion: no other project combines all four of: runs on a chip, always encrypted end to end,
rights that can be checked offline, and a direct bridge to the protocols AI hosts already speak.
That combination is still AXL's reason to exist. But the comparison also showed where AXL's own
story was weak.

## 2. Findings from an AI model's point of view

**F1. Bytes are not tokens.** Binary CBOR makes messages 50–85 % smaller on the wire. But a model
never sees the binary form; it reads JSON text. Per call, AXL text form saves only about 15 % of
tokens compared with MCP JSON (21 vs 27 tokens for a sensor read). "AXL is faster for AI because
it is binary" was true for networks, chips and sound, not for the model.

**F2. AXL's own discover result cost more tokens than MCP's tool list** (1,704 vs 1,430 for 20
tools), because every item carries a 32-byte hash that is useless to a model. → *Fixed:* the model
view (one line per tool, machine fields stay in the runtime): 649 tokens, and 178 when the
capability covers only the 5 tools a task needs.

**F3. An agent loses most of its time and tokens in round trips.** For each tool call, the model
reads its whole context again, and every intermediate result passes through it. Booking 50
invoices one call per turn means reading about 900,000 tokens. → *Fixed:* plans (§15.1). One
message carries the whole routine; the host runs and checks every step; only the summary comes
back. Measured: 2,069 input tokens instead of 28,420, even against the best case where the agent
sends all calls of a stage at once.

**F4. Certainty in finance and legal needs more than encryption.** A retry after a timeout can
book an invoice twice, and a person wants to see what will happen before it happens. → *Fixed:*
idempotency keys (`meta.idem`) and dry runs (`meta.dry`), both tested.

**F5. People must be able to read what agents do.** AXL is a translator between three parties:
people, AIs and machines. Binary and JSON covered the last two. → *Fixed:* a sentence form in
English and Dutch (`axl.explain`), for approval screens and audit logs.

**F6. Adoption is the biggest risk, not the technology.** MCP and A2A have the ecosystem. AXL should
not compete with them but be the secure, compact layer underneath and beside them. The bridges
already do that; the website and `llms.txt` now explain it to people and to AIs.

**F7. Future-proofing.** The text form is model-neutral (any model that reads JSON can speak it),
versioning has no downgrade path, and extensions live in `ext`. Open: X25519 is not safe against a
future quantum computer, and financial records are kept for years. A hybrid X25519 + ML-KEM
handshake is listed for AXL/2 (SPEC §16).

**F8. Still not audited.** AXL remains experimental until an external security audit.

## 3. What changed in v0.4

| Change | Where | Why |
| --- | --- | --- |
| Plans (`axl.plan`) with references, `each` and `return` | SPEC §15.1, `python/axl/plan.py` | F3 |
| Dry runs (`meta.dry`) | §15.2 | F4 |
| Exactly-once calls (`meta.idem`, error `conflict`) | §15.3 | F4 |
| Result projection (`meta.pick`) | §15.4 | F3 |
| Model view of discover (`catalog_text`) | §15.5, `python/axl/explain.py` | F2 |
| Sentence form EN/NL (`explain`, `python -m axl.explain`) | §15.6 | F5 |
| Reproducible benchmark and charts | `bench/` | evidence for all of the above |
| Primer teaches plans, dry runs and idempotency | `PRIMER.md` | so any model uses them |
| Website for people and AIs, with `llms.txt` | `site/` | F6 |

Not changed, on purpose: the ten verbs and the binary format (plans use `call` and `meta`, so the
C core and Nano devices are unaffected), and raw embedding exchange (models still share no vector
space, so `ext.latent` stays reserved).

## 4. The numbers

All from `bench/run.py`, reproducible; details in [`bench/README.md`](../bench/README.md).

| Measure | MCP-style | AXL | Gain |
| --- | --- | --- | --- |
| Input tokens to book 50 invoices (best case for MCP) | 28,420 | 2,069 | −93 % |
| … one call per turn | 902,022 | 2,069 | −99.8 % |
| Model turns | 4 (102) | 2 | |
| Estimated time | 85 s (358 s) | 6 s | ~15× (~60×) |
| Tokens to show 20 tools | 1,430 | 649 (178 scoped) | −55 % (−88 %) |
| Bytes for one invoice booking, encrypted | 1,116 (HTTP + TLS) | 180 | −84 % |
| Bytes to open a secure channel | 4,268, 2 round trips | 444, 1 round trip | −90 % |
| One sensor request over sound | 5.4 s | 2.4 s | −56 % |

Tokens counted with a Claude tokenizer; the time column uses stated assumptions.
