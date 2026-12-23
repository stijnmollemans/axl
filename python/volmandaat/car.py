"""Volmandaat in front of a car: the dashboard values every car has to give, through an OBD-II adapter.

Every petrol car first registered in the EU since 2001 and every diesel since 2004 answers the
same diagnostic questions on the 16-pin socket under the steering wheel (EOBD, SAE J1979 /
ISO 15031-5): speed, engine speed, temperatures, fuel level, fault codes, the vehicle number.
An ELM327-type adapter (serial, Bluetooth or Wi-Fi) turns those into lines of text and speaks
all five wire protocols, from the slow K-line of a 2001 car to CAN.

This module is the car side of a Volmandaat adapter: it asks the questions, checks every answer and
offers four tools on a ToolHost. The car itself is not changed and learns nothing about Volmandaat.

    car.read.dashboard         the values the instrument cluster shows
    car.read.faults            stored and pending fault codes
    car.id.vin                 the vehicle identification number (personal data)
    car.service.clear_faults   erase the fault memory, never while driving

The names are grouped so that a right can cover reading ("car.read.*") without the vehicle
number or the eraser.

What the adapter never does: guess. A value the car does not report is null. An answer that
does not echo the question is dropped. Text from the adapter or the car never ends up in an
answer or an error: values are numbers, codes and a checked vehicle number, errors are fixed
sentences. There is no tool that passes raw commands on, so a caller cannot reach actuator
tests or the manufacturer's own diagnostics (UDS) through it.

    port = SocketPort(socket.create_connection(("192.168.0.10", 35000)))   # Wi-Fi adapter
    port = serial.Serial("/dev/rfcomm0", 38400, timeout=1)                 # pyserial, optional
    add_car_tools(host, Elm327(port))

    python -m volmandaat.car 192.168.0.10:35000      # read-only: print the dashboard as JSON

Only the standard library is needed. Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import json
import re
import socket
import threading
import sys
import time

__all__ = ["CarError", "Elm327", "SocketPort", "add_car_tools", "decode_dtc", "read_dashboard"]

PROTOCOLS = {
    "1": "SAE J1850 PWM (41.6 kbit/s)", "2": "SAE J1850 VPW (10.4 kbit/s)",
    "3": "ISO 9141-2 (K-line, 10.4 kbit/s)", "4": "ISO 14230-4 KWP2000 (K-line, slow init)",
    "5": "ISO 14230-4 KWP2000 (K-line, fast init)", "6": "ISO 15765-4 CAN (11 bit, 500 kbit/s)",
    "7": "ISO 15765-4 CAN (29 bit, 500 kbit/s)", "8": "ISO 15765-4 CAN (11 bit, 250 kbit/s)",
    "9": "ISO 15765-4 CAN (29 bit, 250 kbit/s)", "A": "SAE J1939 CAN (29 bit, 250 kbit/s)",
}

# name: (PID of service 01, data bytes, decoder). SAE J1979 / ISO 15031-5.
PIDS = {
    "coolant_c": (0x05, 1, lambda d: d[0] - 40),
    "rpm": (0x0C, 2, lambda d: (256 * d[0] + d[1]) / 4),
    "speed_kmh": (0x0D, 1, lambda d: d[0]),
    "fuel_pct": (0x2F, 1, lambda d: round(d[0] * 100 / 255, 1)),
    "battery_v": (0x42, 2, lambda d: (256 * d[0] + d[1]) / 1000),
    "outside_c": (0x46, 1, lambda d: d[0] - 40),
    "hybrid_battery_pct": (0x5B, 1, lambda d: round(d[0] * 100 / 255, 1)),
    "odometer_km": (0xA6, 4, lambda d: int.from_bytes(d, "big") / 10),
}
STATUS_PID = 0x01  # byte A: bit 7 = warning lamp (MIL) on, bits 0..6 = number of stored fault codes

# negative answers of the car (ISO 14229-1 response codes that occur on OBD services)
REFUSALS = {0x11: "service not supported", 0x12: "sub-function not supported", 0x22: "conditions not correct",
            0x31: "request out of range", 0x33: "security access denied", 0x78: "response pending"}

_HEX = re.compile(r"^[0-9A-F]+$")
_VIN = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")
_ADAPTER_SAYS = ("NO DATA", "UNABLE TO CONNECT", "CAN ERROR", "BUS ERROR", "BUS BUSY", "BUS INIT", "DATA ERROR",
                 "BUFFER FULL", "FB ERROR", "ERR", "STOPPED", "LV RESET", "ACT ALERT", "?")


class CarError(Exception):
    """The adapter or the car did not give a usable answer."""


class SocketPort:
    """A TCP connection (Wi-Fi adapter, serial-to-Ethernet box) with the read/write of a serial port."""

    def __init__(self, sock, timeout=1.0):
        self.sock = sock
        sock.settimeout(timeout)

    def write(self, data):
        self.sock.sendall(data)

    def read(self, n=1):
        try:
            return self.sock.recv(n)
        except socket.timeout:                           # TimeoutError itself from Python 3.10
            return b""

    def reset_input_buffer(self):
        """Throw away bytes that arrived late (an answer to an earlier, timed-out question)."""
        timeout = self.sock.gettimeout()
        self.sock.settimeout(0)
        try:
            while self.sock.recv(4096):
                pass
        except (BlockingIOError, socket.timeout, InterruptedError):
            pass
        finally:
            self.sock.settimeout(timeout)

    def close(self):
        self.sock.close()


def decode_dtc(hi, lo):
    """Two bytes of SAE J2012 to the code on the garage's screen: 0x03 0x01 -> P0301, 0xC1 0x00 -> U0100."""
    return "PCBU"[hi >> 6] + f"{(hi >> 4) & 3:X}{hi & 15:X}{lo:02X}"


class Elm327:
    """The text protocol of an ELM327-type OBD-II adapter over anything with write() and read().

    port.read(n) returns up to n bytes, and b"" when nothing came within its own timeout
    (pyserial's Serial with a timeout behaves like this, and so does SocketPort)."""

    MAX_REPLY = 4096

    def __init__(self, port, timeout=10.0):
        self.port, self.timeout = port, timeout
        self._one = threading.Lock()  # a question and its answer belong together: one caller at a time
        self.protocol = None      # one of PROTOCOLS' keys once the car answered
        self.adapter = None
        self.requests = 0         # questions put to the car, for the numbers of a test
        self._supported = None

    # -- adapter ----------------------------------------------------------------------

    def command(self, text):
        """Send one line, return the answer lines (without echo, prompt and 'SEARCHING...')."""
        with self._one:
            return self._command(text)

    def _command(self, text):
        getattr(self.port, "reset_input_buffer", lambda: None)()      # nothing stale may pass for this answer
        self.port.write(text.encode("ascii") + b"\r")
        buf, deadline = bytearray(), time.monotonic() + self.timeout
        while not buf.endswith(b">"):
            chunk = self.port.read(256)
            if chunk:
                buf += chunk
                if len(buf) > self.MAX_REPLY:
                    raise CarError("the adapter sent more than it should; stopped reading")
            elif time.monotonic() > deadline:
                raise CarError("the adapter did not answer in time")
        lines = [ln.strip() for ln in buf[:-1].decode("ascii", "replace").replace("\n", "\r").split("\r")]
        return [ln for ln in lines if ln and ln != text and not ln.startswith("SEARCHING")]

    def start(self):
        """Reset the adapter, switch off everything that decorates answers, find the car's protocol."""
        self.adapter = re.sub(r"[^A-Za-z0-9 .]", "", " ".join(self.command("ATZ")))[:24] or None
        for at in ("ATE0", "ATL0", "ATS0", "ATH0", "ATSP0"):
            if self.command(at)[-1:] != ["OK"]:
                raise CarError(f"the adapter did not accept {at}")
        self._supported = None
        self.supported()
        answer = "".join(self.command("ATDPN")).lstrip("A")[:1] or "?"   # "A6" = found automatically, number 6
        if answer not in PROTOCOLS:
            raise CarError("the adapter did not name the car's protocol")
        self.protocol = answer
        return self

    @property
    def can(self):
        return self.protocol in ("6", "7", "8", "9")

    # -- car --------------------------------------------------------------------------

    def request(self, service, pid=None):
        """Ask one OBD question. Returns the data of every control unit that answered correctly:
        a list of byte strings without the echoed service and PID. An empty list means 'no data'."""
        question = f"{service:02X}" + ("" if pid is None else f"{pid:02X}")
        self.requests += 1
        lines = self.command(question)
        for ln in lines:
            said = next((w for w in _ADAPTER_SAYS if ln.startswith(w)), None)
            if said in ("NO DATA", "?"):
                return []
            if said:                                            # only the known words, never the adapter's own text
                raise CarError(f"no answer from the car ({said.lower()})")
        echo = bytes([service + 0x40]) + (b"" if pid is None else bytes([pid]))
        out = []
        for frame in self._frames(lines):
            if frame[:1] == b"\x7f" and len(frame) >= 3 and frame[1] == service:
                if frame[2] == 0x78:
                    continue                                    # "wait", the real answer follows
                why = REFUSALS.get(frame[2], f"code 0x{frame[2]:02X}")
                raise CarError(f"the car refused: {why}")
            if frame[:len(echo)] == echo:                       # anything else is not an answer to this question
                out.append(frame[len(echo):])
        return out

    @staticmethod
    def _frames(lines):
        """Answer lines to messages. A long CAN answer comes as a length line and numbered parts."""
        frames, parts, want = [], None, 0
        for ln in lines:
            ln = ln.replace(" ", "")
            if len(ln) == 3 and _HEX.match(ln):                  # "014": a multi-part answer of 0x14 bytes
                parts, want = bytearray(), int(ln, 16)
                frames.append(parts)
                continue
            head, sep, body = ln.partition(":")
            if sep and parts is not None and len(head) == 1:
                if _HEX.match(body) and len(body) % 2 == 0:
                    parts += bytes.fromhex(body)
                    del parts[want:]                             # the last part is padded
                continue
            if _HEX.match(ln) and len(ln) % 2 == 0:
                frames.append(bytes.fromhex(ln))
        return [bytes(f) for f in frames if f]

    def supported(self):
        """The set of service-01 PIDs the car says it has (bitmaps at 00, 20, 40, ...)."""
        if self._supported is None:
            found, base = set(), 0
            while base <= 0xE0:
                answers = [a for a in self.request(1, base) if len(a) >= 4]
                if not answers:
                    break
                bits = 0
                for a in answers:                                # several control units: any of them counts
                    bits |= int.from_bytes(a[:4], "big")
                found |= {base + i + 1 for i in range(32) if bits >> (31 - i) & 1}
                if base + 0x20 not in found:
                    break
                base += 0x20
            self._supported = found
        return self._supported

    def value(self, name):
        """One dashboard value, or None when the car does not report it. Never an estimate."""
        pid, size, decode = PIDS[name]
        if pid not in self.supported():
            return None
        for data in self.request(1, pid):
            if len(data) >= size:
                return decode(data[:size])
        return None

    def status(self):
        """(warning lamp on, number of stored fault codes), or (None, None)."""
        if STATUS_PID in self.supported():
            for data in self.request(1, STATUS_PID):
                if data:
                    return bool(data[0] & 0x80), data[0] & 0x7F
        return None, None

    def faults(self, service=3):
        """Fault codes of service 03 (stored), 07 (pending) or 0A (permanent), sorted, without doubles."""
        codes = set()
        for data in self.request(service):
            if self.can and data:
                data = data[1:]                                  # on CAN the first byte is the count
            for i in range(0, len(data) - 1, 2):
                if data[i] or data[i + 1]:                       # 0000 is padding
                    codes.add(decode_dtc(data[i], data[i + 1]))
        return sorted(codes)

    def vin(self):
        """The 17 characters of the vehicle identification number, or None."""
        chars = bytearray()
        for data in self.request(9, 2):
            chars += bytes(b for b in data[1:] if 0x20 < b < 0x7F)   # byte 0 counts the items or messages
        vin = chars.decode("ascii")[-17:]
        return vin if _VIN.match(vin) else None

    def clear_faults(self):
        """Service 04: erase stored codes and switch the warning lamp off. True when the car confirms."""
        self.requests += 1
        lines = self.command("04")
        for frame in self._frames(lines):
            if frame[:1] == b"\x44":
                return True
            if frame[:2] == b"\x7f\x04" and len(frame) >= 3:
                raise CarError("the car refused: " + REFUSALS.get(frame[2], f"code 0x{frame[2]:02X}"))
        raise CarError("the car did not confirm that the fault memory is erased")


def read_dashboard(elm):
    """Everything the instrument cluster shows that the car reports, in one dictionary."""
    lamp, count = elm.status()
    out = {name: elm.value(name) for name in PIDS}
    out.update(warning_lamp=lamp, fault_count=count, protocol=PROTOCOLS.get(elm.protocol))
    return out


def add_car_tools(host, elm, prefix="car"):
    """Offer a car behind an ELM327 adapter as four tools on a ToolHost. Returns the host."""
    from .bridge import ToolFailure

    def guard(fn):
        def run(_args):
            try:
                if elm.protocol is None:
                    elm.start()                                  # first use, or the car was not there before
                return fn()
            except CarError as e:
                raise ToolFailure(str(e)) from None
        return run

    def clear():
        speed, rpm = elm.value("speed_kmh"), elm.value("rpm")
        if speed is None:
            raise CarError("refused: the car does not report its speed, so standing still cannot be checked")
        if speed == 0 and rpm is None:
            raise CarError("refused: the car does not report its engine speed, so the engine being off cannot be "
                           "checked")
        if speed > 0 or rpm > 0:
            raise CarError("refused: fault codes are only erased with the car standing still and the engine off")
        elm.clear_faults()
        return {"cleared": True}

    host.add_tool(f"{prefix}.read.dashboard", "Read what the instrument cluster shows: speed, engine speed, "
                  "temperatures, fuel, battery, odometer, warning lamp. A value the car does not report is null.",
                  "{}", guard(lambda: read_dashboard(elm)))
    host.add_tool(f"{prefix}.read.faults", "Read stored and pending fault codes (for example P0301).", "{}",
                  guard(lambda: {"stored": elm.faults(3), "pending": elm.faults(7)}))
    host.add_tool(f"{prefix}.id.vin", "Read the vehicle identification number. Personal data.", "{}",
                  guard(lambda: {"vin": elm.vin()}))
    host.add_tool(f"{prefix}.service.clear_faults", "Erase the fault memory and switch the warning lamp off. "
                  "Refused unless the car stands still with the engine off.", "{}", guard(clear))
    return host


def main(argv=None):
    """Read-only check on a real adapter: python -m volmandaat.car HOST:PORT | SERIAL_DEVICE [BAUD]."""
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ("-h", "--help"):
        print(main.__doc__)
        return 2
    if ":" in argv[0] and not argv[0].startswith("/") and not argv[0].upper().startswith("COM"):
        host, _, tcp = argv[0].rpartition(":")
        port = SocketPort(socket.create_connection((host, int(tcp)), timeout=10))
    else:
        try:
            import serial  # pyserial, only for a serial or Bluetooth adapter
        except ImportError:
            print("a serial adapter needs pyserial: pip install pyserial", file=sys.stderr)
            return 2
        port = serial.Serial(argv[0], int(argv[1]) if len(argv) > 1 else 38400, timeout=1)
    try:
        elm = Elm327(port).start()
        print(json.dumps({"adapter": elm.adapter, **read_dashboard(elm), "faults": elm.faults(3)}, indent=1))
    except CarError as e:
        print(f"no dashboard: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
