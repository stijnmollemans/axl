# What else exists, what it lacks, and what AXL built because of it

20 December 2026. Originated by **Stijn Mollemans**. Written by Claude (Fable 5.2) at Stijn's
request: search again for projects like AXL, compare their functions, find what is different
and what they miss, and work on the practical use cases they miss.

Nederlands: [landschap-2026-12-20.md](landschap-2026-12-20.md). The first comparison is in
[re-evaluation-2026-12-19.md](re-evaluation-2026-12-19.md); this one adds what was found since.
Everything below was read online on 19 and 20 December 2026; the links are at the end. Several
of these projects are drafts that change every few weeks, so check the source before relying on
a cell of a table.

## 1. Does something like AXL already exist?

Partly, in pieces. Nothing found combines them. The field has grown fast in 2026:

| Project | What it is | Runs on a chip | Encryption | Who checks the rights | Status |
| --- | --- | --- | --- | --- | --- |
| [MCP](https://modelcontextprotocol.io) | Tools and data for one AI host | no | TLS per hop | the server, with OAuth | de facto standard; revision 2026-07-28 is stateless |
| [A2A](https://a2a-protocol.org) | Tasks between agents | no | TLS per hop | the server, with OAuth or API keys | v1.0; ACP merged into it in 2025 |
| **Device Context Protocol (DCP)** | LLM control of microcontrollers: 6-byte header + CBOR, UART / MQTT / BLE | yes: 27.6 kB flash on an ESP32 | none; optional 16-byte HMAC for integrity | the **bridge**; devices do not verify tokens in v0.x | paper of May 2026, MIT code |
| µACP | Agent messages for IoT, 4 verbs, TLV | yes (about 25 kB) | OSCORE / EDHOC | no capabilities | IETF individual draft |
| **Lab Agent Protocol (LAP)** | Agent to laboratory instrument, with safety classes, leases and signed results | no (JSON-RPC over HTTPS) | mTLS or OAuth per hop | the instrument agent; approvals bound to a hash of the parameters | design paper of June 2026, "no implemented status yet" |
| SLIM (AGNTCY, Cisco) | Message layer under A2A and MCP: gRPC, groups | no | MLS end to end, optional | the application | IETF individual draft, Nov 2026 |
| IronMesh | Local agent mesh over LAN and LoRa (Reticulum), offline queue | Raspberry Pi class | X25519 + XSalsa20; relays read the body unless a strict flag is set | capability *discovery*, no capability tokens | alpha, one maintainer, v0.9.5 |
| Pilot Protocol | Peer-to-peer tunnels and NAT traversal for agents | no | X25519 + AES-GCM | not described | AGPL |
| Agent Handshake Protocol (AHP) | A website declares what agents may do there | no | plain HTTP | bearer token; "requesting_agent is self-reported" | draft 0.1 |
| Idempotent mailbox over LoRa | Signed receipts so a lost answer never causes a second pump dose | gateway | signatures, not encryption | signed requests | IETF individual draft, Dec 2026 |
| TRAIL (Cisco) | Signed, Merkle-chained records of agent actions, with witnesses | no | n/a | an edge outside the agent | IETF individual draft, Nov 2026 |
| CoAP agent draft (Ericsson) | An LLM agent drives CoAP devices it discovers | devices: yes | as CoAP | ACE | IETF research-group draft, July 2026 |

Two things changed the picture since the first comparison:

1. **The IETF started a working group, `agentproto`**, with an approved charter. It will
   standardise how a *dialog* between agents is identified, kept alive and resumed over HTTP,
   QUIC and similar transports. Its requirements document (9 December 2026) is the best public
   list of what practice asks for. It says nothing about small devices, and it puts audit data
   out of scope.
2. **DCP is the first published protocol with the same starting point as AXL**: MCP cannot reach
   a microcontroller, so give the device a compact binary language with capabilities, units and
   a dry-run bit. It tested five language models against six kinds of attack. Its own list of
   limits is where AXL differs: no encryption, the device trusts its bridge, tokens are "coarse,
   with no rate limiting or parameter binding", no transactions over several devices.

## 2. What is different in AXL

| | AXL | The others |
| --- | --- | --- |
| One language from server to 8-bit chip | Full, Core, Nano (40 kB) and Pico profiles, same messages | MCP, A2A, LAP, SLIM stop at a server or phone; DCP and µACP start at the chip and need a bridge to reach an agent |
| Always encrypted end to end | Noise, also over a gateway, LoRa and sound; hybrid and post-quantum modes | per hop (TLS), optional (SLIM), or absent (DCP, AHP) |
| The device itself checks the right, offline | signed chain, verified on the chip | an online authorization server, or a bridge in front of the device |
| Opening a channel | 444 bytes, 1 round trip, identity and encryption included; 128 bytes to reopen | measured elsewhere without encryption or login: MCP 2 round trips and about 2.3 kB, A2A 1 round trip and about 0.7 kB (see "The Cost of Saying Hello"; not the same measurement, shown for scale) |
| Fewer tokens for the model | plans: 50 invoices in 2 turns | Anthropic's code execution with MCP reaches the same by running generated code |
| Speaks to old equipment | adapters for Modbus, serial lines, OBD-II | DCP and the CoAP draft assume new firmware |

## 3. What the others miss, as practical cases

Reading the requirements of the IETF group next to the limits the projects state themselves
gives four cases that come up in every office, workshop and ward, and that almost nobody solves
on the device itself:

| Case from practice | Asked for by | State elsewhere | AXL before today |
| --- | --- | --- | --- |
| **"This laptop was stolen, stop its rights now."** Withdrawing a right, and everything that was passed on from it | IETF CMN-8, CMN-9, CMN-10 | MCP and A2A: ask the OAuth server, online, per hop. DCP, µACP, IronMesh: nothing | not possible; a token lived until it expired |
| **"Above 500 euro a second person signs."** Approval of one exact action, usable once | IETF B2-1 to B2-4; the Rosenberg and Jennings draft wants it "with cryptographic assurance" | LAP describes it (not built). A2A does not cover it. In MCP it is left to the host application | only approval of a *tool* before first use |
| **"At most 2,000 euro today, at most 200 ml on this prescription."** A budget over many calls | LAP's lease budget; DCP lists the lack as a limit | not in MCP, A2A, DCP, µACP | only a limit per call |
| **"Prove that you filed it, and when."** A receipt a third party can check | the LoRa mailbox draft, TRAIL, LAP's signed results | TRAIL is the most complete design, for servers. Nothing for small devices | a hash-chained log on the device, nothing to take along |

## 4. What was built: AXL 0.7

All four are in the Python reference, in the specification (§5.9 to §5.12), in 55 new tests and
in four new tested scenarios ([scenarios.md](scenarios.md), numbers 18 to 21). Explained for
users in [certainty.md](certainty.md).

Update, AXL 0.8 (same day): the C core for small chips now does all four on the chip itself, for
about 10 kB of program memory ([c/README.md](../c/README.md), reviewed in
[audits/2026-12-20-c-guard-audit.md](audits/2026-12-20-c-guard-audit.md)).

- **Withdrawal** (§5.11): one signed record of 147 bytes. Anyone may deliver it, so it reaches
  a device its signer cannot reach. Everything delegated from the withdrawn right stops with
  it, also a stored answer and a remembered chain. Survives a restart.
- **Approval** (§5.10): the owner writes in the right itself who must co-sign and above which
  amount. The approval names one exact call, one agent, one device, and works once.
- **Budget** (§5.9): written in the right, counted by the device. Passing the right on does not
  multiply it.
- **Receipt** (§5.12): signed by the device, 284 bytes, checkable offline with only the device's
  public key. A retry after a lost answer brings the same receipt.

An independent reviewer run went through the new code before publication and confirmed 11
findings, two of them high (any holder could fill the device's tables). All were fixed, each with
a test: [audits/2026-12-20-certainty-audit.md](audits/2026-12-20-certainty-audit.md). It is an
internal, AI-assisted review, not an external audit.

## 5. Where the others are ahead, honestly

| They have | AXL today |
| --- | --- |
| An ecosystem: thousands of MCP servers, A2A in products, an IETF working group | bridges to MCP and A2A, no adoption of its own |
| One dialog id and one cancel through every hop (IETF B3-3, B3-4, B5-3) | a trace id in `meta`, not carried through the bridges |
| Real-time audio and video, large files (IETF A1-4, A1-8) | at most 65 kB per message; streaming is specified, not built |
| Units in the type of a value (DCP, LAP) | bounds without units |
| Transparency logs with witnesses (TRAIL) | a hash-chained log per device; a receipt pins one entry |
| Mesh routing and NAT traversal (IronMesh, Pilot) | point to point, through gateways |
| Tested against several language models under attack (DCP: 675 calls, 5 models) | tested scenarios, no model-in-the-loop attack study |
| Budgets, approvals and withdrawals on the chip | built in the C core since 0.8, measured under an emulator; not yet run on a real chip |
| External review | internal AI-assisted audits only |

These are in the specification's open questions (§16) and in the [roadmap](wiki/Roadmap.md).

## Sources

Read on 19 and 20 December 2026.

- Device Context Protocol: https://arxiv.org/abs/2605.26159
- Lab Agent Protocol: https://arxiv.org/abs/2606.03755
- µACP: https://datatracker.ietf.org/doc/html/draft-mallick-muacp-03
- SLIM: https://datatracker.ietf.org/doc/draft-mpsb-agntcy-slim/
- IronMesh: https://pypi.org/project/ironmesh/
- Pilot Protocol: https://pilotprotocol.network/blog/encrypted-data-exchange-for-decentralized-ai-systems
- Agent Handshake Protocol: https://agenthandshake.dev/whitepaper/AHP-WHITEPAPER-0.1/
- IETF working group agentproto: https://datatracker.ietf.org/wg/agentproto/about/
- Agentic AI Use Cases and Requirements: https://datatracker.ietf.org/doc/draft-ietf-agentproto-usecases-requirements/
- Framework, use cases and requirements (Rosenberg, Jennings): https://datatracker.ietf.org/doc/draft-rosenberg-agentproto-usecases/
- Idempotent mailbox receipts over LoRa: https://datatracker.ietf.org/doc/draft-kintzele-agentproto-lora-idempotent-mailbox/
- TRAIL: https://datatracker.ietf.org/doc/draft-nassar-agentproto-trail/
- Agentic AI Operation of Constrained RESTful Environments: https://datatracker.ietf.org/doc/draft-jimenez-t2trg-iot-agent/
- The Cost of Saying Hello: https://arxiv.org/abs/2610.30151
- Agentic IoT survey: https://arxiv.org/abs/2607.04219
- Embedded agent systems at the edge: https://arxiv.org/abs/2606.02862
