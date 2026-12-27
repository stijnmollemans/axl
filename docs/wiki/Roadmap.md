# Roadmap

Version 1.0 was released in December 2026. We checked every open item against the code, the spec and outside sources
on 20 December 2026. The column "Still needed?" says what came out.

## Done

| Step | Version | More |
| --- | --- | --- |
| Spec, primer, Python reference, security review | v0.1 | SPEC.md |
| MCP bridge | v0.2 | docs/mcp-bridge.md |
| C core for chips, Fortran binding, assembly hot paths, A2A bridge | v0.4 | c/README.md, docs/a2a-bridge.md |
| Security modes chosen by the user: classic, hybrid, post-quantum | v0.5 | docs/security-modes.md |
| Sound binding on ggwave and a Gibberlink translator, in Python, tested with audio in memory | v0.6 | docs/sound.md |
| Hybrid in the C core, a pre-shared key, reopening a channel in 128 bytes, a separate entrance for classic devices. Hybrid in C was tested under emulation | v0.6 | SPEC §5.5 and §5.8 |
| Withdrawing a right, a second signature, budgets and signed receipts, in Python | v0.7 | docs/certainty.md |
| The same on the chip, in the C core, tested against Python and under emulation | v0.8 | c/README.md |
| A page where a person answers questions, deputies, a limit on the number of questions, a strict text form, and a list of what no longer changes from 1.0 on | v1.0 | docs/person.md, SPEC §7.2 and §10 |

## Open, in planned order

The classic mode stays, for small and old devices. The external audit comes last, so that the auditor sees the
finished design.

| # | Step | Status | Still needed? | Next action |
| --- | --- | --- | --- | --- |
| 1 | Sound: real hardware | Planned | Yes. We only tested it with audio in memory. | Test through real loudspeakers and microphones, test against a running Gibberlink agent, a C example for ESP32 and RP2040. We need the hardware for this. |
| 2 | Hybrid protection in the C core | Done (v0.6.0) | No, it is built. | Test on a real ESP32 and RP2040 (we need the hardware for this). |
| 3 | Budgets, second signatures, withdrawals and receipts in the C core | Done (v0.8.0) | No, it is built. A chip takes chains of at most 4 rights and counts whole numbers only. | Test on a real ESP32 and RP2040 with real flash (we need the hardware for this). Budgets per period and approval by several people were added in 1.0. |
| 4 | Phones, tablets and Macs: every usable port | Planned, plan below | Yes. Today TCP and sound are implemented, and the text form over HTTP for a browser on the same computer (SPEC §7.1, docs/office.md). The encrypted channel over a WebSocket is built in Python (SPEC §7.3, docs/websocket.md). The HTTP `POST` binding, serial and Bluetooth are in the spec only. | Volmandaat in the browser, then serial and Bluetooth LE. The `POST` binding when somebody needs it. |
| 5 | Smaller hybrid and post-quantum messages | First round done (v0.6.0) | Every contact after the first costs 128 bytes. The first contact keeps its size: almost all of it is keys and signatures of fixed size. | Open: tickets that survive a restart, reopening over datagram links and sound, and the same for the new ports of step 4. |
| 6 | Version 1.0 | Done (v1.0.0) | No, it is built. The format no longer changes (SPEC §10). The page with questions is still experimental, and nobody has used it at work yet. | People use it and say what is missing. Later: the questions on a phone. |
| 7 | External security audit | Planned, last | Yes. The internal AI-assisted audits are not independent. | Prepare the audit file (scope, threat model, frozen version). Stijn Mollemans picks the route and sends the request. |

When we compared Volmandaat with other protocols on 20 December 2026, we also found these. They are not
planned in a step yet:

- one trace id and one cancel that go through every hop and through the bridges
- payloads larger than one message
- undoing the finished steps of a plan that fails halfway
- units in argument types
- a study of attacks with language models taking part, as in the DCP paper

Also open, from SPEC §16: Nano limits on real ESP32 and RP2040 hardware, A2A streaming and push
notifications, plans with conditions, IANA tag for untrusted text, and post-quantum in the C core
beyond hybrid (ML-KEM-1024 and ML-DSA-87 need a Core-class device).

## 4. Phones, tablets and Macs: plan per port

| Port | Android phone or tablet | iPhone or iPad | Mac | Volmandaat binding | State |
| --- | --- | --- | --- | --- | --- |
| Wi-Fi and mobile data | yes | yes | yes | TCP, WebSocket, HTTP | TCP, a local page for the browser (§7.1) and the encrypted WebSocket in Python (§7.3) are done. HTTP `POST` is planned (4a) |
| Speaker and microphone | yes | yes | yes | Sound (ggwave) | Done in Python. Real hardware is step 1 |
| Bluetooth LE | yes | apps only | yes | Serial framing over a GATT service | Planned (4d). The spec still has to describe the service and the packet size |
| USB-C | yes | limited | yes | Serial (COBS + CRC-16) | Planned (4c) |
| NFC | yes | apps only | no | Discovery only: endpoint and static key | Planned (4e) |
| Camera and screen | yes | yes | yes | Discovery only: QR code with endpoint and static key | Planned (4e) |
| Voice call (mobile network) | yes | yes | yes | Sound, narrow band | Open question: ggwave's audible tones run from 1.9 to 6.3 kHz and a classic call passes 0.3 to 3.4 kHz. A simulated line of that width passed none of 40 packets. Needs other tones. |

Order of work:

- **4a. WebSocket and HTTP binding** in the Python reference. The WebSocket is done (SPEC §7.3) and 4b
  builds on it. The `POST` binding is open.
- **4b. Volmandaat in the browser** (the C core compiled to WebAssembly, or a small JavaScript
  implementation). One build then runs on Android, iPhone, iPad, Mac and Windows without an
  install: WebSocket and sound work in every current browser. Browser access to Bluetooth, serial
  and USB exists in Chrome on Android and on desktop. Safari on iPhone, iPad and Mac offers none of
  them, and NFC from a web page exists only in Chrome on Android (checked on caniuse.com,
  2026-12-19).
- **4c. Serial binding** (COBS + CRC-16) in Python and C: USB-C cables, Bluetooth serial adapters,
  UART and LoRa modules.
- **4d. Bluetooth LE binding**: one GATT service, messages split to the negotiated packet size.
- **4e. Discovery by QR code and NFC tag**: carries only the endpoint and the static key.
- **4f. Native builds**: the C core is already built and tested on macOS in CI. Add Android (NDK,
  arm64 and x86-64) and iOS builds to CI, then thin Kotlin and Swift wrappers.

## 7. External security audit: routes (last step)

Checked on 19 December 2026. An independent party has to do this step, so an AI cannot, and Stijn Mollemans has to
send the request.

| Route | What it gives | Fit for Volmandaat |
| --- | --- | --- |
| Paid audit by a security firm | Full independent report | Works at any time. Cost is the obstacle: OSTIF's own example went from a quote of USD 143,000 to USD 71,000 after scoping. A narrow scope (Noise handshake, tokens, C core) is cheaper. |
| OSTIF (ostif.org, "Get an audit") | Scoping, tender and management of an audit | OSTIF needs a funder for each audit. Realistic once Volmandaat has users or a sponsor. |
| NLnet Restack fund (deadline 3 January 2027, EUR 5,000 to 50,000) | Grant, and help with a security audit for grantees | Weak fit today. NLnet's generative-AI policy (v1.1) does not accept purely AI-generated results as payable work and asks for a prompt log. Volmandaat was written with a lot of help from AI. |
| OTF Security Lab | Free audits for internet-freedom tools | Weak fit: Volmandaat is not a censorship or privacy tool. |
| Public review | Comments from cryptographers and protocol people | Free and useful as a first step (Noise mailing list, IETF and CFRG lists). Not an audit. |

For every route we can already prepare one audit file, with the scope, the threat model, the internal
reports, a fixed version and build instructions.
