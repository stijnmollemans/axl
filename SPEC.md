# AXL — Agent eXchange Language — Specification v0.4 (draft)

Originated by **Stijn Mollemans**. Status: experimental draft, revised 2026-12-19 after a security review and a re-evaluation (see `docs/re-evaluation-2026-12-19.md`). Licensed CC BY 4.0.

AXL is one compact, always-encrypted message language that an AI agent, a server and a
48 kB sensor chip all speak the same way. Goal: a performant bridge between AI and every
other system — computers, IoT, websites, other models — without loss and without
man-in-the-middle attacks.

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
| 7 | `err` | map | error | `{"code": text, "msg": text}` |
| 8 | `meta` | map | no | Trace id, deadline, priority, language, `async` |
| 9 | `ext` | map | no | Named extensions |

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

- Time is whole epoch seconds (1970 to 9999). Sub-second values are sent as plain numbers.
- Map keys inside values MUST be text. Floats MUST be finite (no NaN or Infinity).
- In text form, map keys starting with `$` are reserved; only `{"$untrusted": ...}` is defined.
- Text form MUST NOT contain duplicate keys. Base64url MUST be canonical (no padding, no foreign characters).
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
grammar and the full mapping table are in `python/axl/schema.py` and `docs/mcp-bridge.md`.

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
version; there is no downgrade path. The optional post-quantum hybrid patterns (`XXhfs`, `IKhfs`,
`KKhfs`, `NNhfs`, §5.5) add ML-KEM-768 to this suite without changing it.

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
| `sig` | Signature by `iss` over the map without `sig` |

A verifier checks the chain from its trusted root: each token's `iss` equals the previous `aud`,
`prf` matches, `ops`, `to`, `lim` and `exp` only narrow, and `rsc` is kept. Verifiers MUST check
the schema of every token (key lengths, types, known verbs) and treat any malformed token as
invalid. A chain holds at most 8 tokens. A limited argument that is absent is allowed; a present
one MUST be a number (not a boolean) inside the bounds. The leaf's `aud` MUST equal the peer's
key proven in `hello`. After a chain has been verified in a session, the client MAY send only
`{"h": BLAKE2s(leaf)}`, which saves ~170 bytes per call.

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

### 5.5 Post-quantum hybrid handshake (optional)

A future quantum computer could break X25519 and decrypt traffic recorded today ("record now,
decrypt later"). Finance, legal and personal data is often kept for many years (in Belgium 10 years
for accounting records and VAT invoices), so AXL offers hybrid forward secrecy following the Noise
"hfs" extension: an ephemeral ML-KEM-768 key exchange (FIPS 203) on top of the X25519 exchanges.
The session keys depend on both, so the channel stays secret as long as either X25519 or ML-KEM holds.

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

Rules:
- There is no in-band negotiation. An endpoint is configured for a pattern; one configured for an
  `hfs` pattern never completes a classic handshake (the messages and transcript differ), so an
  attacker cannot downgrade it.
- Core and Full implementations SHOULD support the `hfs` patterns and SHOULD use them for data that
  must stay confidential for years (finance, legal, personal data). Nano does not support them: the
  first message alone is larger than the 512-byte Nano limit.
- The `hfs` first message (about 1.2 kB) does not fit one UDP datagram of 1232 bytes with `IK`/`KK`,
  nor a sound packet; use `hfs` on stream links (TCP, WebSocket, stdio, serial).
- Early data in the first message keeps the rules of §5.1.
- Identity (`hello`, §5.3) and capability tokens (§5.2) stay Ed25519. A quantum computer built later
  cannot forge a signature in a session that is already over, so these are not exposed to "record
  now, decrypt later". Post-quantum signatures (ML-DSA) are planned for AXL/2 (§16).

Cost, measured with the Python reference: a hybrid `XX` handshake is 2,480 bytes instead of 192 and
takes about 0.25 ms more CPU on a laptop. Transport messages are unchanged.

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
| WebSocket | one binary frame per message | browsers |
| HTTP | `POST /.well-known/axl`, `application/axl+cbor` | behind web servers |
| stdio | length prefix (binary) or one JSON line (text, local only) | local agents and tools |
| Serial (UART, BLE, LoRa) | COBS + CRC-16 | microcontrollers |
| Sound (ggwave) | datagram mode, one message per sound packet | AI-to-AI over phone or speaker |
| MQTT / CoAP bridge | AXL message as payload | existing IoT networks |

### Profiles

| Profile | Target | Must support | Max message |
| --- | --- | --- | --- |
| Nano | microcontroller, 48 kB flash, 8 kB RAM (measured: 38 kB and ~6 kB on Cortex-M4) | discover, call, result, error, hello; Noise KK/IK/N; token verification | 512 B |
| Core | Linux device, gateway, app | all verbs except delegate; all patterns (`hfs` recommended, §5.5) | 65519 B |
| Full | server, AI agent | everything, text form, MCP and A2A bridges | 65519 B |

## 8. AI-to-AI mode (Gibberlink style)

Two voice agents that recognise each other switch from speech to data over sound. ggwave
(multi-frequency FSK with Reed-Solomon) carries 8–16 bytes/s, so compact bytes matter.

1. **Recognise**: say a fixed phrase ("AXL available") and send a 3-byte beacon (`v`, profile).
2. **Handshake**: `NN` (32 + 48 bytes, roughly 5–10 s), or `KK` if the agents know each other.
3. **Talk**: binary AXL. A 15-byte `call` + 17 bytes overhead takes 2–4 s.
4. **Hand off** (recommended): exchange an endpoint and key (`ext.handoff`) and continue over the internet.
5. **Transparency**: every message can be rendered in text form for the human and SHOULD be logged.

## 9. Compact AI-native mode ("neurallink talk")

Agents agree in `hello` on a dictionary that maps frequent target names and map keys to small
integers (`to: 12` instead of `"lamp.set"`). Raw embedding exchange is reserved as `ext.latent`;
it is not specified because Claude, Grok and local models share no vector space.

## 10. Versioning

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
- A JSON Schema from outside is applied within a fixed work budget. A `pattern` is applied only when
  its worst case is bounded (no repeat inside a repeat, no back-reference, no alternatives inside a
  repeat that can start alike) and the text is short enough for it; otherwise the value is refused.
- Error codes: `denied`, `invalid_args`, `changed`, `not_found`, `tool_error`, `unavailable`, `conflict` (§15.3).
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
  `REJECTED`). The AXL token on the device stays the final check.
- A2A transport security is TLS. AXL's end-to-end guarantees hold only between the bridge and AXL peers.

## 15. Workflow features for agents

Added in v0.4 after measuring where an agent spends its tokens and time (see `bench/`). Bytes on
the wire hardly change what a model pays; what it reads does. These features keep repetitive work
out of the model's context while every single step stays checked. They use only `call` and
`meta`, so the ten verbs and the binary format are unchanged, and Nano devices need not support
them. Reference: `python/axl/plan.py`, `python/axl/explain.py`.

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
  and 256 calls *(provisional)*.
- The first failing step stops the plan. The `error` names the step and how many calls were done
  before it; there is no rollback, so use a dry run first and idempotency keys for retries.
- The `result` is `return` with its references resolved, or `{"calls": n}` when `return` is absent.
  Intermediate results never travel back to the caller.

Plans give the token savings of letting an agent write code against its tools, without running
generated code: a plan is data, so it can be checked, shown to a person and dry-run before it runs.

### 15.2 Dry runs

`meta.dry = true` on a `call` (or a plan) checks the capability, limits and schema and returns
`{"dry": true, "ok": true}` without running anything. In a plan, steps whose arguments depend on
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
corrected call can use the key. To repeat on purpose after an unknown outcome, check the state and
use a new key.
A host that keeps an audit log records these answers too (outcomes `replayed`, `conflict`,
`denied`), so every attempt leaves a trace even when no tool ran.
A stored reply is returned only if the caller's capability is valid at that moment. While the first
call with a key runs, a duplicate waits for its reply instead of running the tool again. A host
keeps a separate quota per principal (the holder of the root token of the capability used), so
neither another peer nor any number of delegated identities can push out someone else's keys. A key
whose call is still running is never dropped; a host that has no room answers `unavailable` without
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

- Validate the Nano limits on real hardware (ESP32, RP2040). The flash target was raised from 32 kB to 48 kB on 2026-12-19 after the C core measured 38 kB.
- Tighten the text-form rules: today `to` may be a byte string or time, `cap.chain` items may be text, and `args`/`meta`/`ext` may be an untrusted-text tag instead of a map (both implementations accept this).
- Register a CBOR tag for untrusted text with IANA.
- Should the acoustic `NN` mode always require `hello` identity proof?
- Token revocation (UCAN 1.0 has a revocation sub-spec; AXL has none yet).
- A2A streaming (`SendStreamingMessage`) and push notifications in the bridge.
- Post-quantum protection. The hybrid handshake (§5.5) protects confidentiality now; open are the
  C core (needs a vendored ML-KEM such as mlkem-native), official Noise test vectors for `hfs`
  (none exist yet), and post-quantum signatures (ML-DSA) for `hello` and tokens in AXL/2.
- Plans with conditions (`if`) and parallel branches; today steps are strictly sequential.
