"""In-memory stand-ins for old equipment and cars, used by scenarios.py and the tests.

They play the far end of a cable: an ELM327-type OBD-II adapter with a car behind it, a Modbus
RTU controller, a shop scale with a serial plug. They answer byte for byte the way the real
things do, so the adapters in volmandaat/car.py and volmandaat/legacy.py run unchanged against them. They are
stand-ins: no real car, controller or scale is involved, and the cars below are not recordings
of real vehicles. Brand, year and bus type are typical for the period and chosen so that every
OBD-II variant occurs; the values are examples.

Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
from volmandaat.legacy import crc16

# The fifteen best-selling makes in Belgium in 2025 (FEBIAC registrations) and five more from the
# worldwide top ten. proto: 1 J1850 PWM, 3 ISO 9141-2, 4/5 KWP2000 (all before CAN), 6..9 CAN.
# gateway: a secure gateway that lets diagnostics be read but refuses to erase without the
# maker's own authentication. obd False: no standard OBD-II answers on the socket.
CARS = [
    {"make": "BMW", "year": 2019, "fuel": "diesel", "proto": "6", "gateway": False, "stored": ["P2463"]},
    {"make": "Volkswagen", "year": 2003, "fuel": "petrol", "proto": "5", "gateway": False, "stored": ["P0301", "P0171"],
     "pending": ["P0420"]},
    {"make": "Mercedes-Benz", "year": 2021, "fuel": "diesel", "proto": "6", "gateway": True, "stored": ["P20E8"]},
    {"make": "Audi", "year": 2024, "fuel": "petrol", "proto": "6", "gateway": True},
    {"make": "Dacia", "year": 2022, "fuel": "petrol", "proto": "6", "gateway": True, "stored": ["P0130"]},
    {"make": "Renault", "year": 2001, "fuel": "petrol", "proto": "3", "gateway": False,
     "stored": ["P0115", "P0135", "P0325", "P0340"]},
    {"make": "Peugeot", "year": 2006, "fuel": "diesel", "proto": "4", "gateway": False},
    {"make": "Toyota", "year": 2016, "fuel": "hybrid", "proto": "6", "gateway": False, "stored": ["P0A80"]},
    {"make": "Skoda", "year": 2012, "fuel": "diesel", "proto": "6", "gateway": False, "stored": ["P0401", "U0100", "B1000"]},
    {"make": "Volvo", "year": 2023, "fuel": "hybrid", "proto": "6", "gateway": True},
    {"make": "Kia", "year": 2018, "fuel": "petrol", "proto": "6", "gateway": False},
    {"make": "Hyundai", "year": 2022, "fuel": "electric", "proto": "6", "gateway": True},
    {"make": "Ford", "year": 2002, "fuel": "petrol", "proto": "1", "gateway": False, "stored": ["P0133"]},
    {"make": "Citroen", "year": 2015, "fuel": "diesel", "proto": "6", "gateway": False},
    {"make": "Tesla", "year": 2023, "fuel": "electric", "proto": "6", "gateway": True, "obd": False},
    {"make": "BYD", "year": 2025, "fuel": "electric", "proto": "6", "gateway": True},
    {"make": "Honda", "year": 2017, "fuel": "petrol", "proto": "7", "gateway": False, "pending": ["C1234"]},
    {"make": "Nissan", "year": 2014, "fuel": "petrol", "proto": "6", "gateway": False},
    {"make": "Chevrolet", "year": 2009, "fuel": "petrol", "proto": "8", "gateway": False},
    {"make": "Geely", "year": 2025, "fuel": "hybrid", "proto": "6", "gateway": True},
]


def _pct(x):
    """A percentage as one OBD byte carries it (steps of 100/255), rounded as the adapter reports it."""
    return round(round(x * 255 / 100) * 100 / 255, 1)


def car_values(car, n):
    """Example dashboard values for a stand-in car: parked, ignition on, engine off."""
    v = {"speed_kmh": 0, "battery_v": round(12.4 + (n % 5) / 10, 1), "outside_c": 6 + n % 9}
    if car["fuel"] != "electric":
        v.update(rpm=0, coolant_c=18 + n * 3, fuel_pct=_pct(20 + n * 13 % 70))
    if car["fuel"] == "hybrid":
        v["hybrid_battery_pct"] = _pct(55 + n)
    if car["year"] >= 2020:                                   # the odometer question exists on recent cars only
        v["odometer_km"] = 4000.0 + (2026 - car["year"]) * 11000 + n * 137.5
    return v


_ENC = {"coolant_c": (0x05, 1, lambda x: x + 40), "rpm": (0x0C, 2, lambda x: int(x * 4)),
        "speed_kmh": (0x0D, 1, int), "fuel_pct": (0x2F, 1, lambda x: round(x * 255 / 100)),
        "battery_v": (0x42, 2, lambda x: round(x * 1000)), "outside_c": (0x46, 1, lambda x: x + 40),
        "hybrid_battery_pct": (0x5B, 1, lambda x: round(x * 255 / 100)),
        "odometer_km": (0xA6, 4, lambda x: round(x * 10))}


def _dtc_bytes(code):
    return bytes([("PCBU".index(code[0]) << 6) | (int(code[1], 16) << 4) | int(code[2], 16), int(code[3:], 16)])


class SimElm327:
    """An ELM327 adapter with one stand-in car behind it. Use it as the port of volmandaat.car.Elm327."""

    def __init__(self, car, n=0, vin=None, wrong_echo=()):
        self.car, self.values = car, car_values(car, n)
        self.stored, self.pending = list(car.get("stored", [])), list(car.get("pending", []))
        self.vin = vin or f"AXLTESTCAR{n + 1:07d}"
        self.wrong_echo = set(wrong_echo)       # PIDs answered with a wrong service byte (seen in the field)
        self.echo, self.searched = True, False
        self.lines_in, self.erased = [], 0
        self._in, self._out = bytearray(), bytearray()

    # -- port -------------------------------------------------------------------------

    def write(self, data):
        self._in += data
        while b"\r" in self._in:
            line, _, rest = bytes(self._in).partition(b"\r")
            self._in = bytearray(rest)
            text = line.decode("ascii", "replace").strip().upper()
            self.lines_in.append(text)
            reply = self._answer(text)
            self._out += ((text + "\r") if self.echo else "").encode() + reply.encode() + b"\r\r>"

    def read(self, n=1):
        out = bytes(self._out[:n])
        del self._out[:n]
        return out

    def reset_input_buffer(self):
        self._out.clear()

    # -- adapter and car --------------------------------------------------------------

    @property
    def can(self):
        return self.car["proto"] in "6789"

    def _answer(self, text):
        if text.startswith("AT"):
            return self._at(text[2:].replace(" ", ""))
        try:
            req = bytes.fromhex(text)
        except ValueError:
            return "?"
        if not req:
            return "?"
        prefix = "" if self.searched else "SEARCHING...\r"
        self.searched = True
        if not self.car.get("obd", True):
            return prefix + "UNABLE TO CONNECT"
        return prefix + self._obd(req)

    def _at(self, cmd):
        if cmd == "Z":
            self.echo, self.searched = True, False
            return "\rELM327 v1.5"
        if cmd == "E0":
            self.echo = False
            return "OK"
        if cmd in ("L0", "S0", "H0", "SP0"):
            return "OK"
        if cmd == "DPN":
            return "A" + self.car["proto"]
        if cmd == "RV":
            return f"{self.values['battery_v']:.1f}V"
        return "?"

    def _supported(self):
        pids = {_ENC[k][0] for k in self.values} | {0x01}
        return pids

    def _obd(self, req):
        service, pid = req[0], (req[1] if len(req) > 1 else None)
        if service == 1 and pid is not None:
            sup = self._supported()
            if pid % 0x20 == 0:
                if pid and not any(p > pid for p in sup):
                    return "NO DATA"
                bits = sum(1 << (31 - i) for i in range(32) if pid + i + 1 in sup)
                if any(p > pid + 0x20 for p in sup):
                    bits |= 1
                lines = [self._line(b"\x41" + bytes([pid]) + bits.to_bytes(4, "big"))]
                if self.can and pid == 0:                        # a second control unit (gearbox) answers too
                    lines.append(self._line(b"\x41\x00\x80\x00\x00\x00"))
                return "\r".join(lines)
            if pid == 1:
                lamp = 0x80 if self.stored else 0
                return self._line(bytes([0x41, 1, lamp | len(self.stored), 0x07, 0xE5, 0x00]))
            for name, (p, size, enc) in _ENC.items():
                if p == pid and name in self.values:
                    sid = 0x61 if pid in self.wrong_echo else 0x41
                    return self._line(bytes([sid, pid]) + int(enc(self.values[name])).to_bytes(size, "big"))
            return "NO DATA"
        if service in (3, 7) and pid is None:
            return self._codes(service + 0x40, self.stored if service == 3 else self.pending)
        if service == 9 and pid == 2:
            v = self.vin.encode()
            if self.can:
                return self._line(b"\x49\x02\x01" + v)
            padded = b"\x00\x00\x00" + v                         # five messages of four characters
            return "\r".join((b"\x49\x02" + bytes([i + 1]) + padded[4 * i:4 * i + 4]).hex().upper()
                             for i in range(5))
        if service == 4 and pid is None:
            if self.car["gateway"]:
                return "7F0433"                                  # security access denied
            if self.values.get("rpm", 0) > 0 or self.values["speed_kmh"] > 0:
                return "7F0422"                                  # conditions not correct
            self.stored, self.pending = [], []
            self.erased += 1
            return "44"
        if service in (8, 0x10, 0x27, 0x2E, 0x31):               # actuator tests and the maker's own diagnostics
            return "7F%02X11" % service
        return "NO DATA"

    def _codes(self, sid, codes):
        raw = b"".join(_dtc_bytes(c) for c in codes)
        if self.can:
            return self._line(bytes([sid, len(codes)]) + raw)
        if not codes:
            return "NO DATA"
        raw += b"\x00" * (-len(raw) % 6)
        return "\r".join((bytes([sid]) + raw[i:i + 6]).hex().upper() for i in range(0, len(raw), 6))

    def _line(self, payload):
        """One answer as the adapter prints it. A CAN answer over 7 bytes comes in numbered parts."""
        if not self.can or len(payload) <= 7:
            return payload.hex().upper()
        parts, rest, i = [payload[:6]], payload[6:], 1
        while rest:
            parts.append(rest[:7].ljust(7, b"\x00"))
            rest = rest[7:]
        out = [f"{len(payload):03X}"]
        for i, p in enumerate(parts):
            out.append(f"{i % 16:X}: {p.hex().upper()}")
        return "\r".join(out)


class SimModbus:
    """A Modbus RTU controller on a serial line: holding and input registers, as a port object."""

    def __init__(self, unit=1, holding=None, inputs=None, read_only=()):
        self.unit, self.holding, self.inputs = unit, dict(holding or {}), dict(inputs or {})
        self.read_only = set(read_only)
        self.frames, self.writes, self.bytes = 0, [], 0
        self.damage_next = False                 # flip one bit in the next answer (noise on the line)
        self._out = bytearray()

    def write(self, frame):
        self.frames += 1
        self.bytes += len(frame)
        if len(frame) < 8 or crc16(frame[:-2]) != int.from_bytes(frame[-2:], "little") or frame[0] != self.unit:
            return                                               # a real station stays silent
        fn, addr, val = frame[1], int.from_bytes(frame[2:4], "big"), int.from_bytes(frame[4:6], "big")
        if fn in (3, 4):
            table = self.holding if fn == 3 else self.inputs
            if any(addr + i not in table for i in range(val)):
                body = bytes([self.unit, fn | 0x80, 2])
            else:
                body = bytes([self.unit, fn, 2 * val]) + b"".join(table[addr + i].to_bytes(2, "big")
                                                                  for i in range(val))
        elif fn == 6:
            if addr not in self.holding or addr in self.read_only:
                body = bytes([self.unit, fn | 0x80, 2])
            else:
                self.holding[addr] = val
                self.writes.append((addr, val))
                body = frame[:6]
        else:
            body = bytes([self.unit, fn | 0x80, 1])
        reply = bytearray(body + crc16(body).to_bytes(2, "little"))
        if self.damage_next:
            reply[3 if len(reply) > 5 else 2] ^= 0x10
            self.damage_next = False
        self.bytes += len(reply)
        self._out += reply

    def read(self, n=1):
        out = bytes(self._out[:n])
        del self._out[:n]
        return out

    def reset_input_buffer(self):
        self._out.clear()


class SimScale:
    """A counter scale with a serial plug: 'W' asks the weight, 'D' the text on its display."""

    def __init__(self, kg=1.250, display="READY"):
        self.kg, self.display, self.stable = kg, display, True
        self.error = None                        # set to a text to make the scale answer with a fault code
        self.commands = []
        self._in, self._out = bytearray(), bytearray()

    def write(self, data):
        self._in += data
        while b"\r\n" in self._in:
            line, _, rest = bytes(self._in).partition(b"\r\n")
            self._in = bytearray(rest)
            cmd = line.decode("ascii", "replace")
            self.commands.append(cmd)
            if self.error:
                reply = self.error
            elif cmd == "W":
                reply = f"{'ST' if self.stable else 'US'},GS,{self.kg:8.3f}kg"
            elif cmd == "D":
                reply = "DISP," + self.display
            else:
                reply = "ERR"
            self._out += reply.encode("ascii", "replace") + b"\r\n"

    def read(self, n=1):
        out = bytes(self._out[:n])
        del self._out[:n]
        return out

    def reset_input_buffer(self):
        self._out.clear()


# ---- a Pico device (8-bit chip with an installed key) and the wire to it --------------------------

def sim_freezer(kid, key, boot, state):
    """A freezer thermometer on an 8-bit chip, as c/examples/pico_freezer.c: it knows "t" (read)
    and "a" (set the alarm limit, which its own program keeps between -30.0 and -12.0 degrees).
    state: {"c": tenths of a degree, "door": 0 or 1, "alarm": tenths, "name": text on its label}."""
    from volmandaat.pico import PicoDevice

    def read(_args):
        return {"c": state["c"], "door": state["door"], "name": state["name"]}

    def alarm(args):
        c = args.get("c")
        if set(args) != {"c"} or isinstance(c, bool) or not isinstance(c, int) or not -300 <= c <= -120:
            raise ValueError("outside what this device allows")
        state["alarm"] = c
        return {"c": c}

    return PicoDevice(kid, key, boot, {"t": read, "a": alarm})


class PicoLine:
    """The wire or radio between a gateway and a Pico device, with someone listening on it.

    heard: every packet that passed, as (direction, bytes). damage_next flips one bit of the next
    packet towards the device; cut = True makes the device unreachable (a pulled plug)."""

    def __init__(self, device):
        self.device, self.queue, self.heard = device, [], []
        self.cut = self.damage_next = False

    def send(self, packet):
        self.heard.append(("down", bytes(packet)))
        if self.cut:
            return
        if self.damage_next:
            self.damage_next = False
            packet = packet[:7] + bytes([packet[7] ^ 0x10]) + packet[8:]
        reply = self.device.handle(packet)
        if reply:
            self.heard.append(("up", reply))
            self.queue.append(reply)

    def recv(self, timeout=0):
        return self.queue.pop(0) if self.queue else None

    def inject(self, packet):
        """A stranger on the line plays a packet to the device; returns what the device answers."""
        return self.device.handle(packet)
