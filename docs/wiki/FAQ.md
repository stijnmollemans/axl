# FAQ

**Why not just use MCP?** MCP is great between AI apps and servers, but needs JSON, HTTP and OAuth,
which do not fit a microcontroller. AXL can bridge to MCP.

**Why CBOR and not Protobuf?** CBOR needs no schema to decode and has a tiny decoder; the JSON text
form keeps it easy for language models.

**Why Noise and not TLS?** Noise has no certificate chains or cipher negotiation, fits in a few
kilobytes and supports 0-RTT with known keys.

**Is it production-ready?** No. v0.1 is experimental until an external audit.

**Who made it?** AXL was originated by Stijn Mollemans, non-commercially. Keep the credit.
