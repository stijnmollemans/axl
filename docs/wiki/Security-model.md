# Security model

| Threat | Defence |
| --- | --- |
| Eavesdropping | Every message encrypted (ChaCha20-Poly1305) after a Noise handshake |
| Man in the middle | Known static keys (IK/KK) plus a `hello` signed over the unique handshake hash |
| Reflection of `hello` | Role byte in the signed data, own key rejected |
| Replay | Implicit nonces on streams; explicit counter and replay window on datagrams; early data limited to `hello`/`discover` |
| Downgrade | One fixed cipher suite per major version |
| Too many rights | Capability tokens scoped by target, verbs, argument limits, time and device (`rsc`) |
| Prompt injection via tools | Tool descriptions hashed and pinned; outside text tagged `$untrusted` |
| Malformed input | Strict deterministic CBOR decoder, schema checks, size limits per profile |

Report vulnerabilities privately: see [SECURITY.md](https://github.com/stijnmollemans/axl/blob/main/SECURITY.md).
