# How Volmandaat works

| Layer | What it does |
| --- | --- |
| Agent or device | Claude, Grok, a local agent, a robot, a sensor, a bookkeeping package, a website |
| Verbs and rights | 10 verbs (`discover`, `call`, `result`, ...) and signed rights, called capability tokens |
| Message | A map in deterministic CBOR, with a JSON text form for AIs and people |
| Encryption | Noise `25519_ChaChaPoly_BLAKE2s`, always on |
| Transport | UDP, TCP, WebSocket, HTTP, stdio, serial, sound (not all are built yet, see the [[Roadmap]]) |

A conversation goes like this:

1. The agent **finds** the other party, through `/.well-known/axl`, mDNS, a QR code or a sound beacon.
2. They do a **handshake** with Noise. If they already know each other's key, the first message can carry
   data (0-RTT, the patterns `IK` and `KK`).
3. In **hello** both sides sign the channel. That way nobody can relay it or send it back to its sender.
4. With **discover** the agent asks what the other side can do. It only sees what its right covers. Every
   item has a hash, which is stored when a person approves the item.
5. The agent **calls** a tool and sends its right along. Later calls on the same channel only send the hash
   of that right.

A sensor call is 15 bytes. The same call in MCP-style JSON-RPC is 86 bytes.
