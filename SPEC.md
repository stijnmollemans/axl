# Volmandaat: specification v1.0 of the message format AXL/1

Originated by **Stijn Mollemans**. Status: version 1.0, 2026-12-22. What is fixed from 1.0 on and what is still an experiment is in §10. Nobody outside the project has reviewed it yet. Licensed CC BY 4.0.

AXL is one compact, always-encrypted message language that an AI agent, a server and a
48 kB sensor chip all speak the same way. Goal: a performant bridge between AI and every
other system — computers, IoT, websites, other models — without loss and without
man-in-the-middle attacks.

**The name.** The project and its software are called Volmandaat since December 2026. AXL (Agent eXchange
Language) is the name of the message format this text describes. The rename changes no byte: `"AXL/1"` in the
handshake and the signatures, the tools `axl.plan` and `axl.revoke`, `/.well-known/axl`, `axl.v1` and
`application/axl+cbor` stay as they are.

The words MUST, SHOULD and MAY are used as in RFC 2119. Values marked *(provisional)* are guesses
that need testing.

## 1. Design principles

1. **One data model, three forms.** Binary on the wire (deterministic CBOR, RFC 8949 §4.2) for
   machines, JSON text for AIs, and a one-line sentence for people (§15.6). Binary ⇄ text is
   lossless both ways; the sentence form is for reading and approving, not for sending.
2. **Always encrypted.** No plaintext mode, no cipher negotiation. One fixed suite per major version.
3. **Rights are capabilities.** Signed, attenuable tokens, verifiable offline. No passwords.
4. **Small fixed vocabulary.** Ten verbs. What a party can do lives in its own description.
5. **Data is never instruction.** Outside text is tagged untrusted; tool descriptions are hashed and pinned.
6. **Four mandatory building blocks.** CBOR codec, X25519, Ed25519, ChaCha20-Poly1305 + BLAKE2s.
7. **Spend the model's attention only where it decides.** Repetitive steps run in the runtime
   (plans, §15), machine fields stay out of the model's context, and results come back trimmed.

## 2. Layers

| Layer | Content |
| --- | --- |
| Agent or device | Claude, Grok, local/spawned agents, sensors, servers, websites |
| Verbs and rights | 10 verbs, capability tokens |
| Message | Deterministic CBOR map (text form: JSON) |
| Encryption | Noise `25519_ChaChaPoly_BLAKE2s`, always on |
| Transport | UDP, TCP/QUIC, WebSocket, HTTP, stdio, serial, sound (ggwave) |

## 3. Message format

A message is a map. Binary form uses integer keys; text form uses names.

| Key | Name | Type | Required | Meaning |
| --- | --- | --- | --- | --- |
| 0 | `v` | uint | yes | Protocol version, `1` |
| 1 | `op` | uint (text in text form) | yes | Verb, see §4 |
| 2 | `id` | uint | yes | Correlation id chosen by the sender |
| 3 | `to` | text or uint | call, sub, describe | Target tool/resource/topic, or dictionary index (§9) |
| 4 | `cap` | map | when required | `{"chain": [token, ...]}` or `{"h": hash}` |
| 5 | `args` | map | call | Arguments |
| 6 | `res` | any | result, event | Result |
| 7 | `err` | map | error | `{"code": text, "msg": text or untrusted text}` |
| 8 | `meta` | map | no | Trace id, deadline, priority, language, `async`; the workflow keys of §15; `rcpt` (§5.12) |
| 9 | `ext` | map | no | Named extensions; `apr` carries signed approvals (§5.10) |

Rules:

- Binary form MUST be deterministic CBOR: shortest integer and float encodings, map keys sorted
  bytewise, no indefinite lengths. Decoders MUST reject non-canonical input.
- Keys 0–23 are core (must-understand): an unknown core key is an error. Keys ≥ 24 MAY be ignored.
- Text form is JSON with these reversible conventions:

| Type | Binary | Text |
| --- | --- | --- |
| bytes | byte string | `"b64:<base64url without padding>"` |
| time | tag 1 (epoch seconds) | `"t:2026-12-19T00:00:00Z"` |
| untrusted text | tag 41800 *(provisional, unregistered)* around a text string | `{"$untrusted": "..."}` |
| literal string value starting with `b64:`, `t:` or `~` | text string | same string prefixed with `~` |
| literal map key starting with `$` or `~` | text key | same key prefixed with `~` |

- Time is whole epoch seconds (1970 to 9999), in text form always written as
  `t:YYYY-MM-DDTHH:MM:SSZ`; any other spelling is refused. Sub-second values are sent as plain numbers.
- Text is Unicode text. JSON can write half a character (a lone surrogate, `"\ud800"`); the text form
  refuses it, because the binary form cannot carry it. A device whose tool answers with one puts
  U+FFFD in its place, so that the answer to a call that ran still arrives.
- Map keys inside values MUST be text. Floats MUST be finite (no NaN or Infinity).
- The fields that steer a message have one type each. `to` is text or an index, never bytes or a
  time; `args`, `meta`, `ext`, `err` and `cap` are maps, never untrusted text; the items of
  `cap.chain` and `cap.h` are bytes; `err.code` is text. A receiver refuses anything else. (Before
  1.0 both implementations let some of these pass.)
- In text form, map keys starting with `$` are reserved; only `{"$untrusted": ...}` is defined.
- Text form MUST NOT contain duplicate keys, also not one key in two spellings (`a` and `~a`). Base64url MUST be canonical (no padding, no foreign characters).
- Values nest at most 16 levels below the message map: the value of a field is level 1, and the
  content of a tag is one level below the tag. Both forms refuse more.
- Conversion binary → text → binary is byte-identical. Text that uses unneeded escapes is normalised.
- Maximum plaintext size per profile: Nano 512 B *(provisional)*, Core and Full 65519 B (a Noise
  message is at most 65535 bytes including the 16-byte tag). Larger payloads are streamed as
  resources (future extension).
- Public keys and hashes are bytes. `axl1…` base32 is a display format for humans only.

## 4. Verbs

| Code | Verb | Purpose | Nano |
| --- | --- | --- | --- |
| 0 | `hello` | Identity proof bound to the channel (§5.3), profile, versions | yes (as responder) |
| 1 | `discover` | List the tools, resources and topics the caller's capability covers, with their hashes | yes |
| 2 | `describe` | Full schema and examples for one item | optional |
| 3 | `call` | Run a tool or read a resource | yes |
| 4 | `result` | Success, same `id` | yes |
| 5 | `error` | Failure, same `id` | yes |
| 6 | `sub` | Subscribe to a topic or resource | optional |
| 7 | `event` | Pushed value for a subscription | optional |
| 8 | `cancel` | Stop a running call or subscription | optional |
| 9 | `delegate` | Hand an attenuated capability to another agent | no |

Long tasks: `call` with `meta.async = true` returns a `result` holding a task handle; `sub` on that
handle streams progress.

Tool names that start with `axl.` are reserved for the protocol itself: `axl.plan` (§15.1) and
`axl.revoke` (§5.11). An owner MUST NOT give a tool such a name.

Argument schemas use a one-line notation: `{name: text, pct?: int<0..100>, colors: list<text>}`,
with a defined mapping to JSON Schema 2020-12 so MCP tools bridge 1:1:

| Notation | Meaning |
| --- | --- |
| `text<a..b>`, `int<a..b>`, `num<a..b>` | string with length bounds, integer, number with value bounds (either side may be empty) |
| `bool`, `null`, `any`, `bytes`, `time` | boolean, null, anything, bytes (base64url), RFC 3339 time |
| `list<T, a..b>`, `map<T>` | array with item count bounds, object with free keys and values `T` |
| `{a: T, b?: U}` | object; `?` marks an optional field; closed unless the last entry is `...` |
| `0\|6\|12\|21`, `"on"`, `T\|null` | one of these literals (`enum`), one literal (`const`), any of these types (`anyOf`) |

Annotations (title, description, examples, default) are not part of the notation. When a JSON Schema
says more than the notation can (for example `pattern`), the `discover` item carries `"exact": false`
and `describe` returns the full JSON Schema in `jsonschema`; that schema is then authoritative. The
grammar and the full mapping table are in `python/volmandaat/schema.py` and `docs/mcp-bridge.md`.

## 5. Security

### 5.1 Handshake

Every connection starts with a Noise handshake (Noise Protocol Framework rev 34), suite
`25519_ChaChaPoly_BLAKE2s`, prologue `"AXL/1"`.

| Situation | Pattern | Data in first message |
| --- | --- | --- |
| Both know each other (device paired with its server) | `KK` | yes |
| Client knows the server (agent to website or device with QR code) | `IK` | yes |
| Strangers (two agents meet) | `XX` | no |
| Anonymous, encrypted only (acoustic rendezvous) | `NN` | no |
| One-way message (sensor report) | `K` or `N` | yes, no reply |

A static key that a side was given beforehand is a pin. When the pattern also sends that key
(`XX`, and the initiator's key in `IK`), the key received MUST equal the pinned one, or the handshake
fails. A failed handshake erases its state.

After the handshake each transport message carries a 16-byte tag. A new suite means a new major
version; there is no downgrade path. This is the `classic` security mode. The user may choose the
`hybrid` mode (X25519 + ML-KEM-768) or the `pq` mode (ML-KEM-1024, no elliptic curve) instead; §5.5
compares the three. `classic` stays part of AXL/1 for small, old and other devices that cannot run
the larger modes (§5.5.4), with an optional pre-shared key (§5.5.3). A channel that was opened
once can be reopened in 128 bytes in every mode (§5.8).

**Early data (0-RTT).** A payload in the first message of `IK`, `KK`, `K` or `N` can be replayed by
an attacker who records it. Receivers MUST accept only `hello` and `discover` there. Anything that
changes state is sent after the handshake. A `discover` in early data comes before `hello`, so no
capability can be bound to it: it lists public items only (§5.4). One-way `K`/`N` sensor reports MUST carry a monotonic
counter in `meta.seq` that the receiver checks: it keeps the next expected value per sender and
refuses a report without a counter or with a lower one (reference: `axl_seq_accept` in C,
`accept_seq` in Python).

**Datagram mode.** On lossy or reordering links (UDP, LoRa, sound) each packet is
`counter (8 bytes, big-endian) || ciphertext`, and the counter is the AEAD nonce. The receiver keeps
a sliding window of at least 2048 counters (as in WireGuard and RFC 6479) and rejects replays and
packets older than the window. Only packets that authenticate move the window. Stream links
(TCP, WebSocket, stdio) use implicit Noise nonces. Both modes use the same transport keys, so a
channel chooses datagram mode at most once and only before any stream message; an implementation
MUST refuse a second switch or a switch after stream use (it would repeat nonces).

### 5.2 Capability tokens

A token is a deterministic CBOR map signed with Ed25519:

| Field | Meaning |
| --- | --- |
| `iss` | Issuer's Ed25519 public key |
| `aud` | Holder's Ed25519 public key |
| `to` | Target pattern: exact name or prefix ending in `*` |
| `ops` | Allowed verbs |
| `lim` | Argument bounds: `{"pct": [0, 60]}` |
| `nbf`, `exp` | Validity window (epoch seconds) |
| `prf` | BLAKE2s hash of the parent token (delegation) |
| `rsc` | Optional: Ed25519 key of the one device or service the token is for (prevents use at another device of the same owner) |
| `nce` | Random nonce (12 bytes), makes every token unique |
| `bud` | Optional budget over the token's life or per period, counted by the device (§5.9) |
| `apr` | Optional approval rule: which calls need the signature of one or more other people (§5.10) |
| `sig` | Signature by `iss` over the map without `sig` |

An Ed25519 signature is checked without the cofactor, on the bytes of R (`[s]B - [h]A = R`), so that
every implementation gives the same answer. This holds for every signature in this document.

A verifier checks the chain from its trusted root: each token's `iss` equals the previous `aud`,
`prf` matches, `ops`, `to`, `lim` and `exp` only narrow, and `rsc` is kept. Only the last `*` of a
pattern is a wildcard: `a*` is wider than `a**`, which covers names that start with `a*`. Verifiers MUST check
the schema of every token (key lengths, types, known verbs) and treat any malformed token as
invalid. A chain holds at most 8 tokens. A limited argument that is absent is allowed; a present
one MUST be a number (not a boolean) inside the bounds. The names in `lim`, in `bud.sum` and in
`apr.free` are the names of the arguments as the message carries them, byte for byte: the text
form's `~` escape (§3) is not applied to them, so an argument called `$top` is bounded by the
name `$top`. A token that bounds named arguments MUST be refused for a call whose `args` are
not a map. The leaf's `aud` MUST equal the peer's
key proven in `hello`. After a chain has been verified in a session, the client MAY send only
`{"h": BLAKE2s(leaf)}`, which saves ~170 bytes per call.

A verifier MUST refuse a token with a field it does not know. In particular a verifier that
does not count budgets or check approvals MUST refuse a chain in which any token carries `bud`
or `apr`; it MUST NOT let the call through as if the rule were not there. A withdrawn token
(§5.11) makes the chain invalid on every call, also when the chain is named by its hash.

### 5.3 Channel binding (anti man-in-the-middle)

After the handshake each side sends `hello` with `ext.key` = its Ed25519 public key and `ext.sig` =
an Ed25519 signature over

    "AXL/1 hello" || role ("I" or "R") || Noise handshake hash || sender's Noise static key (or 32 zero bytes)

The handshake hash is unique per channel, so a relayed or replayed `hello` fails. The role byte
stops a `hello` from being reflected back to its sender, and receivers MUST also reject a `hello`
carrying their own key. The Noise static key ties the Ed25519 identity to the key authenticated in
the handshake. Combined with `IK`/`KK` (known keys) this gives mutual authentication.

### 5.4 Prompt-injection defences

- Every `discover` item carries the hash of its description. Clients pin it on approval and refuse
  when it changes until a human or policy re-approves (defends against "rug pulls"). Approval by a
  person before first use is the default; trust on first use is an explicit opt-in and SHOULD NOT be
  used for finance, legal or safety-relevant tools.
- `discover` and `describe` MUST show an item only to a peer whose capability (`cap`) covers it:
  a verified chain whose leaf allows `call`, `discover` or `describe` on a matching `to`. Items the
  owner marks public are listed without a capability. A `call` without a valid capability is answered
  `denied` before the target is looked up, so a peer without rights cannot learn which tools exist.
- Free text from outside MUST be wrapped as untrusted. Agent runtimes MUST NOT present untrusted
  text to the model as instructions.

### 5.5 Security modes: classic, hybrid, post-quantum

A future quantum computer could break X25519 and decrypt traffic recorded today ("record now,
decrypt later"). Finance, legal and personal data is often kept for many years (in Belgium 10 years
for accounting records and VAT invoices). AXL therefore has three security modes. **The user
chooses**; AXL does not choose for them and never negotiates the mode on the wire.

| | `classic` | `hybrid` | `pq` (post-quantum) |
| --- | --- | --- | --- |
| Key exchange | X25519 | X25519 + ML-KEM-768 | ML-KEM-1024 |
| Device keys in the handshake | X25519 | X25519 | ML-KEM-1024 |
| Signatures (`hello`, tokens) | Ed25519 | Ed25519; ML-DSA-87 optional (§5.6) | Ed25519 + ML-DSA-87, both required (§5.6) |
| Patterns | `XX`, `IK`, `KK`, `NN`, `K`, `N` | `XXhfs`, `IKhfs`, `KKhfs`, `NNhfs` | `pqXX`, `pqIK`, `pqKK`, `pqNN` |
| Recorded traffic stays secret if | X25519 holds | X25519 **or** ML-KEM holds | ML-KEM holds |
| Identity and rights hold against a quantum computer | no | only with the optional ML-DSA-87 | yes |
| `XX` handshake, all messages | 192 B, 3 messages | 2,480 B, 3 messages | 9,520 B, 4 messages |
| `hello` / one token | 117 B / 195 B | 117 B / 195 B | 7,350 B / 7,466 B |
| Handshake CPU, both sides (Python reference, laptop) | 0.5 ms | 0.8 ms | 1.2 ms |
| Opening a channel: handshake, both `hello`s and one right | 468 B | 2,756 B | 24,264 B |
| Reopening that channel later (§5.8) | 128 B | 128 B | 128 B |
| Pre-shared key as an extra (§5.5.3) | yes | no (not needed) | no (not needed) |
| Reference implementations | Python, C | Python, C (build switch `AXL_HYBRID`) | Python |
| Profiles | Nano, Core, Full | Core, Full | Core, Full |

How to choose:

- **`hybrid`** is the recommended mode for data that must stay secret for years. It is what European
  guidance asks for (BSI TR-02102-1, ANSSI, the EU's Agreed Cryptographic Mechanisms: ML-KEM "should
  not be used in a standalone way"), and what TLS (X25519MLKEM768) and Signal (PQXDH) deploy. If
  ML-KEM, a young algorithm, turns out to have a flaw, X25519 still protects the channel.
- **`pq`** is for users whose rules ask for post-quantum algorithms without a classical part (NSA
  CNSA 2.0 and the Australian ISM require ML-KEM-1024 and ML-DSA-87 and do not want hybrids), or who
  do not want to depend on elliptic curves. It is the only mode in which the device keys, the
  identities and the rights also resist a quantum computer. Its secrecy rests on ML-KEM alone.
- **`classic`** is for Nano devices, for older or other equipment that cannot run ML-KEM, and for
  links that carry small packets only (LoRa, sound, one UDP datagram). It stays a full part of
  AXL/1 and is never switched off by the other modes (§5.5.4). A device that handles long-term
  confidential data SHOULD add a pre-shared key (§5.5.3) or sit behind a Core gateway that speaks
  `hybrid` or `pq` upstream.

Rules for all modes:

- There is no in-band negotiation. An endpoint is configured for one mode (and pattern); the
  protocol names, messages and transcripts differ, so a handshake between two modes never completes
  and an attacker cannot downgrade a connection.
- Transport messages are the same in all modes (ChaCha20-Poly1305, 16-byte tag, 256-bit keys;
  BLAKE2s). The larger messages of `hybrid` and `pq` are paid once per connection, and with
  reopening (§5.8) once per ticket lifetime instead of once per connection.
- The first message of `hybrid` and `pq` (1.2 to 4.7 kB) does not fit one UDP datagram of 1232 bytes
  or a sound packet; use these modes on stream links (TCP, WebSocket, stdio, serial). After the
  handshake the channel MAY switch to datagram mode (§5.1).
- Early data in the first message keeps the rules of §5.1.
- AXL's suite (ChaCha20-Poly1305, BLAKE2s) is not on the CNSA 2.0 list (AES-256, SHA-384/512). The
  `pq` mode follows its choice of ML-KEM-1024 and ML-DSA-87; it is not a CNSA 2.0 certification.

`python -m volmandaat.security` prints this comparison measured on the user's own machine (English, Dutch,
French) and gives advice for a stated case; the advice is never applied automatically.

#### 5.5.1 Hybrid handshake

Hybrid forward secrecy following the Noise "hfs" extension: an ephemeral ML-KEM-768 key exchange
(FIPS 203) on top of the X25519 exchanges. The session keys depend on both, so the channel stays
secret as long as either X25519 or ML-KEM holds.

Protocol name `Noise_<P>hfs_25519+MLKEM768_ChaChaPoly_BLAKE2s`, prologue `"AXL/1"`:

| Pattern | Messages |
| --- | --- |
| `NNhfs` | `-> e, e1` · `<- e, ee, ekem1` |
| `XXhfs` | `-> e, e1` · `<- e, ee, ekem1, s, es` · `-> s, se` |
| `IKhfs` | `<- s` · ... · `-> e, es, e1, s, ss` · `<- e, ee, ekem1, se` |
| `KKhfs` | `-> s`, `<- s` · ... · `-> e, es, e1, ss` · `<- e, ee, ekem1, se` |

`e1` comes directly after the first `e`, or after the DH of that message when there is one, so that
the ML-KEM key travels encrypted (the rule in the text of the "hfs" draft). The draft's own table
lists `KKhfs` as `e, e1, es, ss`, against that rule; AXL follows the rule (`e, es, e1, ss`).

`e1`: the writer generates an ML-KEM-768 key pair and sends `EncryptAndHash(public key)` (1184 bytes,
plus 16 when a key is set); the reader checks the key as FIPS 203 requires. `ekem1`: the writer
encapsulates to the received key, sends `EncryptAndHash(ciphertext)` (1088 bytes, plus 16) and calls
`MixKey(shared secret)`; the reader decrypts, decapsulates and calls `MixKey` with the result. The
ML-KEM private key is used once and then erased.

Device keys and authentication in the handshake stay X25519: a quantum computer that exists at the
time of a connection could impersonate a device. That is a future risk, not a "record now, decrypt
later" risk. Users who want to close it today add the ML-DSA-87 identity of §5.6 or choose `pq`.

#### 5.5.2 Post-quantum handshake

Every Diffie-Hellman is replaced by a key encapsulation with ML-KEM-1024 (FIPS 203), following
PQNoise (Angel, Dowling, Hülsing, Schwabe, Wiggers, ACM CCS 2022). Static keys are ML-KEM-1024 keys
(public key 1568 bytes, private key a 64-byte seed). No elliptic curve is used.

Protocol name `Noise_<P>_MLKEM1024_ChaChaPoly_BLAKE2s`, prologue `"AXL/1"`:

| Pattern | Messages | Bytes |
| --- | --- | --- |
| `pqNN` | `-> e` · `<- ekem` | 3,152 |
| `pqXX` | `-> e` · `<- ekem, s` · `-> skem, s` · `<- skem` | 9,520 |
| `pqIK` | `<- s` · ... · `-> skem, e, s` · `<- ekem, skem` | 7,904 |
| `pqKK` | `-> s`, `<- s` · ... · `-> skem, e` · `<- ekem, skem` | 6,320 |

- `e`: the writer generates an ML-KEM-1024 key pair, sends the public key in the clear (1568 bytes)
  and calls `MixHash(public key)`. The reader checks the key as FIPS 203 requires.
- `ekem`: the writer encapsulates to the received ephemeral key, sends the ciphertext in the clear
  (1568 bytes), calls `MixHash(ciphertext)` and `MixKey(shared secret)`. The reader does the same
  after decapsulating. The ephemeral private key is used once and then erased.
- `s`: `EncryptAndHash(static public key)` (1568 bytes, plus 16 when a key is set).
- `skem`: the writer encapsulates to the reader's static key, sends `EncryptAndHash(ciphertext)`
  (1568 bytes, plus 16 when a key is set) and calls `MixKeyAndHash(shared secret)`. The reader
  decrypts, decapsulates with its static private key and calls `MixKeyAndHash`.

`MixKeyAndHash` is defined in Noise rev 34 §5.2. ML-KEM decapsulation never fails visibly: a wrong
ciphertext or key gives another secret, and the next `DecryptAndHash` fails.

Rules:

- **A static key is proven by being able to decrypt, not by a signature.** The side that receives
  `skem` shows it owns its static key only with the first message it sends afterwards. In `pqXX`,
  `pqIK` and `pqKK` the last handshake message comes from the responder, so the initiator's key is
  confirmed by its first transport message. A responder MUST read and verify the initiator's
  `hello` before it sends anything or acts on the initiator's identity. (AXL always sends `hello`
  first, §5.3.)
- Early data in the first message of `pqIK` and `pqKK` is encrypted to the responder's static key
  only: it is not authenticated and not forward-secret. §5.1 applies unchanged (`hello` and
  `discover` of public items only).
- One-way patterns (`K`, `N`) have no post-quantum form in AXL/1; they serve Nano sensors.
- Both sides need good randomness for encapsulation. Implementations MUST use the operating
  system's random generator.
- `hello` and tokens MUST carry the ML-DSA-87 signature of §5.6, and peers MUST be pinned by their
  post-quantum identity or by their static ML-KEM key, never by an Ed25519 key alone.

The four patterns are tested byte for byte against an independent implementation, the Rust crate
`clatter` (`interop/clatter`, `python/tests/test_pq_interop.py`), in both roles.

#### 5.5.3 Pre-shared key on the classic mode

A chip that is too small for ML-KEM can still keep recorded traffic secret from a future quantum
computer: both ends hold a 32-byte secret key, installed at pairing, and mix it into the classic
handshake (the `psk` modifier of Noise rev 34 §9). An attacker who later breaks X25519 still lacks
that key. Nothing new is sent, so the cost is zero bytes for most patterns.

Protocol name `Noise_<P>_25519_ChaChaPoly_BLAKE2s` with `<P>` from this table, prologue `"AXL/1"`:

| Classic | With a pre-shared key | Messages | Extra bytes |
| --- | --- | --- | --- |
| `N` | `Npsk0` | `<- s` · ... · `-> psk, e, es` | 0 |
| `K` | `Kpsk0` | `-> s`, `<- s` · ... · `-> psk, e, es, ss` | 0 |
| `NN` | `NNpsk0` | `-> psk, e` · `<- e, ee` | 16 |
| `KK` | `KKpsk0` | `-> s`, `<- s` · ... · `-> psk, e, es, ss` · `<- e, ee, se` | 0 |
| `IK` | `IKpsk2` | `<- s` · ... · `-> e, es, s, ss` · `<- e, ee, se, psk` | 0 |
| `XX` | `XXpsk3` | `-> e` · `<- e, ee, s, es` · `-> s, se, psk` | 16 |

`psk` is `MixKeyAndHash(key)`. In a `psk` pattern every `e` is also followed by
`MixKey(e.public key)`, as Noise requires. The 16 extra bytes of `NN` and `XX` are the tag on the
first message's payload, which is now encrypted.

Rules:

- The key is 32 bytes from a random generator, never a password. It is a secret of both ends: keep
  it like a private key (the reference warns about a key file that other users can read) and
  give every pair of devices, or at least every site, its own key.
- **The key protects only what comes after the `psk` token.** In the `psk0` patterns that is the
  whole handshake and the channel. In `IKpsk2` the first message, with its early data and the
  initiator's static key, is protected by X25519 only; in `XXpsk3` both static keys are. The
  transport messages are covered in all six. Where identities must also stay hidden from a later
  quantum computer, use a `psk0` pattern or the `hybrid` mode.
- A responder that serves several peers chooses the key once it knows who is calling: by the
  initiator's static key, which it has before the `psk` token in `KKpsk0`, `Kpsk0`, `IKpsk2` and
  `XXpsk3` (reference: a function as `psk=` in Python, `axl_hs_set_psk_fn` in C). No key for that
  peer ends the handshake.
- The key is used once per handshake and then erased from the handshake state. A handshake with a
  wrong key fails like any forged message; it tells an attacker nothing about the key.
- It adds no identity: `hello` and the capability tokens work as in §5.2 and §5.3. It does not
  replace `hybrid` where there is room for it: a stolen pre-shared key together with a broken
  X25519 opens recorded traffic, and the key has to be distributed and stored.
- `hybrid` and `pq` have no `psk` form in AXL/1 (they do not need one).

Cost in the C core on a Cortex-M4: about 0.6 kB of flash, no extra RAM.

#### 5.5.4 Classic stays available

Small and old devices, and devices that for any other reason cannot run ML-KEM (no free RAM, a
C core built without it, a link that carries only small packets), keep working in `classic`:

- `classic` is the default of both reference implementations, the C core builds without ML-KEM
  with `HYBRID=0` (CMake `-DAXL_HYBRID=OFF`), and every pattern of §5.1 and §5.5.3 stays in AXL/1.
- The mode is still never negotiated. A gateway that serves both kinds of device opens **two
  listeners**: one for `hybrid` or `pq`, and a separate one for `classic` (reference:
  `expose-mcp --classic-listen HOST:PORT`, API `bridge.Door`). An attacker cannot move a `hybrid`
  client to the classic listener: the client is configured for its mode and the handshakes do not
  fit each other.
- What the classic listener may reach is the owner's decision and MUST be stated: an allow-list of
  tools (`--classic-allow`, required; nothing is reachable by default), and optionally an owner key
  of its own for the rights (`--classic-owner-pub`) and a pre-shared key (`--classic-psk`).
- On the classic listener of a `pq` gateway, rights that are bound to a post-quantum identity are
  refused: nobody on that listener has proven such an identity. Rights with only an Ed25519
  signature are accepted there for the allowed tools only, so data that needs post-quantum
  protection SHOULD NOT be on that list.
- The audit log records the mode and the listener of every call.

A device below the Nano profile uses the Pico form behind a gateway (§5.7) or an adapter (§7);
the gateway or adapter is the `classic` party towards the rest.

### 5.6 Post-quantum signatures (ML-DSA-87)

A quantum computer could forge Ed25519 signatures and so claim an identity or write itself a
capability. This cannot be done afterwards to a session that is over, but it matters for whoever
must rely on identities and rights once such a computer exists. AXL therefore lets every identity
have a second key: ML-DSA-87 (FIPS 204; public key 2592 bytes, signature 4627 bytes). Its 32-byte
name, the **pq id**, is `BLAKE2s(ML-DSA public key)`. The Ed25519 key stays the name of the identity
in tokens, pins and logs; where the second signature is required, both must hold, so forging takes
breaking both algorithms.

**`hello`.** A side with an ML-DSA key adds `ext.pqk` (the public key) and `ext.pqs`, an ML-DSA-87
signature with context string `"AXL/1 hello"` over

    "AXL/1 hello-pq" || role || Noise handshake hash || sender's Ed25519 key || sender's Noise static key (or 32 zero bytes)

`pqk` and `pqs` go together; a receiver MUST verify them when present and MUST reject a `hello`
carrying its own `pqk`. On a `pq` channel, and wherever the receiver is configured to require it
(`require_pq`), a `hello` without them MUST be rejected.

**Tokens.** Three optional fields:

| Field | Meaning |
| --- | --- |
| `pqk` | Issuer's ML-DSA-87 public key |
| `apq` | pq id of the holder (`aud`) |
| `pqs` | ML-DSA-87 signature by `pqk`, context `"AXL/1 token"`, over the map without `sig` and `pqs` |

The Ed25519 `sig` covers `pqk`, `apq` and `pqs`. The three fields go together. A verifier checks a
present `pqs` always. When post-quantum signatures are required it also checks that every token has
them, that the root's `pqk` hashes to the trusted root's pq id, that each next `pqk` hashes to the
previous `apq`, and that the leaf's `apq` is the pq id the peer proved in `hello`. A tool host on a
`pq` channel that does not know its owner's pq id refuses every call.

A host SHOULD record the peer's pq id next to its Ed25519 key in its audit log, and MAY remember
for the life of a connection which tokens' signatures it has verified (by the hash of their exact
bytes), as long as every other rule is checked on each use.

A token grows from about 190 bytes to about 7.5 kB; the longest chain (8 tokens) still fits one
message, and after the first use the client sends only the 32-byte hash (§5.2). Nano does not
support ML-DSA.

### 5.7 Pico: an installed key instead of a handshake

Some chips can be reprogrammed but are too small for any handshake in this section. Measured on
an 8-bit AVR at 16 MHz: one X25519 step takes 4.5 s, checking one Ed25519 signature 6.1 s, and
the code for it alone is 94 kB, three times the memory of the chip. Sealing a short message
takes 15 ms. The Pico profile uses only that. It is for such chips and for nothing else: a
device that can run the Nano profile MUST run it.

Pico is not a fourth security mode (§5.5). It gives up properties that every mode has; they are
listed at the end of this section.

**Pairing.** Once, over a link that is physically protected (a cable on the bench), the gateway
writes into the device a **key** of 32 random bytes and a **key label** of 8 random bytes (not
secret; it tells keys apart). A key MUST belong to one device, MUST come from a cryptographic
random source, and MUST NOT be used for anything else (in particular not as the pre-shared key
of a `psk` pattern).

**Packets.** Numbers are big-endian. `label` is the key label, `G` and `D` are the two halves of
the session number.

| Packet | Bytes | Layout |
| --- | --- | --- |
| knock (device asks for a session; proves nothing) | 10 | `0x52`, version `0x01`, label |
| open (gateway) | 18 | `0x50`, `0x01`, label, `G` (8) |
| accept (device) | 34 | `0x51`, `0x01`, label, `D` (8), proof (16) |
| data, gateway to device | 21 + n | `0x53`, counter (4), sealed message (n ≤ 128), tag (16) |
| data, device to gateway | 21 + n | `0x54`, counter (4), sealed message (n ≤ 128), tag (16) |

**Sealing.** XChaCha20-Poly1305 (draft-irtf-cfrg-xchacha-03: the cipher of RFC 8439 with a
24-byte nonce, as in libsodium and Monocypher) with the installed key. The associated data is
the 19 bytes `"AXL/1 pico"`, `0x01`, label. The nonce is

    G (8) || D (8) || 00 00 00 || packet type (1) || counter (4)

The proof in `accept` is the tag of an empty message sealed with packet type `0x51` and
counter 0. Nothing else is computed: there is no key derivation, no hash and no curve.

**The two halves.** `G` is 8 fresh random bytes for every `open`. `D` is the device's boot
counter (4 bytes) followed by the number of this offer since the boot (4 bytes, from 1). `D`
MUST never repeat under one key, because it is what keeps a nonce from being used twice and
what makes an old recording worthless. So the device MUST read its boot counter from permanent
memory at power-up, add one, store it and read it back **before** it answers anything; it
SHOULD keep two copies so that a power cut during the write leaves one good copy, and SHOULD
keep the counter next to the key so that what erases one erases the other. A device that has
lost its counter MUST be paired again with a new key.

**Rules for the gateway.** It accepts an `accept` only if the proof is genuine for the `G` it
just sent, and only if `D` is higher than the last `D` it accepted from this device (it SHOULD
remember that value across restarts). A `D` that is not higher means an answer that arrived
late or a boot counter that went back: no session, and the gateway SHOULD report it.

**Rules for the device.** An `open` starts an *offered* session and gets an `accept`. The
session in use, if any, stays until the first genuine data packet of the offered one arrives;
only then is it replaced. So a stranger who sends an `open`, or replays a recorded one, cuts
nothing off. A device holds one offer at a time and sends no data before it has accepted a
genuine packet in that session. A packet that is not genuine gets no answer.

**Counters.** Each direction counts from 1 and never wraps; when a counter is used up
(2³² − 1 packets) a new session is opened. A receiver accepts a packet only if its counter is
higher than the last one it accepted. There is no reordering window: Pico links are one hop.

**Messages.** A data packet holds one binary AXL message (§3) of at most 128 bytes. A Pico
device MUST support `call` and answer with `result` or `error`; it need not support anything
else. It MAY be built without floating point: a message for a Pico device MUST NOT contain a
float (such a device counts in whole numbers, tenths of a degree for example), and a device
that gets one may stay silent. `cap` is not used.

**The gateway is the AXL party.** Towards everyone else the device is a set of tools on its
gateway, which is at least Core profile and does what an adapter does (§7): it holds the
identity, checks capabilities and limits before anything is sent, keeps exactly-once and the
log, answers `discover` from what it was told at pairing, and marks every text from the device
as untrusted. The device obeys whoever holds its key, inside limits that are fixed in its own
program; those limits are the second line of defence, not the first.

**What Pico gives up, and what it keeps.**

| | Nano, Core, Full | Pico |
| --- | --- | --- |
| Reading or changing a packet without the key | no | no |
| Replaying a recording, in either direction | no | no, as long as `D` never repeats |
| Forward secrecy | yes: keys are agreed per session and erased | **no**: whoever reads the key out of the chip can read every recording of that device, earlier and later, and can command it |
| Proof of identity | by signature, to anyone | only to the gateway that holds the same key |
| Capabilities checked by the device | yes | **no**: by its gateway |
| Damage if one device is opened | that device | that device (one key per device) |
| Open to a quantum computer | classic mode: recorded traffic | no public-key arithmetic is used |
| Packets out of order | window of 2048 | refused |

A listener sees the key label, the device's boot counter and session number, the counters and
the sizes.

Reference: `python/volmandaat/pico.py` and `c/src/axl_pico.c` (the same packets, byte for byte;
vectors in `c/tests/vectors.h`). Measured for the example device `c/examples/pico_freezer.c` as
firmware for an ATmega328P (32 kB flash, 2 kB RAM, 16 MHz, simulated): 24.8 kB of flash,
0.6 kB of fixed RAM and at most 0.8 kB of stack; 9 ms to answer an `open`, about 30 ms to open
a request, act on it and seal the answer. Not yet run on a real chip, and not reviewed by
anyone outside the project (§16). Background and the reasoning: `docs/pico.md`.

### 5.8 Reopening a channel

Opening a channel costs 468 B (`classic`), 2,756 B (`hybrid`) or 24,264 B (`pq`): the handshake,
both `hello`s and one right. Most of that proves things that do not change between two connections
of the same pair. Two parties that have opened a channel once MAY therefore reopen it later with a
**ticket**: 128 bytes in three messages, in every mode, with no public-key signature and no ML-KEM.
Reopening is optional and off unless both ends switch it on (reference: `tickets=` in `link`,
`--resume` in the bridge commands, `axl_hs_ticket` in C).

**The ticket.** When a full handshake ends, both ends compute, next to the transport keys,

    o1, o2 = HKDF(chaining key, "AXL/1 resume")      (Noise HKDF, two outputs)
    ticket id  = first 16 bytes of o1
    ticket key = o2 (32 bytes)

The transport keys come from the same chaining key with an empty input, so the ticket is
independent of them. An end keeps the ticket only after it has verified the peer's `hello` on the
new channel, together with what the channel proved: the peer's Ed25519 key (and ML-DSA-87 key and
identity), the mode, the pattern, the profile, both static keys, whether a pre-shared key was used,
and the listener it arrived on. The initiator asks for a ticket with `meta.resume: 1` in its
`hello`; a responder that keeps one answers with `meta.resume: <lifetime in seconds>` in its
`hello`. Without that answer no ticket is kept.

**Reopening.** Pattern `NNpsk2`, protocol name `Noise_NNpsk2_25519_ChaChaPoly_BLAKE2s`, prologue
`"AXL/1"`, with the ticket key as the pre-shared key:

| | Message | Bytes |
| --- | --- | --- |
| `->` | `e`, payload: the ticket id | 64 |
| `<-` | `e, ee, psk`, empty payload | 48 |
| `->` | an empty transport message: proof that the initiator holds the ticket key | 16 |

Together 128 bytes. The ticket id can be read by anyone who sees the first message (the key at
that point comes from public values only); it is a name, not a secret. On a stream link the
initiator sends an empty frame before the first message; no first message of a full handshake is
empty, so the responder knows a reopening follows (2 bytes per frame: 136 bytes on the wire). The
third message travels together with the initiator's first request, so reopening costs one round
trip.

After it, both ends hold a fresh channel with new keys from a fresh X25519 exchange (forward
secrecy against a later theft of the ticket) and the ticket key. **No `hello` is sent**: identity,
mode and everything else of the list above are taken from the ticket, and the new handshake hash
binds the channel (§5.3). Capability tokens are checked on every call as always; an expired or
unsuitable right is refused on a reopened channel exactly as on a new one. The reference also
carries over, per ticket, which rights the peer has already shown in full (§5.2, by hash), within
fixed limits.

Rules:

- A ticket is used **once**. The reopened channel gives the next ticket (same derivation, from its
  own chaining key), which replaces the old one, so a recorded reopening cannot be replayed and
  tickets cannot be linked by an observer beyond one step.
- The responder uses up the old ticket and keeps the next one only after it has decrypted the
  third message. Before that it MUST NOT send or act on anything on the new channel and MUST NOT
  change its ticket store: someone who read a ticket id from the wire can neither use the ticket
  nor destroy it.
- A responder that cannot honour a request (unknown, used or expired ticket, another
  configuration, a damaged message) answers with one empty frame and expects the first message of
  the full handshake on the same connection. It gives no reason. An initiator that gets anything
  else than a valid second message forgets the ticket and opens a new connection with the full
  handshake. Reopening can therefore never weaken a connection: the fallback is the full proof.
- A ticket ends a fixed time after the **full** handshake it descends from (reference: 12 hours by
  default, at most 7 days); reopening does not extend it. After that the full handshake runs
  again, with fresh ML-KEM secrets and fresh signatures.
- A ticket is bound to the configuration it was made under. Either end MUST refuse to use it when
  its own identity keys, static key, mode, pattern, profile, pre-shared key, pins or listener
  differ from the ones stored with the ticket.
- Only the initiator of the original channel reopens it, and only its responder answers.
- Tickets are secrets of the same rank as session keys: kept in memory only, never logged, erased
  when used or expired. Whoever steals a valid ticket from the memory of one end can open one
  channel as that end, until the ticket is used or ends; a process whose memory can be read has
  already lost its identity keys, so this adds no new class of risk, but it is why the lifetime is
  short. A store has a fixed size (reference: 1,024 tickets, 8 per peer identity).
- One-way patterns (`K`, `N` and their `psk` forms) give no ticket.
- The audit log records that a call arrived on a reopened channel.

What a reopened channel rests on, per mode:

- `classic`: the fresh X25519 exchange and the ticket key, which itself comes from X25519. The
  same strength as a full classic handshake.
- `hybrid`: the ticket key carries the ML-KEM-768 secret of the full handshake, so a reopened
  channel stays safe against "record now, decrypt later". There is **no fresh ML-KEM exchange** on
  the reopened channel: against a quantum attacker its secrecy rests on the 256-bit ticket key
  alone, and forward secrecy against such an attacker lasts only as long as tickets are erased.
  That is the price of 128 bytes instead of 2,756, and the reason the lifetime is limited.
- `pq`: the same, with ML-KEM-1024. The X25519 exchange in `NNpsk2` is an extra layer here; the
  claim of the `pq` mode (no reliance on elliptic curves) holds because the ticket key alone is
  sufficient. Users whose rules do not allow any elliptic-curve operation on the wire leave
  reopening off.

Measured with the reference (laptop): 0.25 ms of CPU for both sides together, against 0.4 to
0.8 ms for the handshake alone plus one or two signature checks per `hello` and per right.

### 5.9 Budgets

A limit (`lim`) bounds one call. A budget bounds all calls together: a right to pay at most
500 euro per payment still allows a thousand payments.

`bud` is a map with `n` (a whole number from 1: at most that many calls), `sum` (a map from
argument name to a maximum: the values of that argument in all calls together stay at or below
it), or both, and optionally `per`. Example: `{"n": 6, "sum": {"ml": 200}}`.

**Per period.** With `per` the maxima hold for every period and not for the whole life of the
token: `{"sum": {"amount": 500}, "per": 86400}` is "500 euro a day" in a right that lasts a year.
`per` is a number of seconds from 1 to 31,622,400 (366 days), or the text `"month"`.

- Periods of seconds follow each other without a gap from `nbf`, or from 1970-01-01T00:00Z when the
  token has none. An issuer that wants days that begin at local midnight sets `nbf` to a local
  midnight; such a day is off by an hour while summer time differs from it. `"month"` is a calendar
  month in UTC, whatever `nbf` is. `nbf` MUST NOT be negative in a token with `per`.
- The count starts at zero in each period. What was left over is not carried along. Two periods meet
  at their border, so a holder can use up one budget just before it and the next just after it.
- A period that was reached does not come back. A device whose clock is set back goes on counting in
  the latest period it has seen. After a clock that ran ahead by months, the right therefore has one
  budget until that date: give a device a clock it can trust, or issue the right again. (When the clock
  ran past the end of the token, §5.11 says how long a device still keeps the row.)
- An `over_budget` answer carries `meta.again` when the same call can fit later: the first epoch second
  at which every budget in the chain has room for it, if every token in the chain is still valid then.
- `per` came with 1.0 *(after rc1)*. A verifier from before it refuses a token that has it.

- The device that verifies the token counts, per token hash, until the token expires. The count
  therefore holds per device. A budget that must hold overall belongs on a token that is bound
  to one device with `rsc`.
- Delegation does not narrow `bud`; instead a verifier applies the budget of **every** token in
  the chain to every call made with it. A call made with a delegated token counts against the
  budgets of all tokens above it, so handing a right on never multiplies a budget, and a holder
  can give a helper a smaller budget of its own.
- A call counts from the moment its tool is started, whatever the outcome (as in §15.3): an
  amount that may have left is not available again. A call that is refused before a tool
  started counts for nothing. A dry run and an answer repeated for `meta.idem` count for nothing.
- An argument named in `sum` MUST be present in the call as a finite number of 0 or more (not a
  boolean); unlike a limited argument, an absent one is refused. Values are added exactly, as
  the decimal numbers they are written as (0.1 + 0.2 is 0.3). Devices without floating point
  SHOULD only accept whole numbers there (cents, millilitres).
- A call that does not fit is answered with error code `over_budget` and nothing runs. A dry
  run reports the same; a dry run of a plan adds the amounts of its steps up.
- Hosts for money, medicine and machines MUST keep the counts across restarts.
- A device decides whether a token still runs and which counts have ended from **one** reading of
  its clock. With two readings a count can be gone while its token still seems to run, and it would
  start again from zero.
- A token with `bud` or `apr` covers the verbs `call`, `discover` and `describe` only. A
  subscription or any other verb cannot be counted or approved, so a verifier MUST refuse it
  with such a token.
- **Small devices.** The C core counts on the chip itself (`c/src/axl_guard.c`) and may refuse
  more than this section asks, never less: it takes chains of at most 4 tokens, it counts whole
  numbers only (a fraction is answered `over_budget`, a maximum that is not whole is rounded
  down, and a token with a maximum from 2^53 is refused), and it sums at most 4 arguments per
  token. The application MUST write a changed count to storage before it starts the tool.

### 5.10 Approval of one action (four eyes)

`apr` is a map with `k`, the Ed25519 key of an approver, and optionally `or`, `n` and `free`. `or` is a
list of one to three other keys, the **deputies**: the signature of any one of these people is
enough. No key may appear twice. `n` asks for more than one: a whole number from 2 to the number of
keys in `k` and `or`, and that many **different** people must each sign the call.
`{"k": A, "or": [B, C], "n": 2}` is "two of these three", and with `n` = 3 all of them must release it
(lock-out before maintenance). `free` is a map of argument bounds like `lim`. Without `free` every call made with the token needs an approval. With `free`
a call is free of it only if every argument named there is present, a number, and inside its
bounds; every other call needs one. Example: `{"k": <key of the manager>, "free": {"amount":
[0, 500]}}` is "above 500, the manager signs".

An **approval** is a deterministic CBOR map `{k, act, aud, rsc, exp, nce, sig}`:

| Field | Meaning |
| --- | --- |
| `k` | The approver's Ed25519 key |
| `act` | BLAKE2s over the deterministic CBOR of `{"to": tool name, "args": arguments}`: one exact call |
| `aud` | Ed25519 key of the agent that will make the call |
| `rsc` | Ed25519 key of the device |
| `exp` | End of validity, epoch seconds. A device refuses an approval that still runs for more than 24 hours; minutes are the intended scale |
| `nce` | 12 random bytes |
| `sig` | Ed25519 signature by `k` over `"AXL/1 approval"` followed by the map without `sig` |

- The caller sends approvals in `ext.apr`, a list of at most 8. A call that needs one and has
  none that fits is answered with error code `approval_required` and
  `meta.apr = [{"k": key, "act": hash}]`, one entry per rule still waiting, with
  `"or": [keys]` when others may sign instead and `"n"` when more than one of them still must. The
  entry names only people whose valid signature did not come with this call. Nothing runs and
  a `meta.idem` key stays free. A dry run is answered with a `result` that lists the same under
  `approval`.
- An approval works once. The device remembers a used approval until it expires. Hosts for
  money, medicine and machines MUST keep that memory across restarts.
- The approver's software MUST compute `act` itself from the call it showed the person (for
  example in the sentence form of §15.6). It MUST NOT sign a hash that someone else supplied.
  To approve with a change, the approver signs the changed call and the agent sends that call.
- As with budgets, the rule of **every** token in a chain applies, so a holder can add an
  approver for its helper and cannot remove the owner's or appoint a deputy to it. One approval
  counts for every rule that names its signer. The log of the device names who signed.
- Two approvals by one key count once for `n`. The device sees keys, not people: whoever holds two
  of the keys can sign twice, so each key belongs to one person and stays with that person.
- Approvals are not kept by the device while others are missing. The agent collects them and sends
  them together, so all of them must still be valid at that moment.
- Together the rules of a chain can use at most 8 approvals, the length of the list. A chain whose rules
  need more different people can be issued and is never met.
- `or` came with 1.0 and `n` after its rc1. A verifier from before it refuses a token that has it.
- An approval is bound to the call, the caller and the device, not to a token. An agent that
  holds two rights naming the same approver can spend an approval on either.
- An approval and a budget are used up together or not at all.
- In the `pq` mode (§5.5) a right that needs an approval is refused: an approval is an Ed25519
  signature, which that mode does not rely on. A post-quantum form is an open question (§16).

### 5.11 Withdrawing a right

A token is valid until `exp` unless it is withdrawn. A **withdrawal** is a deterministic CBOR map
`{rev, iss, sig}`: `rev` is the BLAKE2s hash of the token (the same hash as `prf`), `iss` the
signer's Ed25519 key, `sig` an Ed25519 signature over `"AXL/1 revoke"` followed by the map without
`sig`. A withdrawal cannot be taken back; to give the right again, issue a new token.

- **Delivery.** A `call` to the reserved tool `axl.revoke` with
  `args = {"rec": withdrawal, "chain": [tokens]}`, the chain running from the device's root down
  to the withdrawn token. No capability is needed and any peer may deliver it, because record
  and chain prove themselves: a gateway, a colleague's agent or the next visitor can carry a
  withdrawal to a device the signer cannot reach. It is not allowed as early data (§5.1).
  `meta.dry` checks it and stores nothing; no other `meta` key is allowed.
- **Who may withdraw.** The signer MUST be the issuer of the withdrawn token, the issuer of a
  token above it in the chain (the device's root included), or the holder of the withdrawn token
  itself. The chain MUST be one that could be used: signatures, issuers and narrowing as in §5.2.
- **Effect.** A device refuses every chain that contains a withdrawn token, with error code
  `revoked`, on every call: also for a call that was waiting when the withdrawal came, for a chain
  it remembered by hash, on a reopened channel (§5.8),
  for an answer stored for `meta.idem`, and in `discover`. Withdrawing a token therefore stops
  everything that was delegated from it. A peer learns `revoked` only if its chain is otherwise
  in order.
- **Keeping.** A record is kept until its token ends, which is the earliest `exp` in its chain,
  and across restarts. A device MUST NOT drop a record earlier. A withdrawal of a token that has
  ended, that is bound by `rsc` to another device, or that is already covered by a record is
  answered with `stored: false`.
- **Room.** The list is bounded (reference: 4,096 records). So that no holder can fill it for
  others, room is bounded beneath every token: 256 records beneath a token issued by the owner,
  64 beneath a token delegated from it, 16 one level deeper, 4 below that *(provisional)*. When
  there is no room for one more record beneath a token, the device stores **one** record that
  withdraws that token itself in place of the records beneath it, and reports its hash as
  `collapsed`. Nothing that was withdrawn comes back to life; the cost falls on the subtree that
  used up its room. Records signed by the device's owner count against no token, and a quarter
  of the list is reserved for them. Only when the list as a whole has no room is the answer
  `unavailable`; the right is then **not** withdrawn, and the signer must act (withdraw a token
  higher up, or wait for records to end).
- **Small devices.** The C core keeps the same rule in a table the application sizes (8 rows in
  the example). The shares are scaled to the table, so with 8 rows the fourth withdrawal beneath
  one token already withdraws that token itself; the sender is told through `collapsed`. A row
  whose token has ended is not erased: it stops counting toward room, is still honoured, and its
  place is reused last. If a clock ran ahead and the place of a withdrawal was reused, the device
  answers `unavailable` for rights that are not on its list until the lost record's time has passed;
  it need not remember this across a restart. The Python reference keeps an ended row for one hour of
  a clock that nobody sets (monotonic). The device's clock MUST NOT go backward (keep the highest time seen), and a changed table
  MUST be in storage before the device answers.
- **Limits.** A device that is offline cannot hear a withdrawal, so short lifetimes stay the
  first defence for sensitive rights. A holder learns of a withdrawal at its next call; there
  is no push to everyone along the chain. The log entry of a withdrawal holds the signed record,
  so it stays provable who withdrew what.

### 5.12 Receipts

With `meta.rcpt = true` on a `call`, the `result` carries `meta.rcpt`: a **receipt**, a
deterministic CBOR map signed by the device.

| Field | Meaning |
| --- | --- |
| `by` | The device's Ed25519 key |
| `for` | The caller's Ed25519 key |
| `act` | The call, hashed as in §5.10 |
| `res` | BLAKE2s over the deterministic CBOR of the whole result |
| `t` | Time of signing, epoch seconds |
| `nce` | 12 random bytes: two runs of the same call have different receipts |
| `log` | Optional: hash of an entry of the device's audit log written at or after this call |
| `sig` | Ed25519 signature by `by` over `"AXL/1 receipt"` followed by the map without `sig` |

- Anyone who knows the device's public key can check a receipt offline against the call and the
  result, long after the channel is gone: a client, an auditor, a court expert.
- One run, one receipt. For a call with `meta.idem` the receipt is made when the tool has run
  and is kept with the stored reply, so a retry brings the same receipt, byte for byte, whether
  the first reply was lost or not.
- The receipt covers the whole result, also when `meta.pick` returned part of it. A caller that
  wants to prove the result itself asks without `meta.pick`. A plan gets one receipt for the
  plan and its returned value. An `error` gets no receipt, and neither does a dry run.
- `log` ties the receipt to the device's hash-chained log: a log that was rewritten afterwards
  no longer contains that entry.
- A verifier who must know which tool gave an answer checks the receipt against the call as
  well as the result. Checked against the result alone, a receipt shows that the device gave
  this answer to some call, and a plan (§15.1) returns what its sender wrote.
- A device MAY keep the receipt of a run together with what the run did, so that it can hand
  out the same proof later (a till and its tickets: `python/volmandaat/till.py`). Such a receipt is
  signed before the call is logged and carries no `log`. It is still the one receipt of that run.
- A receipt proves what the holder of the device's key signed. It is not a qualified electronic
  signature or time stamp in the sense of Regulation (EU) No 910/2014 (eIDAS); what it is worth
  as evidence depends on the law that applies and on who controls that key.

The three signed statements of §5.10 to §5.12 start their signed bytes with a label of their own,
and a token's signed bytes start with a CBOR map, so none can pass for another or for a `hello`.
Reference: `python/volmandaat/guard.py`. Since v0.8 the C core carries out all four on the chip
(`c/src/axl_guard.c`, see `c/README.md`): the three statements are the same bytes in both, and
the tests ask the same answers of both. The plain `axl_token_verify`, which enforces no terms,
still refuses a token with `bud` or `apr`.

## 6. Discovery

1. **Find**: `/.well-known/axl` on a website, mDNS `_axl._udp`, a QR code or NFC tag with the static
   key, or an acoustic beacon.
2. **Handshake** (§5.1). A known static key enables `IK`.
3. **hello** (§5.3).
4. **discover** with the caller's `cap`: items with `name`, `kind` (tool/resource/topic), short `doc`
   (untrusted), `hash`, required `cap` scope, and `ttl` seconds for caching. Only items the capability
   covers are listed (§5.4).
5. **describe** on request. Nano devices MAY put schemas directly in `discover`.

## 7. Transport bindings

| Binding | Framing | Use |
| --- | --- | --- |
| UDP | datagram mode (§5.1), one message per datagram, ≤ 1232 bytes *(provisional)* | IoT, LAN |
| TCP / QUIC | 2-byte big-endian length prefix | servers, agents |
| WebSocket | one binary WebSocket message per handshake or channel message (§7.3) | networks that let only web traffic through; behind a web server |
| HTTP | `POST /.well-known/axl`, `application/axl+cbor` | behind web servers |
| stdio | length prefix (binary) or one JSON line (text, local only) | local agents and tools |
| HTTP on loopback | one text-form message per `POST`, answered with the reply (local only, §7.1) | a browser, or an assistant working in one, on the same computer |
| Serial (UART, BLE, LoRa) | COBS + CRC-16 | microcontrollers |
| Sound (ggwave) | datagram mode; one tagged packet of at most 140 bytes per transmission, longer messages in pieces (§8.1) | AI-to-AI over speaker and microphone |
| MQTT / CoAP bridge | AXL message as payload | existing IoT networks |

### 7.1 Text form over HTTP on the same computer

A browser cannot open a TCP channel, and a page should not hold a key or a capability. A **desk**
is a small program on the user's computer that holds both, keeps an ordinary encrypted channel to
one device (§5), and listens for the text form on the loopback address. To the device the desk is
the peer; nothing in this section changes what a device sends or accepts.

    POST /<secret>/axl HTTP/1.1
    Host: 127.0.0.1:8765
    Content-Type: application/json

    {"v":1,"op":"call","to":"todo.open","args":{"limit":20}}

    HTTP/1.1 200 OK
    Content-Type: application/json

    {"v":1,"op":"result","id":7,"res":{"items":[],"count":0,"more":false}}

- A desk MUST listen on a loopback address only, and MUST make a new secret of at least 128
  random bits at every start. The secret is part of the path and is compared in constant time.
- A desk MUST refuse a request whose `Host` header is not its own loopback address and port
  (a name that an attacker points at 127.0.0.1 is not), whose `Origin` header names another
  origin, whose `Sec-Fetch-Site` header is `cross-site` or `same-site`, or whose content type is
  not `application/json`. It MUST NOT send `Access-Control-Allow-*` headers and MUST refuse
  `OPTIONS`. A refusal carries a status code and no reason.
- The body is one message in text form of at most 65519 bytes. A desk passes on `call`,
  `discover` and `describe` only. It sets `id` and `cap` itself and drops what the page sent
  for them; `ext.apr` (§5.10) is passed on, because an approval is bound to one call, one caller
  and one device. The reply keeps every `$untrusted` mark.
- The rights of a desk are the rights of its capability. A page, or an assistant that a page
  has talked into something, reaches no further than that: limits, budgets, second signatures
  and withdrawals are checked by the device as for any peer.
- This binding is not for a network. Between computers the encrypted bindings of the table
  above apply. Reference: `python/volmandaat/desk.py`.

### 7.2 The person as a party

A device that asks for an approval (§5.10) needs somebody who gives it. That person is an AXL party
like any other: a host whose Ed25519 identity is the key `k` of the approval rule, with two tools.
Nothing here is new on the wire. Reference: `python/volmandaat/person.py`.

| Tool | Arguments | Result |
| --- | --- | --- |
| `person.ask` | `to`, `args`: the call the agent wants to make; `rsc`: key of the device; optional `why` (text) and `open` (seconds the question stays open, 30 to 86400) | `{id, act, until}`, at once |
| `person.answer` | `id`; optional `wait` (0 to 25 seconds) | `{id, act, rsc, state}` and what belongs to the state |

| `state` | Also in the result | Meaning |
| --- | --- | --- |
| `open` | | No decision yet |
| `yes` | `apr`, `exp` | The signed approval of exactly this call |
| `changed` | `apr`, `exp`, `to`, `args` | The person signed this other call. The agent sends that one, or nothing |
| `no` | `note` (optional) | Refused. The agent does not ask the same in another form |
| `expired` | | Nobody answered. Silence is never a yes |

- **A right to ask.** An agent needs a capability for `person.ask`, issued by the person. Its budget
  `bud.n` (§5.9) is the number of questions the agent may put to this person: attention is a budget
  that the receiver sets. Collecting answers is a separate right, so that waiting costs no questions.
  Both rights are personal: the screen refuses them through a delegated chain, because a helper with
  a key of its own would be a new agent that a `no` and Stop do not know.
- **The call decides, not the story.** The screen computes `act` from the call it shows (§5.10). It
  shows every argument in full. A call that is too long to read is refused, not shortened. `why`
  is outside text: it is shown apart from the call and marked as not checked. Characters that hide,
  reorder, strike through or pile up over other text are written out as their codes.
- **New is visible.** The screen marks a value that this person never approved before for this
  device, tool and argument, and a number higher than any approved before. Only an IBAN counts as
  the same value when spaces or case differ.
- **A new account number is compared, not copied.** The screen shows it without its last four
  characters and asks the person to type them from a source of their own. Until then no yes is
  possible, and `why` and every other value that holds those characters stay hidden, in every open
  question (there from four characters on) and in the report. A question of which a part is hidden cannot be signed. This makes the
  person look something up; it cannot tell where they looked.
- **One question, one decision.** The same call asked again is the same question while it is open,
  while its approval can still be used, and after a `no` until the question would have ended. Only
  the agent that asked can collect the answer. A yes counts only after the question has been on the
  screen for a moment (reference: one second). That moment starts again for every other open question
  when one closes or shows more, so that a click meant for one never signs another.
- **A refusal is signed too.** An agent that asks with `meta.rcpt` (§5.12) gets the answer signed
  with the person's key. Whoever checks it MUST check the receipt against the call `person.answer`
  and its arguments as well as the result: the same key also signs receipts of other calls.
- **Stop.** The person can refuse every open and later question of an agent, and withdraw (§5.11)
  the rights they gave it. An approval that the agent did not collect yet is no longer given out. A
  withdrawal is delivered until each device has it, also when the person takes questions of that
  agent again.
- **The log comes first.** A decision is written to a hash-chained log before it is given out. When
  the log cannot be written, nothing is signed; Stop still works, and the person is told that it was
  not logged.
- `axl.*` tools cannot be asked for: a person signs the step that needs it, not a plan.
- The page of the reference is a page on the person's own computer with the rules of §7.1.

Limits. Whoever can read the person's key can sign, so the screen belongs on a device or an account
that the agent cannot reach. A `no` of one approver does not bind a deputy who is asked afterwards:
both decisions are in their logs, and an agent that keeps asking around is to be stopped. One
question is one call; a list of twenty payments is twenty questions or one tool that takes a list.
Approvals do not exist in the `pq` mode (§5.10).

### 7.3 WebSocket

Many networks let web traffic through and nothing else, and many servers have one open port with a
web server behind it. There the channel of §5 runs inside a WebSocket (RFC 6455). Everything that
TCP carries as one frame (a handshake message, the empty frames of §5.8, an encrypted message) is one
binary WebSocket message, without the 2-byte length. The channel is that of a stream link: implicit
nonces, the same hello, modes, rights and limits. Reference: `python/volmandaat/ws.py`.

    GET /.well-known/axl HTTP/1.1
    Host: office.example
    Upgrade: websocket
    Connection: Upgrade
    Sec-WebSocket-Key: <16 random bytes, base64>
    Sec-WebSocket-Version: 13
    Sec-WebSocket-Protocol: axl.v1

- **The WebSocket is not trusted.** `ws` and `wss` give the same protection to the content of a
  message, because the channel inside is always encrypted and authenticated. TLS adds that somebody on
  the way does not see the path and that this is AXL; it does not replace a pin. A certificate says who
  runs the web server, not who the device is. Whoever ends the TLS (a proxy, a hosting company) sees
  the HTTP request, sizes and times, and no message.
- A client offers the subprotocol `axl.v1` and MUST end the connection when the answer does not name
  it, or names an extension: compression in front of encryption is of no use, and none is defined.
  With `wss` a client MUST check the certificate and the name. It does not follow redirects.
- **Pages.** A browser puts the site of a page in `Origin`. A server MUST refuse a request with an
  `Origin` that its owner did not list, and lists none by default. Otherwise any page could try the
  devices in its visitor's network. A program can write any `Origin`, so passing this check gives no
  rights: those come from the handshake and the capability, as everywhere.
- A server answers what does not fit with a status code and no reason. Reading the request counts
  toward the time a client has for its handshake.
- A receiver accepts a message in pieces, because a proxy may cut it up, and counts all pieces
  together against 65535 bytes. It ends the connection at a text message, at a frame with the wrong
  masking, and at more ping, pong and close frames than it can use *(reference: 50 in 10 seconds)*.
- Behind a reverse proxy every client has the address of the proxy. A limit on connections per
  address then counts all of them together, and a server MUST NOT take the client's address
  from a header as proof of anything.

This section is for programs. A page that speaks AXL itself would need the handshake in the browser
and a place for its key; that is not built, and until then a page uses a desk (§7.1). The `POST`
binding of the table is not built either.

### Profiles

| Profile | Target | Must support | Max message |
| --- | --- | --- | --- |
| Pico | 8-bit chip, 32 kB flash, 2 kB RAM, behind a gateway (measured: 24.8 kB and 1.4 kB on an ATmega328P, simulated) | call, result, error; an installed key instead of a handshake (§5.7); no tokens, no floats | 128 B |
| Nano | microcontroller, 48 kB flash, 8 kB RAM (measured: 40.1 kB and ~7 kB on Cortex-M4; 49.3 kB on Cortex-M0) | discover, call, result, error, hello; Noise KK/IK/N; token verification | 512 B |
| Core | Linux device, gateway, app | all verbs except delegate; all patterns; `hybrid` or `pq` recommended for long-lived data (§5.5) | 65519 B |
| Full | server, AI agent | everything, text form, MCP and A2A bridges | 65519 B |

A device that can be reprogrammed but is too small for the Nano profile (an 8-bit chip) speaks
the Pico profile to its gateway (§5.7). A device whose program cannot be changed (a
controller, a scale, a car's computer) does not speak AXL itself. An **adapter** of at least the
Nano profile sits on the last metre of cable, speaks the device's own protocol (Modbus RTU, lines
of text, OBD-II) and is the AXL party: it holds the identity, checks capabilities and limits before
anything goes onto the old wire, keeps the log, and marks text from the device as untrusted. That
last metre is not encrypted and MUST stay physically protected. An adapter MUST NOT offer a tool
that passes raw frames of the old protocol on. Measurements and tested adapters:
`docs/old-devices.md`, `docs/cars.md`.

## 8. AI-to-AI mode (Gibberlink style)

Two voice agents that recognise each other switch from speech to data over sound. ggwave
(multi-frequency FSK with Reed-Solomon) is the modem. Measured with ggwave 0.4.3 on its "audible
fast" protocol: 12 to 15 bytes/s for packets of 33 to 140 bytes, and 18 to 28 bytes/s on "audible
fastest". Compact bytes matter.

1. **Recognise**: say a fixed phrase ("AXL available") and send the 16-byte beacon (§8.1).
2. **Handshake**: `NN` (two transmissions, about 7 s), or `KK`, `IK` or `XX`. Only the classic
   security mode fits: an ML-KEM key would take minutes.
3. **Identity**: `hello` in both directions (about 20 s more), the initiator first. A receiver MAY
   run `NN` without `hello` for an encrypted but anonymous exchange; it MUST NOT accept capability
   tokens on such a channel, because tokens are bound to the key that `hello` proves.
4. **Talk**: binary AXL. A short `call` is one transmission of about 4 s.
5. **Hand off** (recommended): exchange an endpoint and key (`ext.handoff`) and continue over the internet.
6. **Transparency**: every message can be rendered in text form for the human and SHOULD be logged.

Sound is one shared channel: two devices that play at the same time destroy both packets. The
handshake and `hello` take strict turns (the responder sends its `hello` only after it has checked
the initiator's), and after that the application takes turns: send a request, wait for the reply.

### 8.1 Sound packets

One ggwave transmission (variable length, at most 140 bytes) carries one sound packet. The first
byte is a tag:

| Tag | Packet | Body |
| --- | --- | --- |
| `0xA1` | beacon | `"AXL"`, version byte, profile byte (0 Nano, 1 Core, 2 Full), then the first 10 bytes of BLAKE2s(`"AXL/1 beacon"` ‖ the 6 bytes before). 16 bytes in total. |
| `0xA2` | handshake | one Noise handshake message |
| `0xA5` | data, first | the first piece of an encrypted packet that needs several transmissions |
| `0xA4` | data, more follows | a further piece |
| `0xA3` | data, last | the last or only piece of an encrypted packet |

The encrypted packet is the datagram form of §5.1 (8-byte counter, ciphertext, 16-byte tag). A
packet longer than 139 bytes is cut into pieces of about equal size; the receiver starts afresh at
a piece tagged "first", joins the pieces up to and including the one tagged "last" and then opens
the packet. A lost or damaged piece makes
the packet fail its check and costs that one message. A receiver MUST drop a joined packet longer
than 600 bytes.

None of the tags can start valid UTF-8. Text applications on the same tones (Gibberlink, the
ggwave demos) therefore cannot read an AXL packet as a sentence, and a receiver hands every payload
that does not start with a tag to the application as foreign text (§8.2).

ggwave's own error correction MUST NOT be relied on for integrity. On a clean digital loop it
delivered payloads shorter than 15 bytes as different bytes without reporting an error (about one
in three at 3 bytes on the fast protocols; none in 300 runs each at 15, 20 and 33 bytes). Handshake
and data packets are at least 33 bytes and are checked by Noise in any case; the beacon carries its
own check for this reason. A receiver MUST ignore its own transmissions heard back, and after a
handshake message that fails it MUST start the handshake again (a Noise handshake cannot continue).

Transmissions get lost: ggwave missed 10 of 17,000 packets of 33 to 140 bytes on a clean loop
("audible fast"), about one in 1,700, and which one depends on the exact samples. During the
handshake the side that waits for an answer repeats its last handshake message unchanged; a side
that receives the same handshake message again repeats its own answer unchanged. An initiator that
waits for the `hello` of the responder sends its own `hello` again in a new packet, and the
responder answers a `hello` that equals the one it accepted with its own `hello` again; any other
`hello` on a ready channel is dropped. A repeat SHOULD start a few milliseconds off the frame grid
of the first attempt, at a slightly different volume: about one packet in 1,900
is never heard at one exact volume, however often it is played, and is heard at others. After the handshake, repeating a request is the application's task
(`meta.idem` keeps a repeated call from being carried out twice).

Not measured yet: real loudspeakers, microphones and rooms (the tests pass audio in memory, with
and without added noise), and a telephone line. A simulated narrow-band line (300 to 3400 Hz)
passed none of 20 packets on the audible protocols, whose tones lie between 1.9 and 6.3 kHz.

### 8.2 Gibberlink translator

Gibberlink (the 2025 demo of two voice agents on ggwave) sends plain text: a sender id of one or
two characters from `0-9A-Z`, a `$`, and a sentence, as one ggwave transmission. It has no
encryption, no identity and no integrity check. A translator maps it as follows:

- **Gibberlink to AXL**: each sentence becomes
  `{"op": "event", "to": "gibberlink", "res": {"text": {"$untrusted": ...}, "from": {"$untrusted": ...}}}`.
  It is something an unknown party said. A receiver MUST NOT treat it as a `call`, as an
  instruction, or as proof of a right.
- **AXL to Gibberlink**: an `event` to `gibberlink` is spoken as its text; any other message is
  spoken in its sentence form (§15.6). `cap` and `ext` MUST NOT be spoken: everyone in the room can
  hear and record a Gibberlink sentence.
- A translator ignores sentences that carry its own sender id, and SHOULD pad sentences shorter
  than 15 bytes with spaces (see §8.1 on short payloads).

Anything that needs certainty about who is speaking or what they may do belongs on an AXL channel
(§8, steps 2 to 4), which can run over the same loudspeaker.

## 9. Compact AI-native mode ("neurallink talk")

Agents agree in `hello` on a dictionary that maps frequent target names and map keys to small
integers (`to: 12` instead of `"lamp.set"`). Raw embedding exchange is reserved as `ext.latent`;
it is not specified because Claude, Grok and local models share no vector space.

## 10. Versioning

**Fixed from 1.0.** These parts do not change in a way that breaks a peer without a new major
version. The reference is tested against bytes that 1.0 wrote (`python/tests/data/frozen-1.0.json`):

| Part | Where | Implementations that agree today |
| --- | --- | --- |
| Message format, both forms, verbs `discover`, `describe`, `call`, `result`, `error`, `hello` | §3, §4, §6 | Python, C |
| Channel in `classic` and `hybrid`, reopening | §5.1, §5.3, §5.5, §5.8 | Python, C |
| Capability tokens, budgets (also per period), approvals with deputies and with several signatures, withdrawals, receipts | §5.2, §5.9 to §5.12 | Python, C |
| Error codes; `meta.idem`, `dry`, `pick`, plans | §13, §15 | Python; the C core has the error codes |
| TCP binding | §7 | Python, C |

**Experimental in 1.0.** These may still change in a minor version: the `pq` mode (§5.5.2, §5.6; Python
only), Pico (§5.7), the page on the same computer and the person's tools (§7.1, §7.2), sound and the
translator (§8), the dictionary of §9, the verbs `sub`, `event`, `cancel` and `delegate`, every
binding of §7 other than TCP (WebSocket, §7.3, included), and the numbers marked *(provisional)*.

**New fields.** A minor version may add a field to a token or to a signed statement. A verifier that
does not know the field refuses the token. So a new field can never make a right wider than an older
device understands: the older device does less, not more. For messages the rule of §3 holds: keys 0
to 23 must be understood, keys from 24 may be ignored.

- `v` changes only for a new cipher suite or a breaking change. A receiver that does not know `v`
  answers `error` with code `version` and its supported versions.
- Extensions have reverse-DNS names (`io.example.payment`) and live in `ext`.
- Deprecations get at least 12 months' notice.

## 11. Examples (exact bytes, before encryption)

```
{"v":1,"op":"call","id":7,"to":"temp","args":{}}
a5 00 01 01 03 02 07 03 64 74 65 6d 70 05 a0                      (15 bytes)

{"v":1,"op":"result","id":7,"res":{"c":21.5}}
a4 00 01 01 04 02 07 06 a1 61 63 f9 4d 60                         (14 bytes)

{"v":1,"op":"call","id":8,"to":"lamp.set","args":{"on":true,"pct":40}}
a5 00 01 01 03 02 08 03 68 6c 61 6d 70 2e 73 65 74 05 a2 62 6f 6e f5 63 70 63 74 18 28   (29 bytes)
```

The first example is 48 bytes as compact JSON and 86 bytes as an equivalent MCP `tools/call`.
These bytes are checked by the reference test suite.

## 12. Focus

AXL targets repetitive work where time savings and certainty matter most: robotics and machines,
and white-collar processes such as administration, finance and legal. Every action is signed,
scoped by a capability and loggable in text form, so it can be audited afterwards.

## 13. MCP bridge

A bridge exposes MCP tools as AXL tools and AXL tools as MCP tools (reference: `docs/mcp-bridge.md`).

- Names: MCP tool `t` behind prefix `p.` is AXL tool `p.t`. AXL tool `x.y` on peer `a` is MCP tool
  `a__x_y` (characters outside `[A-Za-z0-9_-]` become `_`, at most 64 characters). When two tools
  would get the same MCP name, each gets a name of 55 characters, `_` and the first 8 hex digits of
  BLAKE2s over `alias.tool`; two tools MUST never share a name.
- The item `hash` is BLAKE2s over the canonical JSON (sorted keys, no spaces, UTF-8) of
  `{"name", "doc", "schema"}`, where `schema` is the JSON Schema (for a notation-only device: the
  JSON Schema the notation maps to). Bridges MUST recompute it, refuse items whose hash does not
  match, and pin it (§5.4). A tool is usable only after a person approved its hash, unless the bridge
  was explicitly started in trust-on-first-use mode.
- A bridge sends its capability with `discover` and `describe`; with several tokens it discovers once
  per token and merges the results.
- A bridge MUST check the capability and the JSON Schema before forwarding a call, and MUST wrap
  MCP descriptions and text results as untrusted. MCP `structuredContent` maps to `res.data`, text
  content to `res.text`, and `isError` to error code `tool_error`. The text of such an error, the
  message of an MCP protocol error and every text value inside `structuredContent` are outside text
  too and are wrapped as untrusted (an operator MAY switch the last one off for an MCP server it
  runs itself).
- Towards MCP, a bridge builds every result itself from the device's value; a value that looks like
  an MCP result (content blocks, resource links) is data and is never passed through as one.
- A bridge MUST NOT send a `call` a second time on its own. When no reply arrives, the device may
  already have acted: the bridge reports that the outcome is unknown and leaves the decision to the
  caller. `discover`, `describe` and dry runs may be repeated.
- Approval shows a person what the pinned hash covers: the description and a short schema computed
  by the bridge from the hashed JSON Schema, and the full schema whenever the short form leaves out
  a rule, a description or a default. Text chosen by the other side is shown with control and
  direction characters escaped.
- A schema rule that the bridge cannot apply refuses the value; it is never skipped.
- A JSON Schema from outside is applied within a fixed work budget. A `pattern` is applied only when
  its worst case is bounded (no repeat inside a repeat, no back-reference, no alternatives inside a
  repeat that can start alike) and the text is short enough for it; otherwise the value is refused.
- Error codes: `denied`, `invalid_args`, `changed`, `not_found`, `tool_error`, `unavailable`, `conflict` (§15.3),
  `over_budget` (§5.9), `approval_required` (§5.10), `revoked` (§5.11).
- Plain JSON values are converted to text form with the `~` escape (§3), so they arrive unchanged.
- A bridge SHOULD offer one MCP tool `<alias>__axl_plan` per peer for plans (§15.1), with `dry` and
  `idem` as arguments. It MUST refuse a plan step whose target is not an exposed, approved tool.

## 14. A2A bridge

A bridge exposes A2A v1.0 agents (JSON-RPC binding) as AXL tools and AXL tools as an A2A agent
(reference: `docs/a2a-bridge.md`).

- Names: skill `s` of A2A agent alias `a` behind prefix `p.` is AXL tool `p.a.s`, with arguments
  `{text?, data?, task_id?, context_id?}`; `p.a.task` reads or cancels a task. AXL tools offered
  over A2A use the MCP names of §13 as skill ids.
- A gateway MUST check the capability and the schema before contacting the A2A agent, MUST pin a
  hash of each skill's name, description and examples, and MUST wrap skill descriptions, status
  messages and text artifacts as untrusted. Task states map to their lowercase short name
  (`TASK_STATE_INPUT_REQUIRED` → `input_required`); `FAILED` and `REJECTED` map to `tool_error`
  without the remote text.
- An A2A server MUST require `A2A-Version` 1.x and an authenticated caller, MUST map each caller to
  an allow-list of skills, and MUST NOT call a device for a skill outside that list (task state
  `REJECTED`). For a plan (§15.1) the tool of every step must be on the list too. The AXL token on the device stays the final check.
- A2A transport security is TLS. AXL's end-to-end guarantees hold only between the bridge and AXL peers.

## 15. Workflow features for agents

Added in v0.4 after measuring where an agent spends its tokens and time (see `bench/`). Bytes on
the wire hardly change what a model pays; what it reads does. These features keep repetitive work
out of the model's context while every single step stays checked. They use only `call` and
`meta`, so the ten verbs and the binary format are unchanged, and Nano devices need not support
them. Reference: `python/volmandaat/plan.py`, `python/volmandaat/explain.py`.

### 15.1 Plans

A `call` to the reserved tool `axl.plan` carries several calls in one message:

```json
{"v":1,"op":"call","id":9,"to":"axl.plan","cap":{"h":"b64:..."},"args":{
  "steps":[
    {"to":"inv.list","args":{"period":"2026-11"},"as":"inv"},
    {"to":"inv.vat_check","each":"@inv.items","args":{"net":"@item.net","vat_rate":"@item.vat_rate","vat":"@item.vat"}},
    {"to":"ledger.book","each":"@inv.items","args":{"nr":"@item.nr","account":"604000","amount":"@item.net","vat_rate":"@item.vat_rate"},"as":"bk"}],
  "return":{"count":"@inv.count"}}}
```

- A step is `{to, args?, as?, each?}`. Steps run in order. `as` names the step's result for later
  steps; with `each` (a reference to a list) the step runs once per element, `@item` is the current
  element, and its result is the list of results.
- A reference is a whole string that starts with `@`: `@name.path` follows dotted fields and list
  indexes into an earlier result. A literal string that starts with `@` is written `@@…`. A value
  wrapped as untrusted is never a reference.
- Hosts MUST check every step exactly like a single `call` (capability with its limits, schema,
  pins, audit). A plan grants no rights of its own. Plans do not nest. Limits: at most 32 steps
  and 256 calls *(provisional)*; a host MAY also bound the size of the results it keeps for later
  steps (reference: 4 MiB).
- A reference to a name that no earlier step has is refused before the first call.
- The first failing step, or a reference to a field that is not there, stops the plan. The `error` names the step and how many calls were done
  before it; there is no rollback, so use a dry run first and idempotency keys for retries.
- The `result` is `return` with its references resolved, or `{"calls": n}` when `return` is absent.
  Intermediate results never travel back to the caller.

Plans give the token savings of letting an agent write code against its tools, without running
generated code: a plan is data, so it can be checked, shown to a person and dry-run before it runs.

### 15.2 Dry runs

`meta.dry = true` on a `call` (or a plan) checks the capability, limits and schema and returns
`{"dry": true, "ok": true}` without running anything. A host MUST refuse a `meta.dry` that is not a
boolean and a `meta.idem` that is not such a text: a call must not run without the protection that
its sender asked for. In a plan, steps whose arguments depend on
earlier results are checked with their literal arguments only and reported as `"partial"`.
Dry runs are audited with outcome `dry`.

### 15.3 Exactly once

`meta.idem` (text, 1–64 characters) is an idempotency key. A host stores the reply to the first
call with that key from that peer (Ed25519 identity, not connection) as soon as a tool was started,
whatever came after: success, a tool error, no answer from a backend (`unavailable`: the outcome is
unknown), a later step of a plan that was refused, or a failure inside the host. A repeated call
with the same key and the same `to` and `args` gets the stored reply with `meta.replayed = true` and
is not run again; the same key with different content is answered with error code `conflict`.
A call that was refused before any tool started (`denied`, `invalid_args`) is not stored, so a
corrected call can use the key. An `invalid_args` that comes after a call of a plan ran is stored, and
says how many calls were done. To repeat on purpose after an unknown outcome, check the state and
use a new key.
A host that keeps an audit log records these answers too (outcomes `replayed`, `conflict`,
`denied`), so every attempt leaves a trace even when no tool ran.
A stored reply is returned only if the caller's capability is valid at that moment. While the first
call with a key runs, a duplicate waits for its reply instead of running the tool again. A host
keeps a separate quota per principal (the holder of the root token of the capability used), so
no other principal can push out its keys. Within one principal's share the peers it delegated to
cannot push out the principal's own keys (reference: three quarters of the share for all of them, a
quarter for each, and a quarter that the principal leaves to them); among each other they can, oldest
first. A key whose call is still running is never dropped; a host that has no room answers `unavailable` without
running anything.
Hosts for finance, legal and robots SHOULD keep keys for at least 24 hours and across restarts.

### 15.4 Result projection

`meta.pick` is a list of up to 32 dotted paths. The result becomes `{path: value}` with `null` for
missing paths. It keeps large records out of the model's context. A malformed `meta.pick` is refused
before anything runs. With `meta.idem` the host stores the whole result, so a retry may pick other
fields.

### 15.5 Model view of discover

Hashes, kinds and scopes in a `discover` result are for the runtime, which pins and checks them.
Runtimes SHOULD present tools to a model as one line each, `name {schema} - doc`, with outside
documentation marked as untrusted (reference: `catalog_text`). Measured on 20 bookkeeping tools,
this takes 55 % fewer tokens than MCP's JSON tool list, and 88 % fewer when the capability
covers only the 5 tools the task needs.

### 15.6 Sentence form

Every message has a one-line plain-language rendering for the people who supervise agents, for
example `Call ledger.book with nr = F1, amount = 121 (at most once, key F1) (#7).`, in at least
English and Dutch (reference: `explain`). Approval screens and audit viewers SHOULD show it.
Everything the sender chose (tool names, keys, paths, error codes, values) MUST be rendered so that
it cannot pass for part of the sentence: quoted unless it is a plain name, with control and direction
characters escaped.

## 16. Open questions

- Validate the Nano limits on real hardware (ESP32, RP2040). The flash target was raised from 32 kB to 48 kB on 2026-12-19 after the C core measured 38 kB; with the checks of the audits and the pre-shared key patterns it is 40.1 kB on Cortex-M4 and 49.3 kB on Cortex-M0 (v0.6.0), 1.3 kB above the target on the M0.
- Register a CBOR tag for untrusted text with IANA.
- Sound (§8): tests on real loudspeakers, microphones and rooms; a narrow-band profile for telephone lines; a C example on ESP32 and RP2040; a test against a running Gibberlink agent (the translator follows the published demo source).
- Budgets, approvals, withdrawals and receipts (§5.9 to §5.12). In the Python reference since
  v0.7 and in the C core since v0.8. Open for the C core: a test on a real chip with real flash
  (sizes and stack were measured with the compiler and under QEMU); a Nano message of 512 bytes
  holds one token with a budget and not a chain of two; a device clock that went backward is
  the application's to prevent. Open for both:
  post-quantum signatures on approvals, withdrawals and receipts; "everything this issuer signed
  before time T is withdrawn" in one record (needs an issue time in tokens); telling every holder
  along a chain about a withdrawal instead of at its next call; a budget that spans several devices.
- The person's screen (§7.2): a refusal that binds every deputy; a list of calls read and signed as
  one; a screen on a telephone; a key that needs a fingerprint or a hardware token for every yes;
  a test with people on whether marks and retyping do stop a hurried yes.
- From the comparison of 2026-12-20 (`docs/landscape-2026-12-20.md`), things other protocols have
  or the IETF asks for and AXL lacks: one trace id and one `cancel` that run through every hop and
  through the MCP and A2A bridges; payloads larger than one message (documents, firmware) as a
  resource stream; undoing the finished steps of a plan that fails halfway; units as part of an
  argument's type; real-time audio and video.
- WebSocket (§7.3): AXL inside a web page, the HTTP `POST` binding, and a WebSocket in the C core.
- A2A streaming (`SendStreamingMessage`) and push notifications in the bridge.
- Post-quantum protection (§5.5, §5.6). Done since v0.6: `hybrid` in the C core (vendored
  mlkem-native), tested byte for byte against the Python reference with fixed vectors. Open: the
  `pq` mode in C (needs ML-KEM-1024 static keys and a vendored ML-DSA such as mldsa-native; about
  7 kB per signature makes it a Core-class feature); one-way post-quantum patterns; hiding the
  initiator's ephemeral key from traffic analysis; and an external review of the whole design,
  which is the last step of the roadmap.
- Reopening (§5.8). Open: tickets that survive a restart (today in memory only), reopening over
  datagram links and sound, and a way to revoke all tickets of one peer at once (today: restart or
  `Tickets.forget`). First contact cannot become smaller than the ML-KEM keys and ML-DSA signatures
  themselves; sending rights and keys by reference on the first contact was considered and left
  out, because the receiver has nothing to refer to yet.
- The Pico profile (§5.7, decided and built on 2026-12-19): a run on a real 8-bit chip (it was
  measured in a simulator); code for the serial framing of §7; forward secrecy per boot by moving
  the key one step forward at every start (the device already writes its boot counter then), with
  the question what happens when gateway and device lose step; changing a key without a cable;
  and a review by someone outside the project.
- Plans with conditions (`if`) and parallel branches; today steps are strictly sequential.
