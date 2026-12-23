# Use cases

Volmandaat is built for repetitive work where speed and certainty matter.

| Domain | Example | What Volmandaat adds |
| --- | --- | --- |
| Robotics | An AI planner sends pick-and-place jobs to a robot arm controller | Tiny binary messages, datagram mode for real-time links, limits in the token (speed, zone) |
| Manufacturing / IoT | Agents read sensors and switch actuators on a factory floor | Runs on microcontrollers, no broker or OAuth server needed |
| Administration | An agent files incoming invoices into the document system | Every action signed and loggable in text form |
| Finance | An agent prepares payments; a second person signs above a threshold | Limits such as `amount: [0, 1000]`, a signature on one exact payment that works once, two of three partners when the owner wants that, a budget per day or month that delegation cannot multiply |
| Office | A laptop with rights on it is stolen | One signed record withdraws the right and everything passed on from it; anyone may deliver it |
| Legal, tax | An agent files a return and must be able to prove it | A receipt signed by the service, checkable offline by a client or an auditor with one public key |
| Care, process industry | A dosing pump with a prescription or a recipe | The pump itself counts millilitres and doses; a retry, a second agent or a power cut cannot add a dose. Since v0.8 also on a chip with a few kilobytes of memory, with no computer behind it (example `c/examples/nano_pump.c`; an example, not a medical device) |
| Legal | An agent collects contract clauses from several systems | Untrusted text is tagged, so injected instructions in documents are not obeyed |
| Agent to agent | Two voice assistants switch to data over sound (Gibberlink style) | Compact frames, then hand-off to the internet |
| Home | An assistant runs the evening routine on Home Assistant | Tools approved one by one, heating limits in the token, locks out of reach, rights that expire |
| Agriculture | Soil sensors and an irrigation valve over LoRa | 51-byte encrypted readings, replay protection, minutes of water limited in the token |
| Care | Night round over room sensors; a medicine drawer with the nurse's right | One message for 24 rooms, a five-minute delegated right, a log without personal data |
| Industry | A contractor services one machine in a maintenance window | Right bound to one machine and one time window, delegation that can only narrow |
| Logistics | A courier opens one compartment of a parcel locker | Opens exactly once, right bound to one phone and ten minutes |
| IT operations | An agent deploys to staging and spawns a helper | The agent only sees what it may use; production fails the dry run |
| Old equipment | A 1990s cold-room controller (Modbus) and a shop scale behind an adapter | The device is not changed; signed limits are checked before anything goes onto the old wire |
| Cars | The dashboard and fault codes of any make through the diagnostic socket | Read-only by default, a missing value is never estimated, erasing faults never while driving |
| Cars | The screen in the car and the maker's cloud; a trip register for the bookkeeper | Comfort yes, doors no; private trips without addresses, the route out of reach |
| Small chips | A freezer thermometer on an 8-bit chip of a few euros speaks Volmandaat itself (Pico: an installed key instead of a handshake) | 9 ms to open a session instead of 40 s; the gateway checks the rights; forward secrecy is given up, and that is said |
| Fleet, payroll | Home charging of a company car is reimbursed per kWh | The wallbox signs the month total; payroll checks it with one public key and sees nothing else of the house |
| Water utility | A pump station that is never online gets an order | The right travels in a technician's phone; the station checks three signatures alone, runs once and signs a receipt |
| Smart city | A battery water meter that listens a few seconds a day | The channel is reopened in 136 bytes; limiting the flow needs a second signature and has a floor in the right |
| Robotics, buildings | Robots of two makers use one lift from the 1990s | The building owner signs floors and a shared budget; no maker's cloud; nothing unsigned reaches the old wire |
| Education | Each group works on its own bench in a school lab | A right until the bell, the teacher's signature for dangerous values, measurements signed by the bench |
| Energy grid | A company draws on a home battery to help the grid | The owner's limits are checked by the inverter, which counts the month and signs every delivery |
| Retail, transport | A shop checks the cold chain when goods arrive | The logger signs the summary of the trip; neither carrier nor shop can change the numbers afterwards |
| Audit | An auditor reads one financial year | One year, read only, narrower for a junior; a signed receipt for the audit file and a log for the company |
| Hospitality | A hotel guest's own assistant runs the room | Rights from check-in to check-out without an app or an account; a budget for room service |
| Administration | A month of purchase invoices, over two sessions and through a browser | The door reads and recomputes the e-invoices; nothing is booked or paid twice; a later session picks up where the earlier one stopped |
| Administration | The bank statement that proves the payments | The door reads the statement (CODA); an invoice is paid only from a line of it, never on the assistant's word; a double payment and money to another account are held for a person |
| Retail, administration | A shop's till signs every ticket and the daily report | The customer takes the signed ticket without an account; an employer refuses a made-up or twice-claimed ticket; the bookkeeper checks the day alone and can only read |
| Administration | An invoice with a new account number | The shopkeeper types the end of the number from the file; the forged one does not pass; a signed no; one button withdraws the right |
| Retail | An assistant proposes a markdown | The manager types 25 instead of 40: the shelf shows 25, the assistant is told |
| Administration | The manager is on leave | One of two named colleagues signs instead; the log shows who |
| Retail, payroll | A time clock for the people of a shop | Worker and clock both sign each punch, worker and manager both sign a correction; payroll gets minutes per day and no time of day |

Thirty-nine scenarios are run end to end in the test suite, with simulated backends: [scenarios.md](../scenarios.md).
Budgets, second signatures, withdrawals and receipts, also on small chips: [certainty.md](../certainty.md). How Volmandaat compares with other protocols: [landscape-2026-12-20.md](../landscape-2026-12-20.md). Cases the others do not have: [more-use-cases-2026-12-20.md](../more-use-cases-2026-12-20.md).
The screen of the person who decides: [person.md](../person.md). Invoices, follow-up and the browser: [office.md](../office.md). A till ticket that proves itself: [till.md](../till.md). A time clock both sides can prove: [clock.md](../clock.md). Old equipment: [old-devices.md](../old-devices.md). Small chips: [pico.md](../pico.md). Cars: [cars.md](../cars.md).

These examples are illustrations, not finished integrations yet. Measured gains per use case: [why-volmandaat.md](../why-volmandaat.md) ([Nederlands](../waarom-volmandaat.md)).
