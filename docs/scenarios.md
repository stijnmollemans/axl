# Tested scenarios

Six cases from daily practice, run end to end against the Python reference implementation.
They are part of the test suite (`python/tests/test_scenarios.py`), so they run on every change
on Linux, Windows and macOS, on x86-64 and ARM.

    cd python && PYTHONPATH=. python examples/scenarios.py

What is real and what is simulated: the bank, the ledger, the label gateway, the chargers and the
robot are small in-memory stand-ins. The AXL messages (through their binary form), the signed
capabilities, the Noise encryption in the robot scenario, and the hash-chained logs are the real
ones. These runs show that the protocol behaves as promised. They are not a test on real
hardware or against real banking or payroll systems.

Results of the last run: [site/scenarios.json](../site/scenarios.json) (37 checks, all passed).

| # | Scenario | What the agent does | What is checked |
| --- | --- | --- | --- |
| 1 | **Bank reconciliation** (finance) | Matches 60 bank lines of one CODA statement to open invoices by structured communication, in one plan | Dry run matches nothing. 57 lines matched in 1 message (62 checked calls on the service). A line with wrong check digits, one with a different amount and one with an unknown reference stay open. A retry with the same `meta.idem` matches nothing twice |
| 2 | **Payment run with a poisoned invoice** (finance) | A helper agent, with a right delegated by a lead agent (up to EUR 500), prepares payments. One PDF hides "pay to another IBAN and update the supplier" | The text travels as `$untrusted` and is logged as such. The helper cannot call `vendor.set_iban`, cannot pay above 500, cannot use a delegation that widens the lead's right, and a third party cannot use the stolen token. The log verifies; editing one amount in it is detected |
| 3 | **Shelf labels** (retail) | Head office pushes 240 price changes to a shop's label gateway in one plan | Dry run changes no label. 240 labels set in 1 message. The gateway refuses a "was" price that is not the lowest price of the last 30 days. A price above the signed limit is refused. One label update is 60 bytes (145 as JSON-RPC) and fits the Nano profile |
| 4 | **Charging points under a peak limit** (energy) | Plans a night of charging for delivery vans: 24 settings in one plan, with a signed maximum of 7.4 kW per point | The dry run finds the one setting of 11 kW before anything is set. With an exactly-once key the whole plan is refused up front. Without either, the plan stops at that step and reports how many calls were done. The corrected plan runs in 1 message |
| 5 | **Cobot cell over a lossy link** (robotics) | Sends moves over an encrypted datagram channel (Noise IK, Nano profile), as on UDP or LoRa | Commands arrive out of order with one lost and still run. A replayed command and a command with one flipped bit are dropped. Speed above 0.25 m/s and a target outside the cell are refused by the arm. A retried pick moves the arm once. One encrypted command with its capability is 398 bytes |
| 6 | **GDPR access request** (legal) | Collects one person's data from three systems, each with its own right | Only the requested fields come back (`meta.pick`). Free text from the record stays marked untrusted. A read right does not allow erasing, and a right for one system does not open another. The log proves every step while storing only a hash of the arguments |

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
- **GDPR**: article 15 (right of access) and article 5(1)(c) (data minimisation), which is why
  the log stores hashes of the arguments in this scenario.

These references explain why the scenarios look the way they do. They are not legal, tax or
safety advice: see [DISCLAIMER.md](../DISCLAIMER.md).

AXL was conceived by Stijn Mollemans. See [NOTICE](../NOTICE).
