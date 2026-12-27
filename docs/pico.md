# Pico: Volmandaat on an 8-bit chip of a few euros

*Also in [Nederlands](pico-vorm.md) and [français](forme-pico.md). Specification:
[SPEC §5.7](../SPEC.md#57-pico-an-installed-key-instead-of-a-handshake). Measured in a simulator and
not yet on a real chip, and reviewed inside the project only.*

Every other Volmandaat device agrees on fresh keys when a connection starts, with public-key
arithmetic. An 8-bit chip, the kind in an Arduino Uno or in a cheap sensor, is too small for that.
We measured it. One step takes 4.5 seconds, checking one signature takes 6.1 seconds, and the code
alone is three times the chip's memory. Without Pico such a chip needs an adapter next to it.

The same chip can encrypt and seal a short message with a shared key in 15 milliseconds. Pico uses
only that. A key is written into the chip once, over a cable, when it is paired with its gateway.
After that the chip speaks Volmandaat itself.

## What you give up

Read this first. Pico is weaker than every other Volmandaat profile, and the table shows where.

| | Every other Volmandaat device | A Pico device |
| --- | --- | --- |
| **If someone opens the device and reads its key** | They can use that device from then on. What they recorded earlier stays secret, because the keys of each session were thrown away. | They can also read **everything they ever recorded** from that device, and everything they record later. This is the main price. |
| **Who the device can prove itself to** | Anyone, with a signature. | Only its own gateway, which holds the same key. |
| **Who checks the rights** | The device itself checks every signed right. | The gateway checks them. The chip obeys whoever holds its key, inside limits that are fixed in its own program. |
| **Packets that arrive out of order** | Accepted within a window. | Refused. Pico is for one hop: a cable or one radio link. |

What stays the same:

- Nobody without the key can read a packet, change it, or play a recording again. A recording
  of yesterday opens nothing today, also after a power cut.
- A stranger who sends an opening packet cuts nothing off.
- One opened device exposes that device only, because every device has its own key.
- There is no public-key arithmetic, so nothing here can be broken by a quantum computer.
- Rights, signed limits, exactly-once and the log work as everywhere in Volmandaat. They live in the
  gateway.

**Use Pico** for a chip that cannot run anything stronger and that measures or switches something
small. Nobody should gain much by opening it with a soldering iron. Examples are a freezer
thermometer, a door contact, a pump or a light.

**Do not use Pico** for a 32-bit microcontroller, because that must use the Nano profile. Do not use
it either when recordings must stay secret for years even if a device is stolen, or when the device
must prove to others who it is.

## How it works

You pair the device once, over a cable on the bench. The gateway makes 32 random bytes (the key) and
8 random bytes (a label, not secret) and writes both into the device.

A session then costs two short packets and hardly any arithmetic:

```
gateway                                             device
open     0x50, label, 8 fresh random bytes   --->
         <---   0x51, label, 8 bytes that never repeat, proof     accept
data     0x53, counter, sealed Volmandaat message   --->
         <---   0x54, counter, sealed Volmandaat message                 data
```

Every packet is sealed with XChaCha20-Poly1305 under the installed key. That is a standard cipher,
the one in libsodium and Monocypher, and we use it as it is. We only decided how the nonce is put
together and when a new session replaces the old one. A nonce is a number that may be used once
only. Here it has 24 bytes: the gateway's 8 bytes, the device's 8 bytes, the packet type and the
counter. The device's 8 bytes are its boot counter and the number of the session since that boot, so
no nonce is ever used twice. The proof shows the gateway that the device holds the key and has seen
this opening packet.

Inside a data packet is an ordinary Volmandaat message of at most 128 bytes. The device knows `call`
and answers `result` or `error`, in whole numbers. It sends 187 tenths of a degree for 18.7.

Sizes: 18 + 34 bytes to open a session, 21 bytes around each message.

## Measured

The example device ([`c/examples/pico_freezer.c`](../c/examples/pico_freezer.c), a freezer
thermometer with an alarm limit) built as firmware for an **ATmega328P**: 32 kB of program
memory, 2 kB of RAM, 16 MHz. `make -C c avr-pico` repeats it (needs `gcc-avr`, `avr-libc`,
`simavr`).

| | Pico on the 8-bit chip | The Noise handshake on the same kind of chip |
| --- | --- | --- |
| Program memory | 24.8 kB of 32 kB, the whole firmware | 94 kB for the cryptography alone: does not fit |
| RAM | 0.6 kB fixed + at most 0.8 kB of stack, of 2 kB | 1.9 kB of stack for one signature check |
| Open a session | 9 ms | about 40 s |
| Request, act, answer | 30 ms | about the same, once a session exists |
| Bytes to open a session | 52 | 96 and more |

The times and the stack come from the simulator `simavr` running the same code on an ATmega1284P
(the same 8-bit core with more memory, because the test packets do not fit in 2 kB next to the
device). The sizes are for avr-gcc 7.3, and a newer compiler gives slightly other numbers. In that
run the chip got the packets that the Python reference made, and it answered each of them with
exactly the same bytes as the Python model of the device.

## Tested

| What | How much |
| --- | --- |
| The cipher is the published one | the test vectors of the XChaCha draft, in C and in Python. Python compared with libsodium and Monocypher on random input |
| C core (`make -C c test`) | 976 checks: every packet byte for byte as Python makes it, every single changed bit refused (and nothing changed by it), replays, out of order, other key, other boot, counter that went back, counters that end |
| Python (`tests/test_pico.py`) | 28 tests, the link and the tools on the gateway included |
| Python against C (`c/tests/test_differential.py`) | live sessions with either side in C. Damaged packets judged the same by both |
| Fuzzing (`c/fuzz/fuzz_pico.c`) | 14 million inputs in 4 minutes without a finding. Runs on every push |
| 8-bit build | the example device under `simavr` against the Python packets |
| Scenario 17 ([scenarios.md](scenarios.md)) | 13 checks, among them one that shows the price: with the key, a recorded request is read back |

The devices in these tests are simulated. No real chip has run this yet.

## If you build a Pico device

1. **Take care of the boot counter, because everything rests on it.** At power-up, read it from
   permanent memory, add one, store it and read it back. Answer nothing before that. Keep two
   copies, so that a power cut during the write leaves one good copy. Keep it next to the key, so
   that what erases one erases the other. If a value is ever used twice, recorded commands can be
   played again and the encryption of the device's answers breaks.
   [`c/tools/avr_pico.c`](../c/tools/avr_pico.c) shows it for EEPROM.
2. **Give each device its own key.** Never use one key for a batch.
3. **Put the hard limits in the program.** The example refuses an alarm limit warmer than -12.0
   degrees whatever the gateway asks. The gateway checks first, and the chip checks again.
4. **Pair on the bench**, over a cable, and switch off the chip's read-out (lock bits) if it
   has that.
5. **Keep the gateway's copy of the keys as you keep passwords**, and let the gateway remember the
   highest session number it has seen from each device. It then notices a counter that went back.
6. **When a device is lost or opened**, delete its key at the gateway. Nothing else needs to change.

## Use

Gateway, in Python:

```python
from volmandaat.pico import PicoLink, add_pico_tools, pair

kid, key = pair()                         # once; write both into the device over a cable
link = PicoLink(transport, kid, key)      # transport: send(packet), recv(timeout) -> packet
add_pico_tools(host, link, {
    "read":  {"to": "t", "doc": "Temperature of the freezer chest.", "scale": {"c": 0.1}},
    "alarm": {"to": "a", "doc": "Set the alarm limit.", "schema": "{c: num<-30..-12>}", "scale": {"c": 0.1}},
}, prefix="chest")
# tools for agents: chest.read, chest.alarm {c}, each behind signed rights like every Volmandaat tool
```

Device, in C (the whole API is a dozen small functions, see [`c/include/axl.h`](../c/include/axl.h)):

```c
axl_pico_device(&p, kid, key, boot);                 /* boot: see point 1 above */
if (axl_pico_accept(&p, pkt, n, out) == AXL_OK) send(out, AXL_PICO_ACCEPT);
else if (axl_pico_unseal(&p, pkt, n, pkt + 5, n, &len) == AXL_OK) {
    /* pkt + 5 now holds a Volmandaat message: axl_msg_decode, act, axl_msg_simple, axl_pico_seal */
}
```

## Where this is useful

- **Shops**: a thermometer in every freezer chest and cold counter for a few euros each, logging
  through one gateway into the self-checking register. Also door and lid contacts, and the light and
  the buzzer of an alarm. The limits in the example are example values and not the legal ones.
- **Buildings and farms**: pumps, valves, soil and water sensors on a cable or one radio hop.
- **Workshops and classrooms**: anything built on an Arduino-class board.

## Not done yet

- A run on a real chip (an Arduino Uno is enough).
- Code for the serial framing (packets over a UART need a length and a checksum, and the example
  firmware uses one length byte).
- Forward secrecy per boot, by moving the key one step forward at every start. The device already
  writes its boot counter then. We still have to find out what must happen when the gateway and the
  device are no longer at the same step.
- Changing a key without a cable.
- A review by someone outside the project. Until then: use at your own risk
  ([DISCLAIMER](../DISCLAIMER.md)).
