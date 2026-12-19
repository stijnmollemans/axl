# Use cases

AXL is built for repetitive work where speed and certainty matter.

| Domain | Example | What AXL adds |
| --- | --- | --- |
| Robotics | An AI planner sends pick-and-place jobs to a robot arm controller | Tiny binary messages, datagram mode for real-time links, limits in the token (speed, zone) |
| Manufacturing / IoT | Agents read sensors and switch actuators on a factory floor | Runs on microcontrollers, no broker or OAuth server needed |
| Administration | An agent files incoming invoices into the document system | Every action signed and loggable in text form |
| Finance | An agent prepares payments; a human approves above a threshold | Capability limits such as `amount: [0, 1000]`, delegation that can only narrow |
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
| Small chips | A freezer thermometer on an 8-bit chip of a few euros speaks AXL itself (Pico: an installed key instead of a handshake) | 9 ms to open a session instead of 40 s; the gateway checks the rights; forward secrecy is given up, and that is said |

Seventeen scenarios are run end to end in the test suite, with simulated backends: [scenarios.md](../scenarios.md).
Old equipment: [old-devices.md](../old-devices.md). Small chips: [pico.md](../pico.md). Cars: [cars.md](../cars.md).

These examples are illustrations, not finished integrations yet. Measured gains per use case: [why-axl.md](../why-axl.md) ([Nederlands](../waarom-axl.md)).
