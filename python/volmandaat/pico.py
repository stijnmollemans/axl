"""Volmandaat Pico: an installed key instead of a handshake, for chips that are too small for the rest.

An 8-bit chip (an Arduino-class board, a cheap sensor) needs 4.5 seconds for one step of the
X25519 arithmetic and 6.1 seconds to check one signature, and the code for it does not fit its
memory. It does encrypt a short message in about 15 milliseconds. The Pico profile (SPEC 5.7)
uses only that: a 32-byte key is installed in the device once, over a cable, when it is paired
with its gateway. Every packet is sealed with that key by XChaCha20-Poly1305. A session costs two
short packets (18 and 34 bytes):

    gateway                                    device
    open()     -- 0x50, key label, 8 fresh bytes -->      accept()
    finish()   <- 0x51, key label, 8 bytes that never repeat, proof --
    seal()     -- 0x53, counter, sealed Volmandaat message -->   unseal()
    unseal()   <- 0x54, counter, sealed Volmandaat message --    seal()

The nonce of every packet is: the gateway's 8 bytes, the device's 8 bytes, three zero bytes,
the packet type and the counter. The device's 8 bytes are its boot counter (kept across power
cuts) and the number of the session since that boot, so no nonce is ever used twice and a
recording of an earlier session opens nothing.

What Pico gives up, compared with every other Volmandaat profile:

  - Forward secrecy. Whoever reads the key out of the chip can read every recording of that
    device, past and future, and can command it. Use one key per device, never a shared one.
  - Identity by signature and capability tokens on the device. The device obeys whoever holds
    its key, inside limits that are fixed in its own program. Its gateway is the Volmandaat party:
    it holds the identity, checks the tokens and keeps the log, as an adapter does (legacy.py).

What it keeps: nobody without the key can read, change, replay or reorder a packet, and
nothing here can be broken by a quantum computer (there is no public-key arithmetic).

    kid, key = pair()                              # once; write both into the device over a cable
    link = PicoLink(transport, kid, key)           # transport: send(bytes), recv(timeout) -> bytes
    add_pico_tools(host, link, {"freezer.read": {"to": "t", "doc": "Temperature of the freezer.",
                                                 "scale": {"c": 0.1}}}, prefix="shop")

Needs only `cryptography`, like the rest of the reference. The same packets come out of the C
core (c/src/axl_pico.c), which is what runs on the chip. Volmandaat was conceived by Stijn Mollemans.
See NOTICE.
"""
import hmac
import os
import re
import struct
import threading

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305

from . import message as m

__all__ = ["Pico", "PicoDevice", "PicoError", "PicoLink", "add_pico_tools", "pair",
           "xchacha20poly1305_open", "xchacha20poly1305_seal"]

VERSION = 1
MAX = m.PROFILE_LIMITS["pico"]     # 128: the largest message of the Pico profile
KEY, KID = 32, 8
KNOCK, OPEN, ACCEPT, OVERHEAD = 10, 18, 34, 21
T_OPEN, T_ACCEPT, T_KNOCK, T_DOWN, T_UP = 0x50, 0x51, 0x52, 0x53, 0x54
LAST = 0xFFFFFFFF


class PicoError(Exception):
    """A packet was refused, or a step came at the wrong moment. `why` is one of: 'format',
    'version', 'key' (meant for another key), 'genuine' (not sealed with this key and session),
    'replay', 'rollback' (the device's counter did not go up), 'limit', 'order', 'silent' (no
    answer in time), 'device' (the device said no)."""

    def __init__(self, why, text):
        super().__init__(text)
        self.why = why


# ---- XChaCha20-Poly1305 (draft-irtf-cfrg-xchacha, as in libsodium and Monocypher) -----------

_SIGMA = struct.unpack("<4I", b"expand 32-byte k")


def _hchacha20(key, n16):
    """The sub-key step of XChaCha20, read off one ChaCha20 block: the block is the mixed state
    plus the start state, and words 0..3 and 12..15 of the start state are known."""
    block = Cipher(algorithms.ChaCha20(key, n16), mode=None).encryptor().update(bytes(64))
    words = struct.unpack("<16I", block)
    start = _SIGMA + struct.unpack("<4I", n16)
    mixed = words[0:4] + words[12:16]
    return struct.pack("<8I", *((w - s) & 0xFFFFFFFF for w, s in zip(mixed, start)))


def xchacha20poly1305_seal(key, nonce, text, ad=b""):
    """Ciphertext and 16-byte tag. nonce: 24 bytes, never twice under one key."""
    if len(key) != 32 or len(nonce) != 24:
        raise ValueError("a 32-byte key and a 24-byte nonce")
    return ChaCha20Poly1305(_hchacha20(key, nonce[:16])).encrypt(bytes(4) + nonce[16:], text, ad)


def xchacha20poly1305_open(key, nonce, sealed, ad=b""):
    """The text, or cryptography.exceptions.InvalidTag."""
    if len(key) != 32 or len(nonce) != 24:
        raise ValueError("a 32-byte key and a 24-byte nonce")
    return ChaCha20Poly1305(_hchacha20(key, nonce[:16])).decrypt(bytes(4) + nonce[16:], sealed, ad)


def pair():
    """A new key label (8 bytes, not secret) and key (32 bytes) for one device. Install both in
    the device over a cable and keep them at its gateway. One pair per device."""
    return os.urandom(KID), os.urandom(KEY)


# ---- one end of a Pico channel (same steps and names as c/src/axl_pico.c) ----------------------

class Pico:
    """One end of a Pico channel. Make it with Pico.device(kid, key, boot) or Pico.gateway(kid, key).

    boot (device only) must be a number this device never used before with this key: read it
    from permanent memory at power-up, add one, store it, and only then start. If a value is
    ever used twice, recorded commands can be replayed and the encryption of the device's
    answers breaks; if the stored counter is lost, pair again with a new key."""

    def __init__(self, kid, key, is_device, boot=0):
        if len(kid) != KID or len(key) != KEY:
            raise ValueError("a key label of 8 bytes and a key of 32 bytes")
        if not 0 <= boot <= LAST:
            raise ValueError("the boot counter is 0..4294967295")
        self.kid, self.key, self.is_device, self.boot = bytes(kid), bytes(key), is_device, boot
        self.count = 0                  # device: sessions offered since this boot
        self.session = None             # live session: gateway's 8 bytes + device's 8 bytes
        self.offered = None             # device: offered session; gateway: its 8 bytes while waiting
        self.tx = self.rx = 0           # last counter sent, last counter accepted
        self.seen = bytes(8)            # gateway: highest device half accepted (keep across restarts)
        self._ad = b"AXL/1 pico" + bytes([VERSION]) + self.kid
        self._lock = threading.Lock()   # a counter used twice is a nonce used twice

    @classmethod
    def device(cls, kid, key, boot):
        return cls(kid, key, True, boot)

    @classmethod
    def gateway(cls, kid, key):
        return cls(kid, key, False)

    @property
    def live(self):
        return self.session is not None

    def _nonce(self, session, kind, counter):
        return session + bytes(3) + bytes([kind]) + counter.to_bytes(4, "big")

    def _head(self, kind):
        return bytes([kind, VERSION]) + self.kid

    def _check_head(self, kind, packet, size):
        if len(packet) != size or packet[0] != kind:
            raise PicoError("format", "not the packet that is expected here")
        if packet[1] != VERSION:
            raise PicoError("version", "another version of the Pico profile")
        if not hmac.compare_digest(packet[2:10], self.kid):
            raise PicoError("key", "this packet is meant for another key")

    def knock(self):
        """Device: ask the gateway to open a session (10 bytes, not secret, proves nothing)."""
        if not self.is_device:
            raise PicoError("order", "only a device knocks")
        return self._head(T_KNOCK)

    def is_knock(self, packet):
        try:
            self._check_head(T_KNOCK, packet, KNOCK)
        except PicoError:
            return False
        return True

    def open(self, nonce=None):
        """Gateway: the opening packet. The session in use stays until finish() succeeds."""
        if self.is_device:
            raise PicoError("order", "the gateway opens a session")
        nonce = os.urandom(8) if nonce is None else bytes(nonce)
        if len(nonce) != 8:
            raise ValueError("8 fresh random bytes")
        self.offered = nonce
        return self._head(T_OPEN) + nonce

    def accept(self, packet):
        """Device: answer an opening packet. The session in use stays until the gateway's first
        genuine packet of the new one arrives, so a stranger's opening packet cuts nothing off."""
        with self._lock:
            if not self.is_device:
                raise PicoError("order", "the device accepts a session")
            self._check_head(T_OPEN, packet, OPEN)
            if self.count == LAST:
                raise PicoError("limit", "no sessions left in this boot")
            self.count += 1
            mine = self.boot.to_bytes(4, "big") + self.count.to_bytes(4, "big")
            self.offered = packet[10:18] + mine
            proof = xchacha20poly1305_seal(self.key, self._nonce(self.offered, T_ACCEPT, 0), b"", self._ad)
            return self._head(T_ACCEPT) + mine + proof

    def finish(self, packet):
        """Gateway: check the device's answer. It proves that the device holds the key and saw
        this opening packet. The device's half of the session must be above the last one
        accepted (self.seen; keep it across restarts): if it is not, the answer arrived late or
        the device's boot counter went back, and such a device must be paired again."""
        with self._lock:
            if self.is_device or self.offered is None:
                raise PicoError("order", "no session was opened")
            self._check_head(T_ACCEPT, packet, ACCEPT)
            session = self.offered + packet[10:18]
            try:
                xchacha20poly1305_open(self.key, self._nonce(session, T_ACCEPT, 0), packet[18:], self._ad)
            except InvalidTag:
                raise PicoError("genuine", "the answer does not come from the device with this key") from None
            if packet[10:18] <= self.seen:
                # an answer that arrived late, or a device whose boot counter went back
                raise PicoError("rollback", "the device's session number did not go up")
            self.seen = packet[10:18]
            self.session, self.offered, self.tx, self.rx = session, None, 0, 0

    def seal(self, message):
        """One message (at most 128 bytes) into a packet of 21 bytes more."""
        if len(message) > MAX:
            raise PicoError("limit", f"a Pico message is at most {MAX} bytes")
        with self._lock:                # session and counter belong together
            if self.session is None:
                raise PicoError("order", "no session yet")
            if self.tx == LAST:
                raise PicoError("limit", "the counter is used up: open a new session")
            self.tx += 1
            session, counter = self.session, self.tx
        kind = T_UP if self.is_device else T_DOWN
        return bytes([kind]) + counter.to_bytes(4, "big") + xchacha20poly1305_seal(
            self.key, self._nonce(session, kind, counter), bytes(message), self._ad)

    def unseal(self, packet):
        """The message in a packet. Counters only go up: a packet is accepted once and never
        after a later one (there is no reordering window)."""
        with self._lock:
            return self._unseal(packet)

    def _unseal(self, packet):
        if not OVERHEAD <= len(packet) <= MAX + OVERHEAD:
            raise PicoError("limit", "not the size of a Pico packet")
        kind = T_DOWN if self.is_device else T_UP
        if packet[0] != kind:
            raise PicoError("genuine", "not a packet for this side")
        counter = int.from_bytes(packet[1:5], "big")
        if self.session is not None and counter > self.rx:
            try:
                text = xchacha20poly1305_open(self.key, self._nonce(self.session, kind, counter),
                                              packet[5:], self._ad)
            except InvalidTag:
                pass
            else:
                self.rx = counter
                return text
        if self.is_device and self.offered is not None and counter:
            try:
                text = xchacha20poly1305_open(self.key, self._nonce(self.offered, kind, counter),
                                              packet[5:], self._ad)
            except InvalidTag:
                pass
            else:
                self.session, self.offered, self.tx, self.rx = self.offered, None, 0, counter
                return text
        if self.session is not None and counter <= self.rx:
            raise PicoError("replay", "this packet was seen before, or is older than the last one")
        raise PicoError("genuine", "not sealed with this key in this session")


# ---- gateway side: a link to one device, and its tools on a ToolHost ---------------------------

_CODE = re.compile(r"[a-z_]{1,24}")


class PicoLink:
    """The gateway's link to one Pico device.

    transport: anything with send(packet) and recv(timeout) -> packet or None (a serial line
    with a framing, a radio, a test loop). A call is never sent twice: when no answer comes, the
    outcome is unknown and the caller hears so. The next call opens a fresh session first."""

    def __init__(self, transport, kid, key, timeout=2.0, seen=None):
        self.transport, self.timeout = transport, timeout
        self.pico = Pico.gateway(kid, key)
        if seen is not None:                              # link.pico.seen, kept from the last run
            self.pico.seen = bytes(seen)
        self.next_id = 0
        self.packets = self.bytes = self.sessions = 0     # put on the wire by this side
        self._reopen = True
        self._lock = threading.RLock()  # one question at a time: whoever listens hears every answer

    def _send(self, packet):
        self.packets += 1
        self.bytes += len(packet)
        self.transport.send(packet)

    def open(self):
        """Open a session: two packets. Raises PicoError when the device does not answer or the
        answer is not from the device that holds the key."""
        with self._lock:
            self._open()

    def _open(self):
        self._send(self.pico.open())
        last = PicoError("silent", "the device did not answer the opening packet")
        for _ in range(8):                                # stray packets do not end the wait
            packet = self.transport.recv(self.timeout)
            if packet is None:
                break
            try:
                self.pico.finish(packet)
            except PicoError as e:
                last = e
                continue
            self.sessions += 1
            self._reopen = False
            return
        raise last

    def call(self, to, args=None):
        """Ask the device to run `to` with `args`; returns its result (text form). Raises
        PicoError: why 'device' when the device refused (code in .code), 'silent' when no
        answer came (the outcome is then unknown)."""
        if _has_float(args):
            raise PicoError("limit", "a Pico device counts in whole numbers")
        with self._lock:
            return self._call(to, args)

    def _call(self, to, args):
        if self._reopen:
            self.open()
        self.next_id += 1
        msg = {"v": 1, "op": "call", "id": self.next_id, "to": to}
        if args:
            msg["args"] = args
        try:
            wire = m.to_binary(msg, "pico")
        except m.VolmandaatError:
            raise PicoError("limit", f"the request does not fit a Pico message ({MAX} bytes)") from None
        self._send(self.pico.seal(wire))
        for _ in range(8):
            packet = self.transport.recv(self.timeout)
            if packet is None:
                break
            if self.pico.is_knock(packet):                # the device restarted
                break
            try:
                reply = m.from_binary(self.pico.unseal(packet), "pico")
            except (PicoError, m.VolmandaatError):
                continue                                  # not genuine, replayed or not a message
            if reply.get("id") != self.next_id or reply["op"] not in ("result", "error"):
                continue
            if reply["op"] == "error":
                code = reply["err"]["code"]
                err = PicoError("device", "the device refused")
                err.code = code if _CODE.fullmatch(code) else "tool_error"
                raise err
            return reply["res"]
        self._reopen = True
        raise PicoError("silent", "the device did not answer in time; it is not known whether it acted")


def _has_float(value):
    if isinstance(value, float):
        return True
    if isinstance(value, dict):
        return any(_has_float(v) for v in value.values())
    return isinstance(value, list) and any(_has_float(v) for v in value)


def _outside(value):
    """Text that a device sent is data from outside, at any depth."""
    if isinstance(value, str):
        return {"$untrusted": value}
    if isinstance(value, list):
        return [_outside(v) for v in value]
    if isinstance(value, dict):
        return {k: _outside(v) for k, v in value.items()}
    return value


_REFUSALS = {"invalid": "the device refused the value", "denied": "the device does not allow this",
             "not_found": "the device does not know this", "busy": "the device is busy"}


def add_pico_tools(host, link, tools, prefix="pico"):
    """Offer what a Pico device can do as tools on a ToolHost (the gateway).

    tools: name -> {"to": the device's own short name for it, "doc": text, "schema": Volmandaat schema
                    text for the arguments (default "{}"), "scale": {field: factor}}
    The device counts in whole numbers; scale turns them into the unit people read (a result
    field c = -187 with factor 0.1 comes back as -18.7) and turns arguments back (which must then
    land on a whole number). Rights, signed limits, exactly-once and the log are the host's, as
    for every tool. Text from the device is marked as outside text; nothing the device says
    reaches an error message."""
    from .bridge import ToolFailure, _AxlValue

    def runner(spec):
        scale = spec.get("scale", {})

        def run(args):
            sent = {}
            for key, value in (args or {}).items():
                if key in scale:
                    raw = value / scale[key]
                    if abs(raw - round(raw)) > 1e-6:
                        raise ToolFailure(f"{key!r} must be a multiple of {scale[key]}")
                    value = round(raw)
                sent[key] = value
            try:
                res = link.call(spec["to"], sent)
            except PicoError as e:
                if e.why == "device":
                    raise ToolFailure(_REFUSALS.get(e.code, "the device refused")) from None
                if e.why == "silent":
                    raise ToolFailure(str(e)) from None
                raise ToolFailure("no safe link to the device") from None
            if not isinstance(res, dict):
                raise ToolFailure("the device gave an answer the gateway does not know")
            out = _AxlValue()
            for key, value in res.items():
                if key in scale and isinstance(value, int) and not isinstance(value, bool):
                    out[key] = round(value * scale[key], 6)
                else:
                    out[key] = _outside(value)
            return out
        return run

    for name, spec in tools.items():
        if not re.fullmatch(r"[a-z][a-z0-9_.]{0,40}", name):
            raise ValueError(f"tool name {name!r}: lower-case letters, digits, _ and .")
        host.add_tool(f"{prefix}.{name}", spec.get("doc", ""), spec.get("schema", "{}"), runner(spec))
    return host


# ---- the device, in Python: what the firmware does, for tests and as a model -------------------

class PicoDevice:
    """A Pico device as a few lines of Python: the model for firmware (c/examples/pico_freezer.c
    does the same in C) and the stand-in in tests.

    tools: the device's own short name -> function(args) -> result map. A function raises
    ValueError to refuse a value and KeyError for something it does not have."""

    def __init__(self, kid, key, boot, tools):
        self.pico, self.tools = Pico.device(kid, key, boot), dict(tools)
        self.handled = 0                # genuine messages acted on

    def handle(self, packet):
        """One packet in; the packet to send back, or None when there is nothing to say (a
        packet that is not genuine gets no answer at all)."""
        if not packet:
            return None
        if packet[0] == T_OPEN:
            try:
                return self.pico.accept(packet)
            except PicoError:
                return None
        try:
            msg = m.from_binary(self.pico.unseal(packet), "pico")
        except (PicoError, m.VolmandaatError):
            return None
        self.handled += 1
        reply = {"v": 1, "id": msg["id"]}
        tool = self.tools.get(msg.get("to")) if msg["op"] == "call" else None
        if tool is None:
            reply.update(op="error", err={"code": "not_found", "msg": ""})
        else:
            try:
                reply.update(op="result", res=tool(msg.get("args", {})))
            except ValueError:
                reply.update(op="error", err={"code": "invalid", "msg": ""})
            except KeyError:
                reply.update(op="error", err={"code": "not_found", "msg": ""})
        return self.pico.seal(m.to_binary(reply, "pico"))
