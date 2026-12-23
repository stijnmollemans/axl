# How Volmandaat works

| Layer | What it does |
| --- | --- |
| Agent or device | Claude, Grok, local agent, robot, sensor, ERP system, website |
| Verbs and rights | 10 verbs (`discover`, `call`, `result`, ...) and capability tokens |
| Message | Deterministic CBOR map; JSON text form for AIs and humans |
| Encryption | Noise `25519_ChaChaPoly_BLAKE2s`, always on |
| Transport | UDP, TCP, WebSocket, HTTP, stdio, serial, sound |

1. **Find** the other party (`/.well-known/axl`, mDNS, QR code, sound beacon).
2. **Handshake** with Noise. Known keys allow a 0-RTT `IK` or `KK` handshake.
3. **hello**: both sides sign the channel, which defeats relays and reflection.
4. **discover** what the other side can do (you see only what your capability covers); every item has a hash, pinned when a person approves it.
5. **call** tools with a capability token; later calls send only the token's hash.

A sensor call is 15 bytes, the same call in MCP-style JSON-RPC is 86 bytes.
