"""Volmandaat in front of equipment that will never run Volmandaat itself.

A 1990s controller, a shop scale with a serial plug, an 8-bit board: none of them has the memory
for public-key cryptography, and their programs cannot be changed. They do not need to. An
adapter (a Raspberry Pi, an old PC, a 3-euro chip running the C core) sits on the last metre of
cable, speaks the device's own protocol on one side and Volmandaat on the other. Rights, signed limits,
exactly-once, outside text as data and the log all live in the adapter; the old device keeps
doing what it has always done.

Two protocols cover most of what is still in service:

    Modbus RTU (1979)    controllers, drives, meters, ovens, cold rooms: registers over RS-485/RS-232
    lines of text        scales, tills, label printers, lab instruments: a command, an answer

    bus = ModbusRtu(serial.Serial("/dev/ttyUSB0", 9600, timeout=1), unit=1)      # pyserial, optional
    add_modbus_tools(host, bus, {"room_c": {"addr": 0, "table": "input", "scale": 0.1, "signed": True},
                                 "setpoint_c": {"addr": 10, "scale": 0.1, "signed": True, "min": 0, "max": 8}},
                     prefix="cold")
    # tools: cold.read {points?: list<text>}, cold.set.setpoint_c {value: num<0..8>}

What the adapter never does: pass on an answer whose checksum is wrong, write to a point that
was not declared writable, or offer a tool that sends raw frames. The cable between adapter and
device is not encrypted: keep it short and inside the cabinet.

Only the standard library is needed. Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import re
import threading
import time

__all__ = ["LegacyError", "LineDevice", "ModbusRtu", "add_line_tool", "add_modbus_tools", "crc16"]

MODBUS_ERRORS = {1: "illegal function", 2: "illegal data address", 3: "illegal data value",
                 4: "device failure", 5: "acknowledge", 6: "device busy"}


class LegacyError(Exception):
    """The old device gave no answer, a damaged answer, or said no."""


def crc16(data):
    """CRC-16/MODBUS (polynomial 0xA001 reflected, start 0xFFFF)."""
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


class ModbusRtu:
    """Modbus RTU master over anything with write() and read() (pyserial's Serial, car.SocketPort).

    Supports reading holding registers (function 3) and input registers (4) and writing one
    holding register (6). A reply with a wrong checksum, the wrong station or the wrong function
    raises LegacyError; nothing of it is returned."""

    def __init__(self, port, unit=1, timeout=2.0):
        if not 1 <= unit <= 247:
            raise ValueError("a Modbus station number is 1..247")
        self.port, self.unit, self.timeout = port, unit, timeout
        self.frames = 0           # frames put on the wire, for the numbers of a test
        self._lock = threading.Lock()  # one question on the cable at a time: an answer does not say to which

    def _read(self, n):
        buf, deadline = bytearray(), time.monotonic() + self.timeout
        while len(buf) < n:
            chunk = self.port.read(n - len(buf))
            if chunk:
                buf += chunk
            elif time.monotonic() > deadline:
                raise LegacyError("the device did not answer in time")
        return bytes(buf)

    def _ask(self, function, body, reply_len):
        with self._lock:
            return self._exchange(function, body, reply_len)

    def _exchange(self, function, body, reply_len):
        frame = bytes([self.unit, function]) + body
        getattr(self.port, "reset_input_buffer", lambda: None)()      # drop chatter left on the line
        self.port.write(frame + crc16(frame).to_bytes(2, "little"))
        self.frames += 1
        head = self._read(2)
        rest = self._read(3 if head[1] & 0x80 else reply_len - 2)
        reply = head + rest
        if crc16(reply[:-2]) != int.from_bytes(reply[-2:], "little"):
            raise LegacyError("damaged answer from the device (checksum)")
        if reply[0] != self.unit or reply[1] & 0x7F != function:
            raise LegacyError("answer from another station or to another question")
        if reply[1] & 0x80:
            raise LegacyError("the device refused: " + MODBUS_ERRORS.get(reply[2], f"code {reply[2]}"))
        return reply[2:-2]

    def read(self, addr, count=1, table="holding"):
        """count registers from addr as unsigned 16-bit numbers. table: 'holding' or 'input'."""
        if not (0 <= addr <= 0xFFFF and 1 <= count <= 125):
            raise ValueError("address 0..65535, 1..125 registers")
        function = {"holding": 3, "input": 4}[table]
        data = self._ask(function, addr.to_bytes(2, "big") + count.to_bytes(2, "big"), 5 + 2 * count)
        if data[0] != 2 * count or len(data) != 1 + 2 * count:
            raise LegacyError("the device answered with another number of registers")
        return [int.from_bytes(data[i:i + 2], "big") for i in range(1, len(data), 2)]

    def write(self, addr, value):
        """Write one holding register (0..65535). The device must echo the request."""
        if not (0 <= addr <= 0xFFFF and 0 <= value <= 0xFFFF):
            raise ValueError("address and value are 0..65535")
        body = addr.to_bytes(2, "big") + value.to_bytes(2, "big")
        if self._ask(6, body, 8) != body:
            raise LegacyError("the device did not confirm the value")


def _from_register(raw, point):
    if point.get("signed") and raw >= 0x8000:
        raw -= 0x10000
    scale = point.get("scale", 1)
    return raw if scale == 1 else round(raw * scale, 6)


def _to_register(value, point):
    scale = point.get("scale", 1)
    exact = value / scale
    raw = round(exact)
    # a rounded value is not the one that was asked for and approved; what a reading shows (rounded to
    # six decimals) names one register value, so that can be written back
    if abs(exact - raw) > 1e-6 and _from_register(raw & 0xFFFF, point) != value:
        raise LegacyError(f"the value must be a multiple of {scale}")
    low, high = (-0x8000, 0x7FFF) if point.get("signed") else (0, 0xFFFF)
    if not low <= raw <= high:
        raise LegacyError("the value does not fit the device's register")
    return raw & 0xFFFF


def add_modbus_tools(host, bus, points, prefix="plc"):
    """Offer named registers of a Modbus device as tools on a ToolHost.

    points: name -> {"addr": int, "table": "holding"|"input", "scale": number, "signed": bool,
                     "min": number, "max": number}
    A point with "min" and "max" on the holding table can be written, each through its own tool
    <prefix>.set.<name> {value: num<min..max>}, so a right can name exactly the points it covers.
    <prefix>.read {points?: [names]} reads the named points (all when left out)."""
    from .bridge import ToolFailure

    for name, p in points.items():
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,30}", name):
            raise ValueError(f"point name {name!r}: lower-case letters, digits and _")
        if "min" in p and p.get("table", "holding") != "holding":
            raise ValueError(f"point {name!r}: only holding registers can be written")

    def read(args):
        names = args.get("points") or list(points)
        unknown = [n for n in names if n not in points]
        if unknown:
            raise ToolFailure("unknown point: " + ", ".join(unknown))
        try:
            return {n: _from_register(bus.read(points[n]["addr"], 1, points[n].get("table", "holding"))[0],
                                      points[n]) for n in names}
        except LegacyError as e:
            raise ToolFailure(str(e)) from None

    def setter(name, p):
        def run(args):
            try:
                bus.write(p["addr"], _to_register(args["value"], p))
            except LegacyError as e:
                raise ToolFailure(str(e)) from None
            return {name: args["value"]}
        return run

    host.add_tool(f"{prefix}.read", "Read named values of the device: " + ", ".join(points) + ".",
                  "{points?: list<text<1..31>, 1..64>}", read)
    for name, p in points.items():
        if "min" in p and "max" in p:
            host.add_tool(f"{prefix}.set.{name}", f"Set {name} (allowed {p['min']} to {p['max']}).",
                          f"{{value: num<{p['min']}..{p['max']}>}}", setter(name, p))
    return host


class LineDevice:
    """A device that takes a command line and answers with one line (scales, tills, instruments)."""

    def __init__(self, port, end=b"\r\n", timeout=2.0, max_line=256):
        self.port, self.end, self.timeout, self.max_line = port, end, timeout, max_line
        self.lines = 0
        self._lock = threading.Lock()  # one command at a time: an answer does not say to which

    def ask(self, command):
        if any(ord(c) < 0x20 or ord(c) > 0x7E for c in command):
            raise ValueError("a command is one line of plain ASCII")
        with self._lock:
            return self._exchange(command)

    def _exchange(self, command):
        getattr(self.port, "reset_input_buffer", lambda: None)()
        self.port.write(command.encode("ascii") + self.end)
        self.lines += 1
        buf, deadline = bytearray(), time.monotonic() + self.timeout
        while not buf.endswith(self.end):
            chunk = self.port.read(1)
            if chunk:
                buf += chunk
                if len(buf) > self.max_line:
                    raise LegacyError("the device sent a line that is too long")
            elif time.monotonic() > deadline:
                raise LegacyError("the device did not answer in time")
        return buf[:-len(self.end)].decode("ascii", "replace")


_WORD = re.compile(r"[A-Za-z0-9_.+-]{1,32}")


def add_line_tool(host, name, doc, device, command, pattern, numbers=(), plain=()):
    """Offer one fixed command of a line device as a tool without arguments.

    pattern is a regular expression with named groups for the answer line. Groups listed in
    numbers come back as numbers. Groups listed in plain come back as short code words (letters,
    digits and _ . + -, at most 32). Every other group comes back as outside text (untrusted):
    whatever a display or a keypad produced is data, never an instruction. An answer that does
    not match the pattern is an error; it is not passed on."""
    from .bridge import ToolFailure, _AxlValue

    rx = re.compile(pattern)

    def run(_args):
        try:
            line = device.ask(command)
        except LegacyError as e:
            raise ToolFailure(str(e)) from None
        found = rx.fullmatch(line)
        if not found:
            raise ToolFailure("the device gave an answer the adapter does not know")
        out = _AxlValue()
        for key, value in found.groupdict().items():
            value = (value or "").strip()
            try:
                if key in numbers:
                    out[key] = float(value) if "." in value else int(value)
                elif key in plain:
                    if not _WORD.fullmatch(value):
                        raise ValueError
                    out[key] = value
                else:
                    out[key] = {"$untrusted": value}
            except ValueError:
                raise ToolFailure("the device gave an answer the adapter does not know") from None
        return out

    host.add_tool(name, doc, "{}", run)
    return host
