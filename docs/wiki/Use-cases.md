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

Six of these are run end to end in the test suite, with simulated backends: [scenarios.md](../scenarios.md).

These examples are illustrations, not finished integrations yet. Measured gains per use case: [why-axl.md](../why-axl.md) ([Nederlands](../waarom-axl.md)).
