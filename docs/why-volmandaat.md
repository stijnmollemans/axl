# Why Volmandaat: examples and measurements

Nederlands: [waarom-volmandaat.md](waarom-volmandaat.md). Français : [pourquoi-volmandaat.md](pourquoi-volmandaat.md).
The numbers come from [`bench/`](../bench/README.md), where you can run them again yourself.

## One message, three forms

A person, an AI and a machine each read a message in their own way. Volmandaat has a form for each:

| For | Form | Example |
| --- | --- | --- |
| a person | sentence | `Call ledger.book with nr = 2026-0412, amount = 1210.0, vat_rate = 21 (at most once, key 2026-0412) (#7).` |
| an AI | JSON text | `{"v":1,"op":"call","id":7,"to":"ledger.book","args":{"nr":"2026-0412","amount":1210.0,"vat_rate":21},"meta":{"idem":"2026-0412"}}` |
| a machine | 72 bytes of binary, then encrypted | `a6 00 01 01 03 02 07 03 6b 6c 65 64 67 65 72 2e 62 6f 6f 6b …` |

You can convert between binary and JSON without losing anything. The sentence is there for you to read
before you approve something. A model learns the JSON form from the [primer](../PRIMER.md), about 1,300
tokens. Some models do that much better than others, see [what we measured](models.md). A chip of 40 kB
uses the binary form.

## What we measured

| Measure | MCP-style | Volmandaat | Difference |
| --- | --- | --- | --- |
| Tokens the AI reads to book 50 invoices (best case for MCP) | 28,420 | 2,069 | −93 % |
| The same with one tool call per turn | 902,022 | 2,069 | −99.8 % |
| Time for that task (estimate) | 85 s (358 s) | 6 s | ~15× (~60×) faster |
| Tokens to show 20 bookkeeping tools | 1,430 | 649 (178 with a limited right) | −55 % (−88 %) |
| Bytes for one booking, encrypted | 1,116 | 180 | −84 % |
| Bytes to open a secure channel | 4,268, 2 round trips | 444, 1 round trip | −90 % |
| One sensor request over sound | 5.4 s | 2.4 s | −56 % |

Most of the gain comes from plans. The assistant sends the whole routine in one message, the server checks
every step and only the summary comes back. The model does not have to read everything in between. The binary
form makes messages smaller on the network, but it saves the model nothing, because a model never sees it.
More about that in the [re-evaluation](re-evaluation-2026-12-19.md).

![Tokens to book 50 invoices](img/tokens-workflow.svg)

![Time to book 50 invoices](img/time-workflow.svg)

![Tokens to show 20 tools](img/tokens-catalog.svg)

![Bytes for one booking](img/bytes-call.svg)

![Bytes for a handshake](img/bytes-handshake.svg)

![Seconds over sound](img/sound.svg)

## Where you can use it

In all these examples the bank, the ledger and the devices are simulated. The [scenarios](scenarios.md) show
what we tested.

### 1. Closing the month for shops

An accounting firm receives its clients' purchase invoices through Peppol. E-invoices between Belgian
VAT-registered businesses have been mandatory since 1 January 2026, and e-reporting is planned from 2028. An
assistant lists the invoices, checks the VAT rate (0, 6, 12 or 21 %) and the structured communication, books
them and prepares the payments.

| | Without Volmandaat | With Volmandaat |
| --- | --- | --- |
| Work for the model with 50 invoices | 101 tool calls, 28,000 to 900,000 tokens, 4 to 102 turns | one plan, about 2,100 tokens, 2 turns |
| Time (estimate) | 1.5 to 6 minutes | about 6 seconds |
| The connection drops and the assistant tries again | an invoice can be booked twice | the ledger recognises the key (`meta.idem`) and books it once |
| Limits on amounts | in the assistant's prompt | in the signed right (`amount: [0, 5000]`), and the ledger checks them |
| Checking before the month is closed | nothing | a trial run (`meta.dry`) checks the rights and arguments of the whole plan |
| Proof for the auditor | the logs of the AI program | a log of every step that you can read as sentences, where later changes show |

### 2. Fridges and shelves in a shop

The fridges in a supermarket report their temperature for the food safety log, and the shelves report their
stock. A chip of a few euros can do that with the Nano profile (we measured 40 kB of flash and about 6 kB of
RAM). Each report is encrypted and carries a counter, so a repeated or forged reading is refused. The assistant
gets a right to read the log and cannot change it.

### 3. Robots in a warehouse

An assistant sends pick-and-place jobs to a robot arm. The right limits the zone and the speed
(`speed: [0, 0.5]`), and the arm refuses anything outside them. The whole series goes in one plan, and you can
do a trial run first. It also works when Wi-Fi packets get lost or arrive in the wrong order. A command is
150 bytes over UDP. As JSON over HTTPS it is about 1 kB.

### 4. Contracts

An assistant collects clauses from contracts and files them. The text of a contract is marked as coming from
outside, and the assistant is told not to obey orders in it. If a tool suddenly gets another description, it is
blocked until a person approves it again. When filing is tried again, no second copy appears.

### 5. Two assistants on the phone

Two assistants that meet on a phone line switch from speech to encrypted data over sound. A sensor request
then takes 2.4 seconds instead of 5.4, and both prove who they are. We tested this with audio in memory.
Assistants that speak MCP or A2A reach Volmandaat devices through the bridges.

### 6. At home, on the farm, in care, in a factory

- **Home (Home Assistant).** The evening routine goes in one message. You sign how high the heating may go.
  The assistant cannot use the locks and does not even see them.
- **Farm.** An encrypted soil reading is 51 bytes and fits the smallest LoRaWAN frame. The valve refuses more
  minutes of water than you signed.
- **Care.** A night round of 24 rooms only returns the alerts. A medicine drawer opens once, with a right that
  the nurse passes on for five minutes.
- **Factory.** A maintenance firm gets a right for one machine during one maintenance window. Whoever passes
  that right on can only make it smaller.
- **Parcels.** A locker opens once, for one courier, during ten minutes.
- **IT.** An assistant only sees and uses staging. A plan that touches production fails in the trial run.

### 7. Data that has to stay secret for years

Annual accounts, contracts and care records have to stay secret for years. Someone who records the traffic
today may be able to decrypt it later with a quantum computer. That is why you can choose per connection:

| Mode | Key exchange | Opening a channel |
| --- | --- | --- |
| classic | X25519 | 468 bytes |
| hybrid | X25519 and ML-KEM-768 together | 2,756 bytes |
| post-quantum | ML-KEM-1024, with ML-DSA-87 for identities | 24,264 bytes |

After that the messages are the same size in every mode, and the same two parties reopen the channel later
with 128 bytes. The C core for chips does classic and hybrid. Small and old devices stay on classic, if needed
with a shared key or behind a gateway with a separate entrance. How to choose: [security modes](security-modes.md).

![Bytes to open a channel in each security mode](img/bytes-security.svg)

### 8. Budgets, second signatures, withdrawal and receipts

We [compared](landscape-2026-12-20.md) the other protocols, and almost none of them does these four on the
device itself. Volmandaat does them in Python and on small chips, where they take about 13 kB of program memory.

- **A budget.** At most 500 euro a day, for example, or at most 200 ml on this order. The device counts, also
  after a restart, and assistants that help each other share the same budget.
- **A second signature.** Above your limit a second person signs one action. That signature is 247 bytes, works
  once and does not fit any other action.
- **Withdrawing a right.** One signed message of 147 bytes stops a stolen laptop, and everything that was
  passed on from its right.
- **A receipt.** The device signs what it did, the answer and the time, in 284 bytes. A client or an auditor can
  check it later with the device's public key.

How to use them and what they do not do: [certainty.md](certainty.md).

## What Volmandaat does not do

- It does not replace MCP or A2A. It connects to them through bridges.
- Models cannot exchange raw "thoughts" with it. Messages stay readable.
- There has been no independent audit. We reviewed it ourselves, with the help of AI ([reports](audits/)). It is
  experimental, so do not use it where a mistake can put people in danger.
