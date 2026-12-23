# Volmandaat benchmark

Reproducible measurements behind the charts in the README, the website and
[`docs/why-volmandaat.md`](../docs/why-volmandaat.md).

```sh
pip install cryptography "tokenizers<0.22"
# optional: the legacy Claude tokenizer that shipped with anthropic==0.18.1
pip download --no-deps anthropic==0.18.1 -d /tmp/a && python -m zipfile -e /tmp/a/anthropic-0.18.1-py3-none-any.whl /tmp/a/x
python bench/run.py --tokenizer /tmp/a/x/anthropic/tokenizer.json   # writes bench/results.json
python bench/charts.py                                             # writes docs/img and site/img
```

## What is measured, and how

| Measure | Method |
| --- | --- |
| Message bytes | Real Volmandaat encodings from `python/volmandaat` and compact JSON for MCP `tools/call` and its result (with `structuredContent` and the text copy the MCP spec recommends). Volmandaat calls carry a 32-byte capability hash, as after the first call of a session. |
| Encryption overhead | Volmandaat: 2-byte length + 16-byte Noise tag (TCP), or 8-byte counter + tag (UDP). MCP: one TLS 1.3 record (22 bytes) per message, plus HTTP/1.1 headers with a 400-character bearer token. |
| Handshake | A real Noise IK handshake plus mutual `hello` from `python/volmandaat`, and a real TLS 1.3 handshake between Python `ssl` objects in memory with a 2-certificate ECDSA P-256 chain (small; RSA chains are larger). TCP's own round trip is not counted in bytes. |
| Tool catalogue | 20 realistic Belgian bookkeeping tools, the same names and descriptions in both forms. MCP: name, description and JSON Schema per tool. Volmandaat: the model view of `discover` (§15.5). |
| Workflow | Book 50 Peppol purchase invoices: list, VAT check per invoice, booking per invoice (101 tool calls). MCP best case: all calls of a stage in one model turn (4 turns). MCP one call per turn: 102 turns. Volmandaat: one `axl.plan` (2 turns). Input tokens = context re-read on every turn. |
| Time | An estimate from the token counts: 50 tokens/s writing, 5,000 tokens/s reading, 1 s per turn for first-token latency and tool round trip. These are assumptions; change `ASSUME` in `run.py`. |
| Sound | Bytes divided by 16 bytes/s, the fastest ggwave mode. |

## Limits of this benchmark

- The tokenizer is the legacy Claude tokenizer; current models tokenize differently. Ratios matter,
  absolute counts less.
- Prompt caching lowers the cost of re-reading context, but not the number of turns or their latency.
- The MCP side could also save tokens by letting the agent write code against its tools
  (Anthropic measured 150,000 → 2,000 tokens). That needs a sandbox for generated code; a Volmandaat plan is
  checked data and needs none.
- HTTP/2 compresses repeated headers, which narrows the HTTP part of the byte gap.
- CPU time is not compared: both formats are fast compared with a model turn or a network round trip.
