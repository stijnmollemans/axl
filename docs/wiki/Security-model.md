# Security model

| Threat | Defence |
| --- | --- |
| Eavesdropping | Every message encrypted (ChaCha20-Poly1305) after a Noise handshake |
| Man in the middle | Known static keys (IK/KK) plus a `hello` signed over the unique handshake hash |
| Reflection of `hello` | Role byte in the signed data, own key rejected |
| Replay | Implicit nonces on streams; explicit counter and replay window on datagrams; early data limited to `hello`/`discover` |
| Downgrade | One fixed cipher suite per security mode; the mode is configured on both ends, never negotiated |
| A future quantum computer reading recorded traffic | The user chooses the `hybrid` mode (X25519 + ML-KEM-768) or the `pq` mode (ML-KEM-1024 only) |
| A quantum computer forging identities or rights | `pq` mode, or `hybrid` with ML-DSA-87 required: a second, post-quantum signature next to Ed25519 |
| Too many rights | Capability tokens scoped by target, verbs, argument limits, time and device (`rsc`) |
| Prompt injection via tools | Tool descriptions hashed and pinned; outside text tagged `$untrusted` |
| Malformed input | Strict deterministic CBOR decoder, schema checks, size limits per profile |

Which mode to choose: [security modes](https://github.com/stijnmollemans/axl/blob/main/docs/security-modes.md) ([Nederlands](https://github.com/stijnmollemans/axl/blob/main/docs/beveiligingsmodi.md), [français](https://github.com/stijnmollemans/axl/blob/main/docs/modes-de-securite.md)).

Report vulnerabilities privately: see [SECURITY.md](https://github.com/stijnmollemans/axl/blob/main/SECURITY.md).
