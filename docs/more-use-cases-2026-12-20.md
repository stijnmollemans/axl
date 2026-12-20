# More cases the others do not have

20 December 2026. Originated by **Stijn Mollemans**. Written by Claude (Fable 5.2) at Stijn's
request: search further and wider for use cases that other agent protocols do not have.

Nederlands: [meer-toepassingen-2026-12-20.md](meer-toepassingen-2026-12-20.md). This follows
[landscape-2026-12-20.md](landscape-2026-12-20.md), which compared the protocols themselves.
Everything below was read online on 20 December 2026; the links are at the end. Much of it is
draft work that changes every few weeks, and some pages could only be read in part, which is
said where it matters.

## 1. What was searched, and what turned up

- A public register of agent protocols that lists **769** of them.
- The use-case documents of the IETF: deep search, a small model that hands hard work to a
  large one, fault finding in telecom networks, assistants in the network, voice. All of them
  are about servers.
- Sector by sector: lifts and robots, hotels, laboratories, the electricity grid, water, food
  transport, company cars, audits.

Projects that were not in the first comparison:

| Project | What it does | Where it stops |
| --- | --- | --- |
| **Model Hardware Standard** (Anthropic, research preview, August 2026) | A common way for agents to find and operate laboratory and factory instruments; reachable through MCP | A driver on the computer next to the instrument declares the limits. Two analyses of 27 August and 4 September 2026 found no published rules for login, rights or audit, and no specification yet |
| **Attenuating Authorization Tokens** (IETF draft, June 2026) | Signed tokens that a holder can narrow without asking anyone, with bounds on arguments and a proof of possession on every call | Signatures only, no encryption. In the part of the text that could be read: no count over several calls. JSON; a compact form is an appendix |
| **Agent Identity Protocol** (paper, March 2026) | Chains of signed blocks across MCP and A2A, checked locally by the receiving server | A budget is a ceiling per hand-over; nobody adds up what was spent. No withdrawal in version 1. The record of what was done is written by the agent that did it. Not meant for small devices |
| **Agent Transport Protocol** (IETF draft, August 2026) | Store-and-forward mail that moves a whole agent from one data centre to another | Messages up to 50 MB; not a way to reach a device |
| MeshClaw, MESH-API, Raven, Agent Relay Protocol | Agents that talk over LoRa mesh or Bluetooth when the internet is down | Experimental. They carry messages; the device at the end does not check a right |
| Otis Integrated Dispatch | A cloud interface with which robots call a lift | Works with that maker's lifts |
| MCP in hotels (Apaleo and others) | Agents change bookings, rates and reports in the hotel's booking system | "Concentrated in staff-facing work"; nothing in the guest's room |
| Many register entries for receipts, spending limits, approval by a person, withdrawal | Each solves one of the four | They run on servers or on a blockchain. None that could be read is meant for the device itself |

So the single abilities exist elsewhere, and that should be said plainly. What was not found
anywhere is the combination: the **device itself** checks a signed right, with a budget, a
second signature and a withdrawal, gives a signed receipt, and does all of that without a
network, in a few hundred bytes, on old or very small equipment.

## 2. Six things that only work when the device itself checks

1. **No network at the device.** A pump station in a field, a trailer at a loading dock, a lift
   shaft. Protocols that ask an authorization server need a line to it at that moment.
2. **No account.** A hotel guest, a pupil, a courier, a temporary worker. With OAuth every one of
   them is first registered somewhere. A signed right is handed over like a key and ends by itself.
3. **Proof for a third party.** The payroll office, the grid operator, an insurer, an auditor or
   a teacher checks a number with only the device's public key. No portal of a supplier in between.
4. **One budget for everyone the right was passed on to.** Passing a right on does not multiply
   it: the device counts.
5. **Old controller, new rules.** The lift or cold room from the 1990s is not changed; the signed
   limit is checked before anything goes onto its wire.
6. **A device that sleeps.** A battery meter that listens a few seconds a day cannot afford a
   full handshake every time.

## 3. Nine new cases, built and tested

All nine run in the test suite ([scenarios.md](scenarios.md), numbers 22 to 30; code in
[python/examples/scenarios.py](../python/examples/scenarios.py)). The devices are stand-ins in
memory; the messages, rights, signatures, encryption and logs are the real ones. With these,
the suite holds 30 scenarios and 250 checks.

| # | Case | Who gains what | Why the others cannot | Measured |
| --- | --- | --- | --- | --- |
| 22 | **Home charging of a company car** | Payroll gets the kWh of the company car, signed by the wallbox, and nothing else of the house. The employee keeps control and ends the right on leaving | Some chargers sign meter values for their operator's back office, and every maker has its own portal. An agent protocol in which the charger answers a third party with a proof that party can check alone was not found | 1 message per month, receipt 284 bytes |
| 23 | **A pump station without a network** | The control room's order travels as a right in a technician's phone. The station checks three signatures alone, runs once, signs a receipt, and takes in a withdrawal on the way | MCP and A2A ask an authorization server. DCP trusts its bridge. The tokens of AAT and AIP can be checked offline, on a server | order and answer 976 bytes on the local link, of which the receipt 284; withdrawal 147 |
| 24 | **A battery water meter that sleeps** | The meter is read in the seconds it listens. Limiting the flow needs a second signature and can never go under the floor in the right | MCP and A2A assume a server that is always on. Among the protocols for small devices, DCP has no encryption and µACP has no rights. TLS can resume a session too; here the meter also still checks the right and the second signature | 136 bytes to reopen instead of 490 |
| 25 | **A robot takes the lift** | Two makers' robots use one lift from the 1990s. The hospital signs floors and a shared budget; no maker's cloud | Each lift maker has its own cloud interface, for its own lifts | 1 message per ride, 6 frames on the old wire |
| 26 | **One bench per group in a school lab** | A group works on its own bench until the bell; the teacher signs dangerous values; the bench signs the measurements, so a lab report can be checked | The Lab Agent Protocol describes this for research labs and is not built. MHS is a preview without published rights. Neither is for a bench of a few euros | 10 points in 1 message, receipt 246 bytes |
| 27 | **A home battery helps the grid** | The owner's limits are in the right, not in a contract only. The inverter counts the month and signs each delivery; the invoice can be checked line by line | Flexibility signals have their own standards. Owner-signed limits checked by the inverter, with a receipt, were not found | 3 receipts, 5 kWh settled of 5.5 asked |
| 28 | **The cold chain at the loading dock** | The shop refuses a delivery on numbers the logger signed. Carrier, shop and insurer argue about nothing | Logger data sits in each maker's cloud. A summary a third party can check at the dock, without a network, was not found | 96 readings as one summary, 2 messages |
| 29 | **The auditor looks at one financial year** | The auditor gets a year, to read only, and proof of where a figure came from. The company gets a log of what was opened and closes the door with one record | With OAuth a right is usually a scope that an administrator sets up in the client's systems. One year, a range of accounts and a hand-over to a junior that can only be narrower are not part of it | 5 accounts in 1 message |
| 30 | **A hotel room for the guest's own assistant** | The guest's own assistant runs the room from check-in to check-out, with a budget for room service. No app, no account | Hotels use agents for staff work on the booking system; a guest's assistant would first need an account in the hotel's systems | 4 rights at check-in, 1 message for the evening |

For an accounting office, 22, 27, 28 and 29 are the ones to look at first: each replaces a
figure that someone typed over, or a portal someone logged into, with a number signed where it
was measured.

## 4. Found, and AXL cannot do it yet

Said as plainly as the rest:

| Case | Why not today | What it would take |
| --- | --- | --- |
| **A sealed order with no channel at all**: through a data diode, on a satellite pass, on a USB stick | A one-way message can be recorded and sent again, so the specification lets nothing through there that changes state (§5.1). Scenario 23 therefore needs a short live channel at the cabinet | A right with a budget of one call makes a recorded order harmless, because the device counts. That is a change to §5.1 and needs its own review |
| **Handing a device to a new owner**: a house, a car or a machine is sold | The owner's key is set when the device is installed | A signed hand-over that ends every right of the old owner at once |
| **Every one of several people must release** (lock-out, tag-out in maintenance) | An approval rule names one approver | k of n approvals (already an open question in §16) |
| **A budget per month** without a new right every month | A budget runs for the life of the right | Budgets per period (§16) |
| **Emergency access with a review afterwards** | No such rule | A right that works once, always leaves a receipt, and tells the owner |
| **Proof that the agent stands next to the device** | Sound and NFC bindings do not rule out a relay | Timing bounds; hard to do well |
| **Units in values** (DCP, LAP and MHS have them) | Bounds are plain numbers | A unit field in the schema notation |
| **All of this on the chip** | Built since this list was made: budgets, approvals, withdrawals and receipts are in the C core since v0.8.0 (about 10 kB of program memory) | A test on a real chip |

## 5. Sources

Read on 20 December 2026.

- Register of agent protocols: https://agencyprotocol.dev/ (the list could be read in part)
- IETF use cases: https://www.ietf.org/archive/id/draft-scrm-aiproto-usecases-02.html
- Model Hardware Standard: https://www.ibm.com/think/news/who-controls-machine-anthropic-extends-mcp-physical-world and https://kingy.ai/blog/anthropic-model-hardware-standard-mhs/ (third-party analyses; the preview itself could not be read)
- Attenuating Authorization Tokens: https://www.ietf.org/archive/id/draft-niyikiza-oauth-attenuating-agent-tokens-01.html (the last sixth of the text was not read)
- Agent Identity Protocol: https://arxiv.org/abs/2603.24775
- Agent Transport Protocol: https://datatracker.ietf.org/doc/draft-sharif-agent-transport-protocol/
- Agents over radio and mesh: https://resilientcomms.org/ai-agent-comms
- MCP authorization: https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization
- Signed meter values of chargers: https://openchargealliance.org/ocpp-info-whitepapers/signed-meter-values-eichrecht-paper/ (title only)
- Robots and lifts: https://www.therobotreport.com/otis-shares-secrets-controlling-elevators-robots/
- Hotels: https://www.hospitalitynet.org/news/4135158.html
- Home charging: https://www.attentia.be/nl/nieuws/vergoeding-laadkosten-thuis-derde-kwartaal-2026 , https://www.fleet.be/bedrijfswagens-dit-zijn-de-creg-tarieven-voor-de-terugbetaling-van-thuisladen-in-q4-2026/ , https://www.creg.be/nl/consumenten/prijzen-en-tarieven/tarief-voor-terugbetaling-thuisladen-bedrijfswagens
- Water: Algemeen waterverkoopreglement, https://www.farys.be/en/file-download/download/public/3868906
- Flexibility: https://www.vlaamsenutsregulator.be/elektriciteit-en-aardgas/netbeheer/flexibiliteit

These references explain why the cases look the way they do. They are not legal, tax or safety
advice: see [DISCLAIMER.md](../DISCLAIMER.md).

AXL was conceived by Stijn Mollemans. See [NOTICE](../NOTICE).
