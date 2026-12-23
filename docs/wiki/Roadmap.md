# Roadmap

Last reviewed on 2026-12-20; version 1.0 done on 2026-12-22. Every open item was checked against the code, the spec and outside
sources on that day; the result is in the column "Still needed?".

## Done

| Step | Version | More |
| --- | --- | --- |
| Spec, primer, Python reference, security review | v0.1 | SPEC.md |
| MCP bridge | v0.2 | docs/mcp-bridge.md |
| C core for chips, Fortran binding, assembly hot paths, A2A bridge | v0.4 | c/README.md, docs/a2a-bridge.md |
| Security modes chosen by the user: classic, hybrid, post-quantum | v0.5 | docs/security-modes.md |
| Sound binding on ggwave and a Gibberlink translator, in Python; tested on audio in memory | v0.6 | docs/sound.md |
| Hybrid in the C core, a pre-shared key, reopening a channel in 128 bytes, a separate classic door; hybrid in C tested under emulation | v0.6 | SPEC §5.5 and §5.8 |
| Withdrawing a right, a second signature, budgets and signed receipts, in Python | v0.7 | docs/certainty.md |
| The same on the chip, in the C core; tested against Python and under emulation | v0.8 | c/README.md |
| The person as a party: a screen to decide on, deputies, a budget of questions; strict text form; what is fixed from 1.0 on | v1.0 | docs/person.md, SPEC §7.2 and §10 |

## Open, in planned order

The classic mode stays available in every step, for small, old or otherwise incompatible devices.
The external audit comes last, so that it looks at the finished design.

| # | Step | Status | Still needed? | Next action |
| --- | --- | --- | --- | --- |
| 1 | Sound: real hardware | Planned | Yes. The sound binding has only been tested with audio passed in memory. | Test through real loudspeakers and microphones, test against a running Gibberlink agent, a C example for ESP32 and RP2040. Needs hardware from the owner. |
| 2 | Hybrid protection in the C core | Done (v0.6.0) | Built. | Test on a real ESP32 and RP2040 (needs hardware from the owner). |
| 3 | Certainty in the C core | Done (v0.8.0) | Built. A chip takes chains of at most 4 rights and counts whole numbers only. | Test on a real ESP32 and RP2040 with real flash (needs hardware from the owner). Budgets per period and approval by several people were added before 1.0 final. |
| 4 | Phones, tablets and Macs: every usable port | Planned, plan below | Yes. Today TCP and sound are implemented, and the text form over HTTP for a browser on the same computer (SPEC §7.1, docs/office.md); the encrypted channel over a WebSocket is built in Python (SPEC §7.3, docs/websocket.md). The HTTP `POST` binding, serial and Bluetooth are in the spec only. | Volmandaat in the browser, then serial and Bluetooth LE. The `POST` binding when somebody needs it. |
| 5 | Smaller hybrid and post-quantum messages | First round done (v0.6.0) | Every contact after the first costs 128 bytes. The first contact keeps its size: almost all of it is keys and signatures of fixed size. | Open: tickets that survive a restart, reopening over datagram links and sound, and the same for the new ports of step 4. |
| 6 | Version 1.0 | Done (v1.0.0) | Built. The format is fixed (SPEC §10); the decision screen is still experimental and nobody has used it at real work yet. | People use it and say what is missing. Later: a screen on a telephone. |
| 7 | External security audit | Planned, last | Yes. The internal AI-assisted audits are not independent. | Prepare the audit file (scope, threat model, frozen version). The owner picks the route and sends the request. |

Found in the comparison of 2026-12-20 and not planned in a step yet: one trace id and one cancel
through every hop and through the bridges, payloads larger than one message, undoing the finished
steps of a plan that fails halfway, units in argument types, an attack study with language models
in the loop (as the DCP paper did).

Also open, from SPEC §16: Nano limits on real ESP32 and RP2040 hardware, A2A streaming and push
notifications, plans with conditions, IANA tag for untrusted text, post-quantum in the C core beyond
hybrid (ML-KEM-1024 and ML-DSA-87 need a Core-class device).

## 4. Phones, tablets and Macs: plan per port

| Port | Android phone or tablet | iPhone or iPad | Mac | Volmandaat binding | State |
| --- | --- | --- | --- | --- | --- |
| Wi-Fi and mobile data | yes | yes | yes | TCP, WebSocket, HTTP | TCP done; a local desk for the browser done (§7.1); encrypted WebSocket done in Python (§7.3); HTTP `POST` planned (4a) |
| Speaker and microphone | yes | yes | yes | Sound (ggwave) | Done in Python; real hardware is step 1 |
| Bluetooth LE | yes | apps only | yes | Serial framing over a GATT service | Planned (4d); needs spec text for service and packet size |
| USB-C | yes | limited | yes | Serial (COBS + CRC-16) | Planned (4c) |
| NFC | yes | apps only | no | Discovery only: endpoint and static key | Planned (4e) |
| Camera and screen | yes | yes | yes | Discovery only: QR code with endpoint and static key | Planned (4e) |
| Voice call (mobile network) | yes | yes | yes | Sound, narrow band | Open question: ggwave's audible tones run from 1.9 to 6.3 kHz and a classic call passes 0.3 to 3.4 kHz. A simulated line of that width passed none of 40 packets. Needs other tones. |

Order of work:

- **4a. WebSocket and HTTP binding** in the Python reference. The WebSocket is done (SPEC §7.3) and is
  the base for 4b; the `POST` binding is open.
- **4b. Volmandaat in the browser** (the C core compiled to WebAssembly, or a small JavaScript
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

| Route | What it gives | Fit for Volmandaat |
| --- | --- | --- |
| Paid audit by a security firm | Full independent report | Works at any time. Cost is the obstacle: OSTIF's own example went from a quote of USD 143,000 to USD 71,000 after scoping. A narrow scope (Noise handshake, tokens, C core) is cheaper. |
| OSTIF (ostif.org, "Get an audit") | Scoping, tender and management of an audit | OSTIF needs a funder for each audit. Realistic once Volmandaat has users or a sponsor. |
| NLnet Restack fund (deadline 3 January 2027, EUR 5,000 to 50,000) | Grant, and help with a security audit for grantees | Weak fit today. NLnet's generative-AI policy (v1.1) does not accept purely AI-generated results as payable work and asks for a prompt log; Volmandaat was written with heavy AI assistance. |
| OTF Security Lab | Free audits for internet-freedom tools | Weak fit: Volmandaat is not a censorship or privacy tool. |
| Public review | Comments from cryptographers and protocol people | Free and useful as a first step (Noise mailing list, IETF and CFRG lists). Not an audit. |

What can be prepared now, for every route: one audit file with scope, threat model, the three
internal reports, a frozen version tag and build instructions.
