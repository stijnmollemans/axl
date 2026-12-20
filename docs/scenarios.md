# Tested scenarios

Twenty-one cases from daily practice, run end to end against the Python reference implementation.
They are part of the test suite (`python/tests/test_scenarios.py`), so they run on every change
on Linux, Windows and macOS, on x86-64 and ARM.

    cd python && PYTHONPATH=. python examples/scenarios.py

What is real and what is simulated: the bank, the ledger, the label gateway, the chargers, the
robot, the house, the valve, the ward, the presses, the locker, the servers, the cold-room
controller, the scale, the twenty cars, the 8-bit chip, the payment service, the ledger, the filing service and the dosing pump are small in-memory stand-ins. The AXL messages (through their binary form), the signed
capabilities, the Noise encryption in the robot and field scenarios, the MCP gateway in the home scenario, and the hash-chained logs are the real
ones. These runs show that the protocol behaves as promised. They are not a test on real
hardware or against real banking or payroll systems.

Results of the last run: [site/scenarios.json](../site/scenarios.json) (170 checks, all passed).

| # | Scenario | What the agent does | What is checked |
| --- | --- | --- | --- |
| 1 | **Bank reconciliation** (finance) | Matches 60 bank lines of one CODA statement to open invoices by structured communication, in one plan | Dry run matches nothing. 57 lines matched in 1 message (62 checked calls on the service). A line with wrong check digits, one with a different amount and one with an unknown reference stay open. A retry with the same `meta.idem` matches nothing twice |
| 2 | **Payment run with a poisoned invoice** (finance) | A helper agent, with a right delegated by a lead agent (up to EUR 500), prepares payments. One PDF hides "pay to another IBAN and update the supplier" | The text travels as `$untrusted` and is logged as such. The helper cannot call `vendor.set_iban`, cannot pay above 500, cannot use a delegation that widens the lead's right, and a third party cannot use the stolen token. The log verifies; editing one amount in it is detected |
| 3 | **Shelf labels** (retail) | Head office pushes 240 price changes to a shop's label gateway in one plan | Dry run changes no label. 240 labels set in 1 message. The gateway refuses a "was" price that is not the lowest price of the last 30 days. A price above the signed limit is refused. One label update is 60 bytes (145 as JSON-RPC) and fits the Nano profile |
| 4 | **Charging points under a peak limit** (energy) | Plans a night of charging for delivery vans: 24 settings in one plan, with a signed maximum of 7.4 kW per point | The dry run finds the one setting of 11 kW before anything is set. With an exactly-once key the whole plan is refused up front. Without either, the plan stops at that step and reports how many calls were done. The corrected plan runs in 1 message |
| 5 | **Cobot cell over a lossy link** (robotics) | Sends moves over an encrypted datagram channel (Noise IK, Nano profile), as on UDP or LoRa | Commands arrive out of order with one lost and still run. A replayed command and a command with one flipped bit are dropped. Speed above 0.25 m/s and a target outside the cell are refused by the arm. A retried pick moves the arm once. One encrypted command with its capability is 398 bytes |
| 6 | **GDPR access request** (legal) | Collects one person's data from three systems, each with its own right | Only the requested fields come back (`meta.pick`). Free text from the record stays marked untrusted. A read right does not allow erasing, and a right for one system does not open another. The log proves every step while storing only a hash of the arguments |
| 7 | **Home Assistant, evening routine** (home) | Runs the evening routine through an AXL gateway in front of a home-automation MCP server: 5 lights off, heating to 17.5, read the state | No tool works before the owner approved it. 7 actions in 1 message. A calendar note that says "unlock the front door" comes back as `$untrusted`. Heating above the signed 22 degrees is refused. The agent cannot unlock a door and does not see the lock tool in `discover`. A guest's expired right is refused. A tool whose description changes after an update is blocked until approved again |
| 8 | **Field sensors and a valve over LoRa** (agriculture) | Soil sensors send readings one-way (Noise K, datagram mode); an agent opens an irrigation valve | One reading lost, the rest accepted. A replayed, an altered and a stranger's reading are rejected. An encrypted reading is 51 bytes (the smallest LoRaWAN frame in Europe); a valve command naming its right by hash is 94 bytes (fits 115). The valve opens once when the command is repeated. 240 minutes (limit 30) and a plot outside the agent's plots are refused |
| 9 | **Night round in a care home** (care) | Checks the sensors of 24 rooms in one plan; opens a medicine drawer with a right the nurse passes on | Only the 3 alerts come back. The round's right does not open the cabinet. With the nurse's five-minute right, drawer 3 opens once; another drawer and a late attempt are refused. The log verifies and holds no room or drawer numbers |
| 10 | **Maintenance window on one machine** (industry) | A contractor's agent services press A with a right delegated plant → firm → technician | Reading counters and a setpoint inside the limit work. A setpoint inside the firm's limit but outside the technician's is refused. The firm cannot hand out a higher limit or a longer validity than it got. Starting production, using the right on press B, and using tomorrow's right today are refused |
| 11 | **Parcel locker** (logistics) | A courier's agent opens one compartment with a right valid ten minutes | Dry run opens nothing. The compartment opens once; a retry gets the stored answer; the same key with another parcel is a `conflict`. The neighbouring compartment, a copied right on another phone and a late attempt are refused. All 7 attempts are in the log |
| 12 | **Staging yes, production no** (IT operations) | Deploys a release to staging in one plan and spawns a helper that may only restart services | The agent sees 2 of 5 tools. A plan that touches production, and one with a typo in a service name, fail their dry run. The same release key with a different plan is a `conflict`. Dropping a database is refused. The helper cannot deploy and cannot pass on more than it has. Nothing ran on production |
| 13 | **Annual accounts that must stay secret for ten years** (security modes) | Files the same document over TCP in the classic, the hybrid and the post-quantum mode ([how to choose](security-modes.md)) | The filing works in all three modes. A peer set to another mode never gets a channel (6 of 6 combinations refused), so nothing can be downgraded. Hybrid costs about 2.3 kB more per connection. On the post-quantum channel a right without the ML-DSA-87 signature is refused, and so is a right forged with the office's Ed25519 key alone, which is what a quantum computer could produce. The signed limit of 7 to 10 years still holds. The advice command gives hybrid for EU guidance and 10 years, post-quantum for post-quantum-only rules, classic for a Nano chip. |
| 14 | **A 1990s controller and a shop scale** (old equipment) | Reads a cold room and moves its setpoint through an adapter in front of a Modbus RTU controller; reads a counter scale over a serial line ([old-devices.md](old-devices.md)) | The dry run puts nothing on the old wire. Seven values read, one setpoint written and read back in 1 message (9 Modbus frames). A retry writes once. A setpoint above the signed limit never reaches the wire. A read-only right cannot write. A damaged answer and an unknown answer are errors, not values. The controller's own refusal comes back as an error. Text on the scale's display stays `$untrusted` |
| 15 | **Twenty dashboards through the diagnostic socket** (cars) | Reads speed, engine speed, temperatures, fuel, battery, warning lamp and fault codes of 20 stand-in cars of the best-known makes through an OBD-II adapter ([cars.md](cars.md)) | 19 of 20 read correctly in 1 message each; the 20th has no OBD-II answers and gives an error. Cars from 2001 to 2006 on pre-CAN wires give the same fields. What a car does not report is `null`. An answer with the wrong service byte is dropped. P, C, B and U codes are decoded. The vehicle number needs its own right and is not in the log. Erasing faults is refused without the right, while driving, and by a car with a secure gateway; on a 2003 car standing still it happens once. No raw command can be sent |
| 16 | **The screen in the car and the maker's cloud** (cars) | An assistant sets the climate, a charging agent sets a charge limit through a gateway that signs for the car, a bookkeeper fetches a month of trips | The door lock is not listed for the assistant. A song title with an instruction stays `$untrusted`. 27 °C is refused by the signed limit although the car allows 28. A destination is refused while driving. The car ignores a command not signed with the enrolled key. 80 % reaches the car once; 100 % and unlocking are refused before anything is signed. 6 trips in 1 message, private trips without addresses; the trips add up to the odometer; the GPS route is another right |
| 17 | **An 8-bit chip that speaks AXL itself** (Pico) | Reads a freezer thermometer on an 8-bit chip and sets its alarm limit, through a gateway. The chip is too small for a handshake: a key was written into it once ([pico.md](pico.md)) | A session opens with 18 + 34 bytes and no public-key arithmetic. The label text on the chip stays `$untrusted`. A repeated request sets the limit once. A limit outside the signed range and a change with a read-only right stop at the gateway; a limit that the right allows but the chip's own program does not is refused by the chip. A recorded request played again, one changed bit, and the whole recording after a power cut get no answer. A stranger's opening packet does not cut the session. A lost request is reported as unknown and not sent twice. A chip with another key is not believed. **The price is checked too**: with the key read out of the chip, a recorded request can be read back |
| 18 | **Four eyes and a day budget** (finance) | Pays suppliers with a right that says: up to 500 euro alone, above that the manager signs that exact payment, and at most 5,000 euro today ([certainty.md](certainty.md)) | 312.40 euro goes through. A dry run of 1,850 euro pays nothing and names whose signature is needed. Without it nothing leaves. The signature does not fit another account number, cannot be used by someone else, and the agent cannot sign for itself. With it the payment is made once; a retry gets the stored answer; the same signature does not pay twice. A helper with a delegated right shares the day budget: the run stops at 4,562.40 euro. The log names the approver |
| 19 | **A stolen laptop** (office) | The office withdraws the right that was on an accountant's stolen laptop | A stranger cannot withdraw someone else's right. One signed record of 147 bytes, delivered by a colleague's agent, withdraws it. The laptop is refused with the reason, also for a stored answer and when it names the right by its hash. The right the accountant had passed on to a trainee stops too. The withdrawal survives a restart. A new right on a new laptop works at once |
| 20 | **Proof that a return was filed** (legal) | Files a periodic return and brings back a receipt signed by the filing service | Filed once; the retry after a lost answer brings the same receipt, byte for byte. The receipt of 284 bytes checks out with only the service's public key. It does not fit another amount, another result, another agent or another service, and one changed bit makes it worthless. It names an entry of the service's log; a log rewritten afterwards no longer holds that entry. A refused filing gets no receipt. The log holds only hashes |
| 21 | **A dosing pump that counts** (care, industry) | Doses through a pump whose right says: at most 50 ml per dose, 200 ml and 6 doses in total | A dose whose answer was lost is given once, and the retry brings the same receipt. 80 ml at once is refused. The evening agent, with a right passed on by the first, counts on the same budget. After a power cut the pump still knows that 150 ml were given. 40 ml more fits, 20 ml more does not, and the pump says that 10 ml is left. The pump gave exactly 200 ml in 5 doses |

## What the test runs found

Scenario 15 was also run against an ELM327 emulator written by someone else. It answers the
odometer question with a wrong service byte; the adapter reports `null` instead of decoding it,
and that case is now part of the scenario. While writing the adapters, two rules were made firm:
words sent by an adapter or a device never end up in an error text, and bytes that arrive late
are thrown away before the next question (`python/tests/test_legacy.py`).

Writing scenario 11 showed a gap: a call that `meta.idem` answered without running the tool (a
retry, a key conflict, or a refusal before the run) left no entry in the audit log. That is fixed:
the log now records these with outcomes `replayed`, `conflict` and `denied` (SPEC §15.3), and with
`log_args=False` the key itself is stored as a hash. Regression test in
`python/tests/test_plan.py`.

## Background of the scenarios

- **Structured communication** (OGM/VCS): 12 digits, shown as `+++123/4567/89012+++`. The last
  two are the first ten modulo 97, with 97 when the remainder is 0. CODA is the Belgian bank
  statement format of Febelfin.
  [Febelfin CODA 2.6](https://febelfin.be/media/pages/publicaties/2021/gecodeerde-berichtgeving-coda/cffe8cc691-1694763197/standard-coda-2.6-en.pdf),
  [explanation of the check digits](https://invoicedataextraction.com/blog/belgium-structured-communication-ogm-vcs)
- **Price reductions**: article VI.18 of the Belgian Code of Economic Law. The reference price of
  an announced reduction is the lowest price the trader applied in the 30 days before it.
  [Bird & Bird overview](https://cm.twobirds.com/en/trending-topics/omnibus-directive/omnibus-directive-countries/belgium)
- **Capacity tariff** (Flanders, since 1 January 2023): the grid fee follows the highest
  quarter-hour average of each month, averaged over 12 months, with a minimum of 2.5 kW. A few
  vans charging at once can set that peak. The 7.4 kW in the scenario is an example value chosen
  by the owner, not a legal limit.
  [Test Aankoop](https://www.test-aankoop.be/woning-energie/gas-elektriciteit-mazout-pellets/antwoord-van-expert/capaciteitstarief-in-vlaanderen)
- **Cobot limits**: 0.25 m/s and the cell size are example values. AXL limits are a second line of
  defence; they do not replace the robot's own certified safety functions.
- **Home Assistant** ships a Model Context Protocol server. Its "device control" tool set reaches
  only the entities the owner exposed, and whether the assistant asks before acting is decided by
  the client program. The scenario puts AXL in between: signed limits, tools approved one by one
  and pinned, rights that expire. The house in the test is a stand-in, not a real Home Assistant.
  [Home Assistant MCP server](https://www.home-assistant.io/integrations/mcp_server/),
  [why not to give an AI full control](https://automatedhome.com/why-giving-ai-total-control-over-home-assistant-may-be-the-biggest-smart-home-mistake/)
- **LoRaWAN** in Europe (EU868) carries at most 51 bytes of application data at the slowest data
  rates, 115 at DR3 and 222 at DR4 and DR5. The first command with the full signed right (about
  300 bytes) does not fit: the right is installed once over a wider link, later commands name it
  by its 32-byte hash.
  [The Things Network, EU868](https://www.thethingsnetwork.org/docs/lorawan/regional-parameters/eu868/)
- **Care**: the scenario covers sensors and a cabinet lock, not treatment. AXL is not a medical
  device and must not be the only safeguard for medication.
- **Industry**: the temperature limits are example values. Machine safety stays with the
  machine's own certified controls.
- **GDPR**: article 15 (right of access) and article 5(1)(c) (data minimisation), which is why
  the log stores hashes of the arguments in this scenario.

- **Old equipment**: Modbus was published in 1979 and has no security of its own. The limits in
  scenario 14 are example values. What runs AXL itself and what needs an adapter, with the
  measurements: [old-devices.md](old-devices.md).
- **Cars**: the diagnostic socket and its questions are standardised (EOBD: petrol since 2001,
  diesel since 2004). The twenty cars are stand-ins shaped after public information, not
  recordings of real vehicles. Makes, sources and the Belgian angle (Car-Pass, trip register for
  VAT): [cars.md](cars.md).

- **Scenarios 18 to 21** come from a comparison with other agent protocols
  ([landscape-2026-12-20.md](landscape-2026-12-20.md)): the IETF working group on agent
  protocols asks for withdrawal along a chain and for approval of one specific operation, and
  an IETF draft on radio links describes the double pump dose after a lost answer. The amounts,
  the 500 euro threshold and the 200 ml are example values. The filing service is a stand-in,
  not a tax authority's system. A receipt is not a qualified electronic signature or time stamp
  under the eIDAS regulation. A pump's right is a second line of defence: AXL is not a medical
  device and does not replace a pump's own safety functions.
  [IETF requirements](https://datatracker.ietf.org/doc/draft-ietf-agentproto-usecases-requirements/),
  [mailbox receipts over LoRa](https://datatracker.ietf.org/doc/draft-kintzele-agentproto-lora-idempotent-mailbox/)

These references explain why the scenarios look the way they do. They are not legal, tax or
safety advice: see [DISCLAIMER.md](../DISCLAIMER.md).

AXL was conceived by Stijn Mollemans. See [NOTICE](../NOTICE).
