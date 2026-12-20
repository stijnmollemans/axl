# Roadmap

Last reviewed on 2026-12-20. Every open item was checked against the code, the spec and outside
sources on that day; the result is in the column "Still needed?".

## Done

| Step | Status |
| --- | --- |
| Spec v0.1, primer, Python reference | Done |
| Security review and fixes (v0.1.1) | Done |
| C core for microcontrollers, ARM and non-ARM, Windows and Linux | Done (v0.4.0), see c/ |
| Fortran binding and assembly hot paths | Done (v0.4.0) |
| MCP bridge (MCP tools as AXL tools and back) | Done (v0.2.0), see docs/mcp-bridge.md |
| A2A bridge | Done (v0.4.0), see docs/a2a-bridge.md |
| Security modes chosen by the user: classic, hybrid (X25519 + ML-KEM-768), post-quantum (ML-KEM-1024, ML-DSA-87) | Done (v0.5.0), see docs/security-modes.md |
| Sound binding on ggwave (beacon, handshake, `hello`, messages) | Done in Python (2026-12-19), see docs/sound.md. Tested on real ggwave audio in memory. |
| Gibberlink translator, both directions | Done in Python (2026-12-19), see docs/sound.md. Follows the published demo source. |
| Hybrid protection in the C core (X25519 + ML-KEM-768), and a pre-shared key on the classic mode for chips too small for it | Done (v0.6.0), see c/README.md and SPEC §5.5.3. About 9 kB of flash and 20 kB of free RAM for hybrid; tested under emulation, not yet on real hardware. |
| Smaller hybrid and post-quantum contacts: reopening a channel with a ticket, 128 bytes in every mode | Done (v0.6.0), see docs/security-modes.md and SPEC §5.8. Checked, with a new internal audit (docs/audits/2026-12-19-compaction-audit.md). The first contact keeps its size. |
| Classic stays available: a separate classic door next to hybrid or post-quantum, with its own list of allowed tools | Done (v0.6.0), SPEC §5.5.4 |
| Certainty around one action: withdrawing a right (token revocation), a second signature on one exact call (four eyes), budgets over many calls, signed receipts | Done in Python (v0.7.0), see docs/certainty.md and SPEC §5.9 to §5.12. Chosen after a comparison with other protocols (docs/landscape-2026-12-20.md), with an internal audit (docs/audits/2026-12-20-certainty-audit.md). |
| The same certainty on the chip: budgets, second signature, withdrawal and receipts in the C core | Done (v0.8.0), see c/README.md and the example c/examples/nano_pump.c. About 10 kB of flash, 5 kB of stack and 3.9 kB of RAM for two tables of 8 rows; tested against the Python reference and under emulation, not yet on real hardware. Internal audit: docs/audits/2026-12-20-c-guard-audit.md. |

## Open, in planned order

The classic mode stays available in every step, for small, old or otherwise incompatible devices.
The external audit comes last, so that it looks at the finished design.

| # | Step | Status | Still needed? | Next action |
| --- | --- | --- | --- | --- |
| 1 | Sound: real hardware | Planned | Yes. The sound binding has only been tested with audio passed in memory. | Test through real loudspeakers and microphones, test against a running Gibberlink agent, a C example for ESP32 and RP2040. Needs hardware from the owner. |
| 2 | Hybrid protection in the C core | Done (v0.6.0) | Built: hybrid X25519 + ML-KEM-768, and a pre-shared key for chips too small for ML-KEM. Classic stays possible. | Test on a real ESP32 and RP2040 (needs hardware from the owner). |
| 3 | Certainty in the C core | Done (v0.8.0) | Built: a chip counts budgets, asks for the second signature, obeys withdrawals and signs receipts, with tables the application stores. A chip takes chains of at most 4 rights and counts whole numbers only. | Test on a real ESP32 and RP2040 with real flash (needs hardware from the owner). Later: the reference keeps ended rows the way the chip does, budgets per period, approval by k of n people. |
| 4 | Phones, tablets and Macs: every usable port | Planned, plan below | Yes. Today TCP and sound are implemented; WebSocket, HTTP, serial and Bluetooth are in the spec only. | WebSocket and HTTP binding first, then AXL in the browser, then serial and Bluetooth LE. |
| 5 | Smaller hybrid and post-quantum messages | First round done (v0.6.0) | Every contact after the first now costs 128 bytes in each mode (reopening with a ticket); checked, audited internally, sites updated. The first contact still costs 2,756 bytes in hybrid and 24,264 in post-quantum, almost all of it keys and signatures of fixed size. | Open: tickets that survive a restart, reopening over datagram links and sound, and the same for the new ports of step 4. |
| 6 | External security audit | Planned, last | Yes. The internal AI-assisted audits are not independent. | Prepare the audit file (scope, threat model, frozen version). The owner picks the route and sends the request. |

Found in the comparison of 2026-12-20 and not planned in a step yet: one trace id and one cancel
through every hop and through the bridges, payloads larger than one message, undoing the finished
steps of a plan that fails halfway, units in argument types, an attack study with language models
in the loop (as the DCP paper did).

Also open, from SPEC §16: Nano limits on real ESP32 and RP2040 hardware, A2A streaming and push
notifications, plans with conditions, IANA tag for untrusted text, post-quantum in the C core beyond
hybrid (ML-KEM-1024 and ML-DSA-87 need a Core-class device).

## 3. Withdrawing a right: what was built

Built in v0.7.0 as SPEC §5.11, modelled on the UCAN revocation rules. What changed against the
first design, and why:

- **A record comes with the chain that proves it**, from the device's root down to the withdrawn
  token. The device then stores only the hash, so strangers cannot fill the list with records
  about rights that do not exist.
- **The holder may withdraw its own right** as well as every issuer above it.
- **Room is bounded beneath every token** (256, 64, 16, 4 by depth). The first design charged
  room to the signer; the audit showed that a holder can make signers for free. When the room
  beneath a token is used up, that token itself is withdrawn in place of the records beneath it:
  nothing is dropped, and only the subtree that used up its room pays.
- **The owner's records have reserved room.**
- Still true: irreversible, kept until the token ends, delivered with a `call` to `axl.revoke` by
  anyone, short lifetimes stay the first defence because an offline device hears nothing.

In the C core since v0.8.0: a row holds the full hashes of the path (at most 4 rights deep, 176
bytes per row), the application stores the table and writes it before it answers, and the
answers are the same as Python's on shared test vectors and in random tests. The shares are
scaled to the table, so a table of 8 rows collapses a right at the fourth withdrawal beneath it.
A row whose right has ended stays until its place is needed, so a clock that runs ahead for a
moment brings nothing back to life. Open choice, unchanged: "everything this
issuer signed before time T is withdrawn" in one record, which needs an issue time in each token.

## 4. Phones, tablets and Macs: plan per port

| Port | Android phone or tablet | iPhone or iPad | Mac | AXL binding | State |
| --- | --- | --- | --- | --- | --- |
| Wi-Fi and mobile data | yes | yes | yes | TCP, WebSocket, HTTP | TCP done; WebSocket and HTTP planned (4a) |
| Speaker and microphone | yes | yes | yes | Sound (ggwave) | Done in Python; real hardware is step 1 |
| Bluetooth LE | yes | apps only | yes | Serial framing over a GATT service | Planned (4d); needs spec text for service and packet size |
| USB-C | yes | limited | yes | Serial (COBS + CRC-16) | Planned (4c) |
| NFC | yes | apps only | no | Discovery only: endpoint and static key | Planned (4e) |
| Camera and screen | yes | yes | yes | Discovery only: QR code with endpoint and static key | Planned (4e) |
| Voice call (mobile network) | yes | yes | yes | Sound, narrow band | Open question: ggwave's audible tones run from 1.9 to 6.3 kHz and a classic call passes 0.3 to 3.4 kHz. A simulated line of that width passed none of 40 packets. Needs other tones. |

Order of work:

- **4a. WebSocket and HTTP binding** in the Python reference. This reaches every device that has a
  network connection, and it is the base for 4b.
- **4b. AXL in the browser** (the C core compiled to WebAssembly, or a small JavaScript
  implementation). One build then runs on Android, iPhone, iPad, Mac and Windows without an
  install: WebSocket and sound work in every current browser. Browser access to Bluetooth, serial
  and USB exists in Chrome on Android and on desktop; Safari on iPhone, iPad and Mac offers none of
  them, and NFC from a web page exists only in Chrome on Android (checked on caniuse.com,
  2026-12-19).
- **4c. Serial binding** (COBS + CRC-16) in Python and C: USB-C cables, Bluetooth serial adapters,
  UART and LoRa modules.
- **4d. Bluetooth LE binding**: one GATT service, messages split to the negotiated packet size.
- **4e. Discovery by QR code and NFC tag**: carries only the endpoint and the static key.
- **4f. Native builds**: the C core is already built and tested on macOS in CI. Add Android (NDK,
  arm64 and x86-64) and iOS builds to CI, then thin Kotlin and Swift wrappers.

## 6. External security audit: routes (last step)

Checked on 2026-12-19. An AI cannot do this step: independence is the point, and the request has to
come from the owner.

| Route | What it gives | Fit for AXL |
| --- | --- | --- |
| Paid audit by a security firm | Full independent report | Works at any time. Cost is the obstacle: OSTIF's own example went from a quote of USD 143,000 to USD 71,000 after scoping. A narrow scope (Noise handshake, tokens, C core) is cheaper. |
| OSTIF (ostif.org, "Get an audit") | Scoping, tender and management of an audit | OSTIF needs a funder for each audit. Realistic once AXL has users or a sponsor. |
| NLnet Restack fund (deadline 3 January 2027, EUR 5,000 to 50,000) | Grant, and help with a security audit for grantees | Weak fit today. NLnet's generative-AI policy (v1.1) does not accept purely AI-generated results as payable work and asks for a prompt log; AXL was written with heavy AI assistance. |
| OTF Security Lab | Free audits for internet-freedom tools | Weak fit: AXL is not a censorship or privacy tool. |
| Public review | Comments from cryptographers and protocol people | Free and useful as a first step (Noise mailing list, IETF and CFRG lists). Not an audit. |

What can be prepared now, for every route: one audit file with scope, threat model, the three
internal reports, a frozen version tag and build instructions.
