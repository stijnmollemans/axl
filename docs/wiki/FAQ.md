# FAQ

## For people who use an assistant

**Can I use Volmandaat today?** You can try it and build with it. It is not a finished product. The
[app](https://stijnmollemans.github.io/axl/#download) has examples you can try. To connect an assistant to
a real device you still need someone with some technical knowledge.

**What do I need?** For the examples you need the app (Windows, macOS on Apple silicon, Linux) or a
computer with Python 3.10 or newer. For real use you need your assistant, the bridge that comes with
Volmandaat, and a program or device to connect it to.

**Does it work with my assistant?** If it speaks MCP, like Claude Desktop and Claude Code, you use the
[MCP bridge](../mcp-bridge.md). For agents that speak A2A there is the [A2A bridge](../a2a-bridge.md).
Other models can learn Volmandaat from the primer. Some do that a lot better than others, see
[the results per model](../models.md).

**Do my devices have to support Volmandaat?** No. If the device cannot do it itself, you put a bridge in
front of it or a small adapter next to it. We tried that with [old controllers](../old-devices.md) and
[cars](../cars.md), both simulated. New devices can have it built in, on chips from 40 kB.

**What does it cost?** Nothing. Volmandaat is a non-commercial, open source project. There is no
subscription and no cloud service. It runs on your own devices.

**Is it safe?** It uses known encryption (Noise, Ed25519, ML-KEM). We reviewed it several times ourselves,
with the help of AI, and you can read every finding in the
[reports](https://github.com/stijnmollemans/axl/tree/main/docs/audits). There has been no independent audit
yet. Do not use it where a mistake can put people in danger.

**What if someone fools my assistant?** That can happen, for example through a sentence hidden in an email.
Volmandaat marks such text as coming from outside and tells the assistant not to obey it. If the assistant
does so anyway, it still cannot do more than you allowed, because the device checks every request.

**Who is responsible if something goes wrong?** You use Volmandaat at your own risk. The full text is in the
[disclaimer](https://github.com/stijnmollemans/axl/blob/main/DISCLAIMER.md).

## For developers

**Why not just use MCP?** MCP works well between AI apps and servers. It needs JSON and HTTP, and usually
OAuth, and that does not fit on a microcontroller. You can use the two together: the bridge translates in both
directions.

**Why CBOR and not Protobuf?** You can decode CBOR without a schema, and the decoder is very small. Language
models work with the JSON form.

**Why Noise and not TLS?** Noise has no certificate chains and does not negotiate ciphers. It fits in a few
kilobytes, and the first message can already carry data if the keys are known.

**My message is refused and I do not see why.** Run `volmandaat check '<the message>'`. It says what is
wrong and prints the repair. `volmandaat errors` lists every error code and what to do about it.

**Who made it?** Stijn Mollemans, as a non-commercial project. Please keep his name with it, as the
[NOTICE](https://github.com/stijnmollemans/axl/blob/main/NOTICE) asks.
