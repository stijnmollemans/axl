# Volmandaat and the dashboard of a car

Nederlandse versie: [wagens.md](wagens.md). Old equipment in general:
[old-devices.md](old-devices.md).

An AI agent can read the dashboard of a car through Volmandaat, for every make, through the
diagnostic socket that the law requires. We tested this on 2026-12-19 with imitated cars.

A car computer cannot run Volmandaat itself and its program cannot be changed. So, as with other old
equipment, you need an **adapter**. This page calls every way into a car a door. There are three,
and each needs its own adapter.

| Door | What comes through | Which cars | Volmandaat form | State |
| --- | --- | --- | --- | --- |
| **1. The diagnostic socket** (OBD-II, in Europe EOBD) | What the instrument cluster shows: speed, engine speed, temperatures, fuel level, battery voltage, warning lamp, fault codes, the vehicle number | Petrol cars first registered in the EU since 1 January 2001, diesel since 1 January 2004 (Directive 98/69/EC). Five wire protocols, from the K-line of 2001 to CAN | [`python/volmandaat/car.py`](../python/volmandaat/car.py) behind an ELM327-type adapter | **Built and tested**: 20 stand-in cars (scenario 15) and an emulator written by someone else |
| **2. The screen in the car** (Android Automotive) | Vehicle properties an app in the car may read or set, such as climate | Models of Volvo, Polestar, Renault, Ford, Honda, GM, BMW, Audi and others | A Volmandaat app inside the car | **Not built.** The rights are tested on a stand-in (scenario 16) |
| **3. The maker's cloud** | Battery, range, odometer, location, trips, some commands | Cars with a data connection and an account, e.g. BMW CarData, Tesla Fleet API | A Volmandaat gateway that holds the key or the consent | **Not connected to a real maker.** Tested on a stand-in (scenario 16) |

Android Auto and Apple CarPlay are not among them. They show the phone's apps on the car's screen
and do not open the car's own data.

We have not used a real car yet. If you want to try it on yours, you need an adapter of about the
size of a matchbox. See [Try it on your own car](#try-it-on-your-own-car).

## What the adapter asks the car

A car answers fixed questions (SAE J1979 / ISO 15031-5). The adapter in this repository asks
these and nothing else:

| Value | Question | Answer |
| --- | --- | --- |
| Speed | `01 0D` | 1 byte, km/h |
| Engine speed | `01 0C` | 2 bytes, quarter revolutions per minute |
| Coolant temperature | `01 05` | 1 byte, minus 40 °C |
| Fuel level | `01 2F` | 1 byte, 0 to 255 for 0 to 100 % |
| Battery voltage | `01 42` | 2 bytes, millivolt |
| Outside temperature | `01 46` | 1 byte, minus 40 °C |
| Hybrid battery | `01 5B` | 1 byte, 0 to 255 for 0 to 100 % |
| Odometer | `01 A6` | 4 bytes, tenths of a km (recent cars only) |
| Warning lamp and number of faults | `01 01` | bit 7 and bits 0 to 6 of the first byte |
| Fault codes | `03`, `07` | 2 bytes per code: `P0301`, `C1234`, `B1000`, `U0100` |
| Vehicle number (VIN) | `09 02` | 17 characters |
| Erase the fault memory | `04` | a confirmation, or a refusal |

Four tools come out of it, named so that a right can cover reading without the rest:

| Tool | Right that covers it | Note |
| --- | --- | --- |
| `car.read.dashboard` | `car.read.*` | A value the car does not report is `null` |
| `car.read.faults` | `car.read.*` | Stored and pending codes |
| `car.id.vin` | `car.id.*` | Personal data, so its own right |
| `car.service.clear_faults` | `car.service.*` | Refused unless the car stands still with the engine off |

There is no tool that passes a raw command on. Actuator tests (service `08`) and the maker's own
diagnostics (UDS) cannot be reached through the adapter. We left them out on purpose.

## The makes

The twenty stand-in cars are the fifteen best-selling makes in Belgium in 2025 and five more from
the worldwide top ten.

| Make | Belgium 2025, new cars | World top 10 | Stand-in in the test | Wire | Maker's lock on writing¹ | Android Automotive models² |
| --- | --- | --- | --- | --- | --- | --- |
| BMW | 44,731 (1st) | | diesel, 2019 | CAN | named | X1 (2023), X3 (2024) |
| Volkswagen | 38,770 (2nd) | 2nd | petrol, 2003 | K-line (KWP2000) | named (SFD) | |
| Mercedes-Benz | 30,490 (3rd) | | diesel, 2021 | CAN | named | |
| Audi | 28,094 (4th) | | petrol, 2024 | CAN | named (SFD) | A6, A5 (2025) |
| Dacia | 25,673 (5th) | | petrol, 2022 | CAN | named | |
| Renault | 25,292 (6th) | | petrol, 2001 | K-line (ISO 9141-2) | named | Mégane E-Tech |
| Peugeot | 23,837 (7th) | | diesel, 2006 | K-line (KWP2000) | | |
| Toyota | 18,829 (8th) | 1st | hybrid, 2016 | CAN | named | |
| Skoda | 17,282 (9th) | | diesel, 2012 | CAN | named (SFD) | |
| Volvo | 16,394 (10th) | | hybrid, 2023 | CAN | | XC60, S90 (2022), XC40 (2023) |
| Kia | 15,391 (11th) | 8th | petrol, 2018 | CAN | named, advanced functions | listed |
| Hyundai | 14,328 (12th) | 4th | electric, 2022 | CAN | named, advanced functions | Grandeur (2026) |
| Ford | 12,833 (13th) | 3rd | petrol, 2002 | J1850 PWM | named | Explorer, Expedition (2025) |
| Citroën | 12,171 (14th) | | diesel, 2015 | CAN | | |
| Tesla | 9,933 (15th) | | electric, 2023, no OBD-II answers³ | | signed commands in the cloud | |
| BYD | | 5th | electric, 2025 | CAN | | Atto 3 Evo (2026) |
| Honda | | 6th | petrol, 2017 | CAN, 29-bit | | Accord (2023), Civic (2025) |
| Nissan | | 7th | petrol, 2014 | CAN | | Leaf, Ariya (2026) |
| Chevrolet | | 9th | petrol, 2009 | CAN, 250 kbit/s | | Silverado, Tahoe (2022) |
| Geely | | 10th | hybrid, 2025 | CAN | | |

¹ Makes for which a secure gateway or the maker's own authentication is described. Reading fault
codes and live values stays open. Erasing codes, actuator tests and coding need the maker's
authentication. An empty cell only means that the source does not name it. ² As listed on Wikipedia
in December 2026, first model year in brackets. An empty cell means "not in that list". ³ Tesla's
service manual says that some Model 3 and Model Y have no OBD connector, because it was not
mandatory for electric cars until 2024. For those the door is the cloud.

**What is real in this table.** The sales figures and the last two columns come from the sources
below. The stand-in cars are not recordings of real vehicles. Their make, year and wire are typical
for the period, and we chose them so that every OBD-II variant occurs. Their values are examples.
Only the emulator in the next section uses a recording of a real car.

## What was tested

### Scenario 15: twenty dashboards through the socket

| Check | Result |
| --- | --- |
| Dashboards and fault memories read correctly, one Volmandaat message per car | 19 of 20 (13 questions to the car each) |
| Four cars from 2001 to 2006 on the wires from before CAN give the same fields as a 2025 car | yes |
| What a car does not report is `null`: no odometer on older cars, no engine speed or fuel on electric ones | yes |
| An answer with the wrong service byte is dropped | yes |
| Fault codes of all four groups (P, C, B, U), also across several answer lines | yes |
| A car without OBD-II answers gives an error and no invented dashboard | yes (the 20th car) |
| The vehicle number needs its own right, and the log keeps no vehicle number | yes |
| Erasing faults without the right | refused |
| Erasing while the car drives | refused by the adapter before the car is asked |
| A car with a secure gateway refuses to erase | reported as an error |
| A 2003 car standing still: erased once, also when the command is repeated | yes |
| No tool for raw commands. No actuator test or UDS request ever went to a car | yes |

### An emulator written by someone else

The adapter and its own stand-ins could share a mistake. So we also ran the same adapter against
[ELM327-emulator](https://github.com/Ircama/ELM327-emulator) 4.0, whose `car` scenario was recorded
from a Toyota Auris Hybrid. It runs in CI (job `legacy-interop`). First answer, unchanged:

```json
{"adapter": "ELM327 v1.5", "coolant_c": 28, "rpm": 4208.5, "speed_kmh": 55, "fuel_pct": 66.7,
 "battery_v": 14.785, "outside_c": null, "hybrid_battery_pct": null, "odometer_km": null,
 "warning_lamp": false, "fault_count": 0, "protocol": "ISO 15765-4 CAN (11 bit, 500 kbit/s)",
 "faults": []}
```

We learned two things from it. The emulated car is driving, so the adapter refused to erase its
fault memory, as intended. The emulator also answers the odometer question with service byte `0x61`
where `0x41` belongs. The adapter does not decode that and reports `null`. That case is now part of
scenario 15.

### Scenario 16: the screen in the car and the maker's cloud (stand-ins)

| Check | Result |
| --- | --- |
| The assistant sees three comfort tools, and the door lock is not listed | yes |
| A song title that says "unlock the doors" comes back as outside text | yes |
| 21.5 °C is set, and 27 °C is refused by the signed limit although the car allows 28 | yes |
| Unlocking the doors | not in the assistant's right |
| A destination while driving / when parked | refused / accepted |
| The car ignores a command that is not signed with the enrolled key | yes |
| Charge limit 80 %: signed by the gateway, reaches the car once, also when repeated | yes |
| 100 % and unlocking: refused before anything is signed for the car | yes |
| The bookkeeper gets a month of trips in one message, private trips without addresses | 6 trips |
| The register adds up: trips join end to start and end at the car's odometer | 411 km, 305 business |
| The route (GPS) is another right, which the bookkeeper does not have | refused |

## Rules that shape the design

- **Reading is open and writing is locked, for good reasons.** UN Regulation 155 on cyber security
  applies to new car models in the EU since mid-2022 and to all new cars since July 2024. Makers put
  a secure gateway behind the socket. Volmandaat does not try to get around it. The adapter can
  write one thing, which is erasing the faults, and when the car refuses that, it says so.
- **Vehicle data is personal data.** The European Data Protection Board (Guidelines 01/2020)
  counts driving habits and location as personal data. That is why the vehicle number has its own
  right, why the log stores hashes, and why the trip register and the GPS track are separate tools.
- **The data belongs to the user too.** Under the EU Data Act (Regulation (EU) 2023/2854) the user
  of a car can get its data and share it with a party of their choice. The Commission's guidance on
  vehicle data of 12 September 2025 names sensor signals, vehicle speed, fuel levels and location as
  in scope, through the vehicle itself or through the maker's back end. BMW names CarData as its way
  of doing this. The customer gives and withdraws consent per service.
- **A signed command is the maker's own rule as well.** Tesla's Fleet API says of a command that is
  not signed: "the vehicle will reject the request and perform no action". A Volmandaat gateway that
  holds such a key adds a right per agent, limits, and the certainty that a command runs only once.

## What this is good for in a Belgian business

- **Odometer for the garage (Car-Pass).** Whoever works on a car professionally must send the
  odometer reading to Car-Pass at once, while the car is on the premises, and since 1 January 2024 a
  description of the work too. On cars that report it (question `01 A6`), an adapter reads the
  odometer directly, so nobody has to write it down. Older cars answer `null`, and then a person
  reads the dial.
- **Trip register for VAT.** For a car used both for the business and privately, the business share
  for VAT can be set with a trip register (method 1), a semi-flat formula (method 2) or a flat 35 %
  (method 3). The deduction is capped at 50 % (article 45 of the VAT Code, circular 36/2015). A
  register asks for the date, the odometer at departure and arrival, the addresses and the purpose
  of each trip. Scenario 16 shows the register coming from the car in one message, with the route
  kept out of the bookkeeper's reach.
- **Fleet check in the morning.** One message per van brings the warning lamp, the fault codes and
  the fuel level. The right only allows reading, so nothing can be changed.

This is background and not tax or legal advice, see [DISCLAIMER.md](../DISCLAIMER.md).

## Try it on your own car

You need an ELM327-type adapter in the socket under the steering wheel, and the car's ignition on.
The command only reads.

```sh
cd python
PYTHONPATH=. python -m volmandaat.car 192.168.0.10:35000        # Wi-Fi adapter (address: see its leaflet)
PYTHONPATH=. python -m volmandaat.car /dev/rfcomm0              # Bluetooth or USB adapter (pip install pyserial)
PYTHONPATH=. python -m volmandaat.car COM5                      # the same on Windows
```

Do this while the car is parked. Cheap adapters differ in quality. The wireless link between such an
adapter and the computer is the adapter's own, often Bluetooth with a fixed code, and Volmandaat
does not protect it. For permanent use, take a wired adapter on a small computer in the car and let
Volmandaat start there.

## What is not covered

- No real car, no real Android Automotive unit and no real maker account were used.
- Values that are not in the standard list (tyre pressure, doors, litres of fuel, the battery of
  most electric cars) need the maker's own messages per model. The adapter does not guess them.
- Trucks and buses (SAE J1939) are recognised by the adapter but not decoded.

## Sources

- Sales:
  [FEBIAC, registrations of new cars by make, December 2025](https://febiac.be/sites/default/files/media/file/2026-01/dec25-Car_Mpc_By_Brand_Pers.pdf),
  [focus2move, world car brand ranking 2025](https://www.focus2move.com/world-cars-brand-ranking)
- The socket and its questions: [On-board diagnostics](https://en.wikipedia.org/wiki/On-board_diagnostics),
  [OBD-II PIDs](https://en.wikipedia.org/wiki/OBD-II_PIDs)
- Secure gateways:
  [klavkarr, understanding the secure gateway](https://www.klavkarr.com/blog/56-understanding-secure-gateway),
  UN R155 dates:
  [TÜV SÜD](https://www.tuvsud.com/en-us/knowledge-hub/technical-updates/automotive-essentials/mandatory-digital-shield-for-all-new-cars-this-year)
- Android Automotive: [Wikipedia](https://en.wikipedia.org/wiki/Android_Automotive)
- Maker's cloud: [BMW CarData](https://www.bmwgroup.com/en/innovation/connected-car/cardata.html),
  [Tesla Fleet API, vehicle commands](https://developer.tesla.com/docs/fleet-api/endpoints/vehicle-commands),
  [Tesla service manual, OBD connector](https://service.tesla.com/docs/Model3/ServiceManual/en-us/GUID-79B765C9-662A-45EE-88C9-4D34EBC4C947.html)
- Data:
  [EDPB, connected vehicles](https://www.edpb.europa.eu/system/files/2026-05/edpb-summary-connected-vehicles_en.pdf),
  [the Commission's Data Act guidance on vehicle data, summary](https://www.eversheds-sutherland.com/en/global/insights/the-ecs-data-act-guidance-on-vehicle-data)
- Belgium:
  [Car-Pass, obligations for professionals](https://car-pass.be/en/professional/i-work-on-vehicles),
  [VAT on mixed-use cars](https://bakertilly.be/nl/news/aftrek-btw-van-gemengd-gebruikte-bedrijfsmiddelen/),
  [what a trip register holds](https://www.accountable.eu/nl-be/help-center/hoe-bepaal-ik-het-percentage-beroepsgebruik-van-mijn-wagen/)

Volmandaat was conceived by Stijn Mollemans. See [NOTICE](../NOTICE).
