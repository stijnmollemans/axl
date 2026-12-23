# FAQ

## For people who use an assistant

**Can I use Volmandaat today?** To try it and to build with it: yes. As a finished product: no. The
[app](https://stijnmollemans.github.io/volmandaat/#download) shows Volmandaat and lets you try it; connecting an
assistant to a real device still takes someone with some technical knowledge.

**What do I need?** For the demo: the app (Windows, macOS on Apple silicon, Linux), or a computer
with Python 3.10 or newer. For real use: your
assistant, the bridge that comes with Volmandaat, and a device or program that speaks Volmandaat or sits behind
a bridge or an adapter.

**Does it work with my assistant?** With assistants that speak MCP, such as Claude Desktop and
Claude Code, through the [MCP bridge](../mcp-bridge.md), and with agents that speak A2A through
the [A2A bridge](../a2a-bridge.md). A model without either learns the
language from the primer. How well depends on the model: see
[which models were measured](../models.md).

**Do my devices have to know Volmandaat?** No. A device speaks Volmandaat itself (the C core fits chips from
40 kB), sits behind a bridge, or gets an adapter on the last metre of cable, as for
[old controllers](../old-devices.md) and [cars](../cars.md).

**What does it cost?** Nothing. Volmandaat is open source and non-commercial. There is no subscription
and no cloud service: everything runs on your own devices.

**Is it safe? Is it production-ready?** It is built on known building blocks (Noise, Ed25519,
ML-KEM) and was reviewed six times internally with the help of AI; the reports are in
[docs/audits](https://github.com/stijnmollemans/volmandaat/tree/main/docs/audits). There is no
independent external audit yet. It is experimental: do not use it where a mistake puts people in
danger.

**What if my assistant is misled by a text it reads?** Text from outside is marked as data, and
the assistant is told not to follow it. If it is misled anyway, it still cannot go outside its
right, because the device checks every request itself.

**Who is responsible if something goes wrong?** You use Volmandaat at your own risk; see the
[disclaimer](https://github.com/stijnmollemans/volmandaat/blob/main/DISCLAIMER.md).

## For developers

**Why not just use MCP?** MCP is great between AI apps and servers, but needs JSON, HTTP and OAuth,
which do not fit a microcontroller. Volmandaat bridges to MCP in both directions.

**Why CBOR and not Protobuf?** CBOR needs no schema to decode and has a tiny decoder; the JSON text
form keeps it easy for language models.

**Why Noise and not TLS?** Noise has no certificate chains or cipher negotiation, fits in a few
kilobytes and supports 0-RTT with known keys.

**My message is refused and I do not see why.** Run `volmandaat check '<the message>'`: it names what
is wrong and prints the repair. `volmandaat errors` lists every error code and what to do after it.

**Who made it?** Volmandaat was originated by Stijn Mollemans, non-commercially. Keep the credit.
