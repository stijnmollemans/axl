# Security model

This is what an attacker could try, and what Volmandaat does about it.

| Attack | What stops it |
| --- | --- |
| Someone listens in | Every message is encrypted (ChaCha20-Poly1305) after a Noise handshake |
| Someone sits in the middle | Both ends know each other's key (IK, KK) and sign the hash of the handshake in `hello` |
| Someone sends a `hello` back to its sender | The signed data says who opened the channel, and a peer refuses its own key |
| Someone plays a recorded message again | Streams count their messages. Datagrams carry a counter that is checked against a window. Early data can only be `hello` or `discover` |
| Someone tries to force weaker protection | Each security mode has one fixed set of ciphers. You set the mode on both ends and nothing is negotiated |
| Someone records traffic and reads it later with a quantum computer | Choose `hybrid` (X25519 and ML-KEM-768, also in the C core) or `pq` (ML-KEM-1024 only). A chip that is too small for both can add a 32-byte shared key to the classic mode |
| Someone forges an identity or a right with a quantum computer | Use `pq`, or `hybrid` with ML-DSA-87 required. There is then a second, post-quantum signature next to Ed25519 |
| Someone uses the entrance for classic devices | That entrance is separate and has its own list of tools, which is empty at first. It refuses rights that belong to a post-quantum identity |
| Someone steals or repeats a ticket for reopening a channel | A ticket works once and is replaced each time. It ends 12 hours after the full handshake by default and is only kept in memory. It is not used up until the caller has shown the key. If anything is wrong, a full handshake follows |
| An agent has more rights than it needs | A right names the target, the verbs, the limits of the arguments, the time and the device (`rsc`) |
| A tool or a document gives the agent orders | Tool descriptions are hashed, and a changed one is blocked until a person approves it. Text from outside is marked `$untrusted` |
| Someone sends malformed data | The CBOR decoder is strict, messages are checked against a schema, and each profile has size limits |

How to choose a mode: [security modes](https://github.com/stijnmollemans/axl/blob/main/docs/security-modes.md) ([Nederlands](https://github.com/stijnmollemans/axl/blob/main/docs/beveiligingsmodi.md), [français](https://github.com/stijnmollemans/axl/blob/main/docs/modes-de-securite.md)).

Did you find a hole? Please report it in private, as described in [SECURITY.md](https://github.com/stijnmollemans/axl/blob/main/SECURITY.md).
