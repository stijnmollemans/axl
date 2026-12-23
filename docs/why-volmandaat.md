# Why Volmandaat: practical use cases and what they gain

Originated by **Stijn Mollemans**. Numbers from [`bench/`](../bench/README.md), reproducible.
Nederlandse versie: [waarom-volmandaat.md](waarom-volmandaat.md). Version française : [pourquoi-volmandaat.md](pourquoi-volmandaat.md).
Choosing between post-quantum and hybrid: [security-modes.md](security-modes.md).

## Volmandaat is an interpreter

People, AIs and machines each need a different form of the same message. Volmandaat gives one message
three exact forms:

| For | Form | Example |
| --- | --- | --- |
| a person | sentence | `Call ledger.book with nr = 2026-0412, amount = 1210.0, vat_rate = 21 (at most once, key 2026-0412) (#7).` |
| an AI | JSON text | `{"v":1,"op":"call","id":7,"to":"ledger.book","args":{"nr":"2026-0412","amount":1210.0,"vat_rate":21},"meta":{"idem":"2026-0412"}}` |
| a machine | 72 bytes of binary, then encrypted | `a6 00 01 01 03 02 07 03 6b 6c 65 64 67 65 72 2e 62 6f 6f 6b …` |

Binary and JSON convert into each other without loss. The sentence is for reading and approving.
A model learns Volmandaat from the [primer](../PRIMER.md) (about 1,300 tokens), and how well differs
per model ([measured](models.md)); a 40 kB chip speaks the binary form; a person reads the sentence.

## Where the gain comes from

![Tokens to book 50 invoices](img/tokens-workflow.svg)

![Time to book 50 invoices](img/time-workflow.svg)

![Tokens to show 20 tools](img/tokens-catalog.svg)

![Bytes for one booking](img/bytes-call.svg)

![Bytes for a handshake](img/bytes-handshake.svg)

![Seconds over sound](img/sound.svg)

## Use cases

### 1. Month-end bookkeeping for retail clients (finance)

An accounting firm receives its retail clients' purchase invoices through Peppol (mandatory for
Belgian B2B invoices since 1 January 2026; near real-time e-reporting is planned from 2028).
An agent must list the invoices, check the VAT rate (0, 6, 12 or 21 %) and the structured
communication, book them and prepare payments.

| | Without Volmandaat | With Volmandaat |
| --- | --- | --- |
| Model work for 50 invoices | 101 tool calls through the model: 28,000–900,000 input tokens, 4–102 turns | one plan: ~2,100 tokens, 2 turns |
| Time (estimate) | 1.5–6 minutes | ~6 seconds |
| Double booking after a timeout | possible | impossible: `meta.idem` per invoice or per run |
| Amount limits | in the agent's prompt | in the signed capability (`amount: [0, 5000]`), checked by the ledger itself |
| Preview before month close | none | `meta.dry` checks rights and arguments of the whole plan |
| Proof for the auditor | logs of the AI host | hash-chained audit log of every step, readable as sentences |

### 2. Cold chain and stock in shops (IoT, administration)

Fridges in a supermarket report temperatures for the food-safety log; shelves report stock. A
chip of a few euros runs the Volmandaat Nano profile (40 kB flash, ~6 kB RAM measured) and sends one-way
encrypted reports (Noise K) with a counter, so a replayed or forged reading is rejected. An agent
reads the log with a capability that can only read, never change, the readings.

### 3. Warehouse robots (robotics)

A planner agent sends pick-and-place jobs to a robot arm. The capability limits zone and speed
(`speed: [0, 0.5]`), so even a confused or manipulated agent cannot move the arm outside them.
A whole pick sequence goes as one plan, can be dry-run first, and the datagram mode keeps working
when Wi-Fi packets are lost or reordered. Every move is encrypted: 150 bytes per command over UDP
instead of about 1 kB for JSON over HTTPS.

### 4. Contract work (legal)

An agent collects clauses from contracts and files them. Text from documents is marked untrusted,
so instructions hidden in a contract are not obeyed. Tool descriptions are hashed and pinned: if a
tool changes its description ("rug pull"), it is blocked until a person approves it again. Filing
uses an idempotency key, so a retry does not create a second record.

### 5. Agent to agent

Two agents that meet over a phone line switch from speech to encrypted data over sound: one sensor
request takes 2.4 seconds instead of 5.4, and both identities are proven. Agents that already
speak MCP or A2A reach Volmandaat devices through the bridges.

### 6. Beyond the office: home, farm, care, factory, logistics, IT

The same building blocks carry over to other sectors. Each of these runs end to end in the test
suite, with simulated backends ([scenarios.md](scenarios.md)):

- **Home (Home Assistant)**: the evening routine in one message; heating limits in the signed
  right; the agent cannot reach or even see the locks; a tool that changes after an update is
  blocked until the owner approves it.
- **Agriculture**: an encrypted soil reading is 51 bytes and fits the smallest LoRaWAN frame;
  the valve refuses more minutes of water than the signed limit.
- **Care**: a night round over 24 rooms returns only the alerts; a medicine drawer opens once,
  with a right the nurse passes on for five minutes.
- **Industry**: a contractor's right is bound to one machine and one maintenance window, and
  every level of delegation can only narrow it.
- **Logistics**: a parcel locker compartment opens exactly once, for one courier, for ten minutes.
- **IT operations**: an agent sees and uses staging only; a plan that touches production fails
  its dry run; a spawned helper gets less than its parent.

### 7. Data that must stay secret for a long time

Annual accounts, contracts or care records must stay secret for years. Whoever records the
traffic today could decrypt it on the day a quantum computer exists. Volmandaat lets you choose per
connection: classic, hybrid (X25519 and ML-KEM-768 together) or post-quantum (ML-KEM-1024 and
ML-DSA-87). Opening a channel costs 468 bytes in classic, 2,756 in hybrid and 24,264 in
post-quantum; after that, messages are the same size, and the same pair reopens its channel later
in 128 bytes in every mode. Small and old devices stay on classic, if needed with a pre-shared key
or behind a gateway with a separate classic door; the C core for chips speaks hybrid too. How to
choose: [security-modes.md](security-modes.md).

![Bytes to open a channel in each security mode](img/bytes-security.svg)

### 8. Certainty around one action

Four cases come back in every office and workshop, and a comparison with the other protocols
([landscape-2026-12-20.md](landscape-2026-12-20.md)) showed that almost none of them solves these
on the device itself. Volmandaat does, in the Python reference since 0.7 and on small chips (the C core)
since 0.8, where it costs about 13 kB of program memory:

- **A budget over many calls**: at most 500 euro a day in a right for a year, at most 200 ml on this order. The device
  counts, also after a restart, and helpers share the same budget.
- **A second signature**: above a threshold a second person signs one exact action. The signature
  (247 bytes) fits nothing else and works once.
- **Withdrawing a right**: a stolen laptop is stopped with one signed message of 147 bytes, with
  everything that was passed on from its right.
- **A receipt**: the service signs what was done, the answer and the time (284 bytes). A client or
  an auditor checks it later with only the public key of the service.

How to use them, and what they do not do: [certainty.md](certainty.md).

## What Volmandaat is not

- Not a replacement for MCP or A2A: it bridges to them and adds a secure, compact layer.
- Not a way for models to exchange raw thoughts: models share no vector space; Volmandaat stays readable.
- Not audited by a third party: internal, AI-assisted audits were done
  ([reports](audits/)), no independent external audit. Experimental, not for safety-critical use.
