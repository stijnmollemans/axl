# Use cases

We tested thirty-nine cases from start to finish, with simulated banks, ledgers and devices. The descriptions
are in [scenarios.md](../scenarios.md). None of them is a finished product yet.

## Office, tax and law

| Case | What happens |
| --- | --- |
| A month of purchase invoices | The program reads the e-invoices and recalculates them. Nothing is booked or paid twice, and the next session goes on where the last one stopped |
| Is it really paid? | An invoice is marked as paid when there is a line for it on the bank statement (CODA). A double payment, or money to another account, waits for a person |
| An invoice with a new account number | The shopkeeper looks up the end of the number in the file and types it in. That does not work for a forged one. With one button the assistant loses its right |
| Payments | The right has a limit, such as `amount: [0, 1000]`, and a budget per day or month. Above the limit a second person signs that one payment, or two of three partners |
| The manager is on leave | One of two colleagues that the manager named signs instead. The log shows who |
| A stolen laptop | One signed message withdraws the right and everything passed on from it. Anyone may deliver that message |
| A request for personal data (GDPR) | The assistant collects one person's data from three systems, with a separate right for each |
| Clauses from contracts | Text from a contract is marked as coming from outside, and the assistant is told not to obey orders in it |
| Proof for a client or an auditor | The service signs a receipt. It can be checked offline with one public key |
| An auditor reads one financial year | The right is for one year and read only. A junior gets a smaller one. The company sees in the log what was opened |

## Shops, hotels and logistics

| Case | What happens |
| --- | --- |
| Till tickets | The till signs every ticket and the daily report. The customer needs no account, and an employer finds a made-up ticket or one that was claimed twice |
| A time clock | The worker and the clock both sign each punch, and the worker and the manager both sign a correction. Payroll gets minutes per day, without the time of day |
| A markdown | The assistant proposes 40 % and the manager types 25. The shelf shows 25, and the assistant is told |
| Frozen goods at the loading dock | The logger in the trailer signs a summary of the trip. The carrier and the shop cannot change those numbers |
| A parcel locker | The courier opens one compartment, once. The right is for one phone and ten minutes |
| A hotel room | The guest's own assistant gets rights from check-in to check-out, with a budget for room service. No app or account needed |

## Home, care and education

| Case | What happens |
| --- | --- |
| Home Assistant | The assistant runs the evening routine. Heating has limits, and it cannot reach the locks |
| A care home at night | One message checks the sensors of 24 rooms. A nurse passes on a right for one medicine drawer, for five minutes. The log holds no personal data |
| A dosing pump | The pump counts millilitres and doses itself. Trying again, a second assistant or a power cut cannot add a dose. It also works on a chip with a few kilobytes of memory (`c/examples/nano_pump.c`). This is an example and not a medical device |
| A school lab | Each group uses its own bench until the bell. The teacher signs for dangerous values, and the bench signs the measurements |

## Factory, buildings and farm

| Case | What happens |
| --- | --- |
| A robot arm | Speed and zone are in the right. Commands are small and keep working when packets get lost |
| Maintenance on one machine | The right is for one machine and one time window. Whoever passes it on can only make it smaller |
| Robots in a lift | Robots of two makers use one lift from the 1990s. The owner of the building signs which floors they may go to |
| Old equipment | An adapter next to a cold-room controller (Modbus) or a shop scale checks the signed limits. The equipment itself does not change |
| Soil sensors and a valve | An encrypted reading over LoRa is 51 bytes. The right says how many minutes of water are allowed |
| A thermometer on an 8-bit chip | In the Pico form the chip opens a session in 9 ms instead of 40 seconds. It gives up forward secrecy for that, and the gateway checks the rights |

## Cars, energy and water

| Case | What happens |
| --- | --- |
| The dashboard of a car | An adapter on the diagnostic socket reads values and fault codes. A value that is missing is reported as missing. Erasing faults needs a separate right and never works while driving |
| The screen in the car | The assistant may set the climate, but it cannot open the doors. The bookkeeper gets a trip register without the addresses of private trips |
| Charging a company car at home | The charger signs the total of the month. Payroll checks it and sees nothing else of the house |
| A home battery that helps the grid | The inverter checks the owner's limits, counts the month and signs every delivery |
| A pump station without internet | A technician brings the order on a phone. The station checks three signatures, runs once and signs a receipt |
| A water meter on a battery | It listens a few seconds a day and reopens its channel with 136 bytes. Limiting somebody's water needs a second signature |

## IT and agents

| Case | What happens |
| --- | --- |
| Staging and production | An assistant that deploys only sees staging. A plan that touches production fails in the trial run |
| Two voice assistants | They switch from speech to data over sound, in the style of Gibberlink |

## Read more

- Office: [invoices and the bank](../office.md), [the page with questions](../person.md), [till tickets](../till.md), [the time clock](../clock.md)
- Devices: [old equipment](../old-devices.md), [small chips](../pico.md), [cars](../cars.md)
- [Budgets, second signatures, withdrawal and receipts](../certainty.md)
- [What we measured](../why-volmandaat.md) ([Nederlands](../waarom-volmandaat.md), [français](../pourquoi-volmandaat.md))
- [Other protocols](../landscape-2026-12-20.md), and [cases they do not cover](../more-use-cases-2026-12-20.md)
