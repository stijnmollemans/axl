"""Volmandaat over sound (SPEC §7 and §8): ggwave turns bytes into tones, Volmandaat adds encryption and identity.

ggwave (MIT, by Georgi Gerganov) is the modem. It is not a Python dependency: the source is in
c/third_party/ggwave and is built once with

    make -C c sound            # writes c/build/libggwave.so (.dylib on macOS, .dll on Windows)

This module never opens a microphone or a speaker. It produces and consumes raw audio (16-bit
signed, mono, 48 kHz by default), so any audio backend or a WAV file can carry it.

    a = SoundPeer(signer_a, pattern="NN", initiator=True)
    b = SoundPeer(signer_b, pattern="NN")
    a.start()                              # queues the first handshake packet in a.outbox
    ...play every item of a.outbox, give what the microphone recorded to b.hear(pcm)...
    a.send({"v": 1, "op": "call", "id": 1, "to": "lamp.set", "args": {"on": True}})

One sound packet is one ggwave transmission of at most 140 bytes. Its first byte says what it is:

    0xA1  beacon      "Volmandaat spoken here": "Volmandaat", version, profile, 10 check bytes (16 bytes in total)
    0xA2  handshake   one Noise handshake message
    0xA5  data, first the first piece of an encrypted packet that needs several transmissions
    0xA4  data, more  a further piece, more pieces follow
    0xA3  data, last  the last (or only) piece of an encrypted packet

The encrypted packet is the datagram form of SPEC §5.1: 8-byte counter, ciphertext, 16-byte tag.
None of the five values can start valid UTF-8, so a text application that listens on the same
tones (Gibberlink, the ggwave demos) never mistakes a Volmandaat packet for a sentence, and Volmandaat never
mistakes their text for a packet: text is handed to the caller as ("text", bytes), see
volmandaat.gibberlink.

ggwave's own error correction is weak for short payloads: on a clean digital loop, payloads under
15 bytes sometimes arrive as different bytes without any error (measured with ggwave 0.4.3: about one
in three at 3 bytes on the fast protocols, none in 300 runs each at 15, 20 and 33 bytes). Handshake and data
packets are at least 33 bytes and are checked by the encryption anyway; the beacon is made 16 bytes
long with its own check for this reason.

Now and then ggwave also misses a whole transmission, on a clean loop about one in 1,700, and
which one depends on the exact samples. The remedy is the usual one for datagrams: when no answer
comes, call SoundPeer.retry() during the handshake, and repeat a request yourself after it (with
meta.idem when it must happen only once). About one packet in 1,900 is lost at every moment it is
played, but only at one exact volume (measured, docs/sound.md): so a repeat is sent a few
milliseconds off ggwave's frame and a little softer or louder.

Sound is one shared channel: two devices that play at the same time destroy both packets. The
handshake and hello therefore take strict turns. After that the application must take turns too
(send a request, wait for the reply).

Only the classic security mode fits: an ML-KEM key (1,184 bytes or more) would take minutes.
"""
import ctypes
import ctypes.util
import hashlib
import os
import sys
import wave

from . import message as m
from .noise import Handshake, NoiseError, base_of, mode_of
from .session import Session

SAMPLE_RATE = 48000
FRAME = 1024                    # samples ggwave analyses at a time
MAX_PAYLOAD = 140               # ggwave variable-length limit
TAG_BEACON, TAG_HANDSHAKE, TAG_LAST, TAG_MORE, TAG_FIRST = 0xA1, 0xA2, 0xA3, 0xA4, 0xA5
MIN_RELIABLE = 15               # shorter payloads are sometimes decoded wrongly by ggwave (see above)
MAX_PACKET = 600                # a reassembled encrypted packet: Nano message (512) + 24 + margin
PROTOCOLS = {"audible-normal": 0, "audible-fast": 1, "audible-fastest": 2,
             "ultrasound-normal": 3, "ultrasound-fast": 4, "ultrasound-fastest": 5}
PATTERNS = ("NN", "KK", "IK", "XX")
PROFILES = ("nano", "core", "full")
_I16 = 4                        # GGWAVE_SAMPLE_FORMAT_I16
_MAX_INSTANCES = 4              # GGWAVE_MAX_INSTANCES in ggwave.h


class SoundError(Exception):
    pass


class _Parameters(ctypes.Structure):
    _fields_ = [("payloadLength", ctypes.c_int), ("sampleRateInp", ctypes.c_float),
                ("sampleRateOut", ctypes.c_float), ("sampleRate", ctypes.c_float),
                ("samplesPerFrame", ctypes.c_int), ("soundMarkerThreshold", ctypes.c_float),
                ("sampleFormatInp", ctypes.c_int), ("sampleFormatOut", ctypes.c_int),
                ("operatingMode", ctypes.c_int)]


_LIB = None
_OPEN = 0


def library_path():
    """Where the ggwave library is expected: $VOLMANDAAT_GGWAVE_LIB, c/build next to this package, or
    a system-wide libggwave. Returns None when nothing is found."""
    env = os.environ.get("VOLMANDAAT_GGWAVE_LIB")
    if env:
        return env
    names = {"darwin": "libggwave.dylib", "win32": "ggwave.dll"}.get(sys.platform, "libggwave.so")
    here = os.path.dirname(os.path.abspath(__file__))
    for base in (os.path.join(here, "..", "..", "c", "build"), here):
        path = os.path.join(base, names)
        if os.path.exists(path):
            return os.path.normpath(path)
    return ctypes.util.find_library("ggwave")


def available():
    """True if the ggwave library can be loaded here."""
    try:
        _lib()
        return True
    except SoundError:
        return False


def _lib():
    global _LIB
    if _LIB is None:
        path = library_path()
        if not path:
            raise SoundError("the ggwave library was not found: run `make -C c sound`, or set VOLMANDAAT_GGWAVE_LIB")
        try:
            lib = ctypes.CDLL(path)
        except OSError as e:
            raise SoundError(f"cannot load the ggwave library at {path}: {e}") from e
        lib.ggwave_getDefaultParameters.restype = _Parameters
        lib.ggwave_init.argtypes, lib.ggwave_init.restype = [_Parameters], ctypes.c_int
        lib.ggwave_free.argtypes = [ctypes.c_int]
        lib.ggwave_setLogFile.argtypes = [ctypes.c_void_p]
        lib.ggwave_encode.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                      ctypes.c_char_p, ctypes.c_int]
        lib.ggwave_encode.restype = ctypes.c_int
        lib.ggwave_ndecode.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
        lib.ggwave_ndecode.restype = ctypes.c_int
        lib.ggwave_setLogFile(None)     # ggwave reports every failed decode on stderr otherwise
        _LIB = lib
    return _LIB


class Modem:
    """One ggwave sender and receiver. Audio in and out is 16-bit signed mono PCM as bytes.

    protocol: one of PROTOCOLS, used for sending; the receiver hears all of them.
    sample_rate: rate of the audio that is played and captured (ggwave resamples to 48 kHz).
    volume: 1 to 100. ggwave allows four modems per process: close() the ones you no longer need.
    """

    def __init__(self, protocol="audible-fast", sample_rate=SAMPLE_RATE, volume=25):
        global _OPEN
        if protocol not in PROTOCOLS:
            raise SoundError(f"protocol must be one of {sorted(PROTOCOLS)}")
        if not (isinstance(volume, int) and 1 <= volume <= 100):
            raise SoundError("volume must be 1 to 100")
        if not (isinstance(sample_rate, int) and 8000 <= sample_rate <= 96000):
            raise SoundError("sample_rate must be 8000 to 96000")
        lib = _lib()
        if _OPEN >= _MAX_INSTANCES:
            raise SoundError("ggwave allows four modems per process: close one first")
        p = lib.ggwave_getDefaultParameters()
        p.sampleRateInp = p.sampleRateOut = float(sample_rate)
        p.sampleFormatInp = p.sampleFormatOut = _I16
        self._lib, self._id = lib, lib.ggwave_init(p)
        if self._id < 0:
            raise SoundError("ggwave could not start a modem")
        _OPEN += 1
        self.protocol, self.sample_rate, self.volume = protocol, sample_rate, volume
        # ggwave reads whole frames of 1024 samples at 48 kHz; at another rate a frame is longer or shorter
        self._chunk = 2 * max(1, round(FRAME * sample_rate / SAMPLE_RATE))
        self._rest = b""
        self.received = 0       # transmissions decoded so far

    def encode(self, payload, protocol=None, volume=None):
        """Audio for one transmission of 1 to 140 bytes, with a short silence after it."""
        volume = self.volume if volume is None else volume
        name = self.protocol if protocol is None else protocol
        if name not in PROTOCOLS:
            raise SoundError(f"protocol must be one of {sorted(PROTOCOLS)}")
        self._check_open()
        payload = bytes(payload)
        if not 1 <= len(payload) <= MAX_PAYLOAD:
            raise SoundError(f"a sound packet carries 1 to {MAX_PAYLOAD} bytes, not {len(payload)}")
        pid = PROTOCOLS[name]
        n = self._lib.ggwave_encode(self._id, payload, len(payload), pid, volume, None, 1)
        if n <= 0:
            raise SoundError("ggwave could not encode the payload")
        buf = ctypes.create_string_buffer(n)
        n = self._lib.ggwave_encode(self._id, payload, len(payload), pid, volume, buf, 0)
        if n <= 0:
            raise SoundError("ggwave could not encode the payload")
        return buf.raw + b"\x00" * (self._chunk * 4)

    def feed(self, pcm):
        """Give captured audio; returns the payloads (bytes) that were completed by it."""
        self._check_open()
        data = self._rest + bytes(pcm)
        out, step = [], self._chunk
        buf = ctypes.create_string_buffer(256)
        end = len(data) - len(data) % step
        for i in range(0, end, step):
            n = self._lib.ggwave_ndecode(self._id, data[i:i + step], step, buf, 256)
            if n > 0:
                out.append(buf.raw[:n])
        self._rest = data[end:]
        self.received += len(out)
        return out

    def seconds(self, pcm):
        return len(pcm) / 2 / self.sample_rate

    def _check_open(self):
        if self._id is None:
            raise SoundError("this modem was closed")

    def close(self):
        global _OPEN
        if getattr(self, "_id", None) is not None:
            self._lib.ggwave_free(self._id)
            self._id = None
            _OPEN -= 1

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def __del__(self):
        try:
            self.close()
        except Exception:   # pragma: no cover - interpreter shutdown
            pass


def write_wav(path, pcm, sample_rate=SAMPLE_RATE):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(pcm)


def read_wav(path):
    """Returns (pcm, sample_rate) for a 16-bit WAV file; of a stereo file the left channel."""
    with wave.open(path, "rb") as w:
        if w.getsampwidth() != 2:
            raise SoundError("only 16-bit WAV files are read")
        rate, ch, data = w.getframerate(), w.getnchannels(), w.readframes(w.getnframes())
    if ch > 1:
        data = b"".join(data[i:i + 2] for i in range(0, len(data), 2 * ch))
    return data, rate


def beacon(profile="nano"):
    """The 16-byte beacon of SPEC §8: tag, "Volmandaat", version, profile, 10 check bytes."""
    if profile not in PROFILES:
        raise SoundError(f"profile must be one of {PROFILES}")
    head = bytes([TAG_BEACON]) + b"AXL" + bytes([m.VERSION, PROFILES.index(profile)])
    return head + hashlib.blake2s(b"AXL/1 beacon" + head).digest()[:10]


def read_beacon(payload):
    """{"v": .., "profile": ..} for a correct beacon, else None."""
    if len(payload) != 16 or payload[:4] != bytes([TAG_BEACON]) + b"AXL":
        return None
    if payload[6:] != hashlib.blake2s(b"AXL/1 beacon" + payload[:6]).digest()[:10]:
        return None
    if payload[4] != m.VERSION or payload[5] >= len(PROFILES):
        return None
    return {"v": payload[4], "profile": PROFILES[payload[5]]}


def is_axl(payload):
    """True if a received ggwave payload is a Volmandaat sound packet (and not somebody's text)."""
    return bool(payload) and payload[0] in (TAG_BEACON, TAG_HANDSHAKE, TAG_LAST, TAG_MORE, TAG_FIRST)


class SoundPeer:
    """One end of a Volmandaat channel over sound.

    signer:        our Ed25519 identity (token.Signer).
    pattern:       "NN" (strangers), "KK" or "IK" (the key of the other is known), "XX".
    hello:         prove identities after the handshake (default). With hello=False and NN the
                   channel is encrypted but anonymous: do not accept capability tokens on it.
    expect_peer:   pin the peer's Ed25519 key.
    Audio to play is appended to .outbox (a list of PCM byte strings); the application plays
    each item and removes it. hear(pcm) takes captured audio and returns a list of events:

        ("beacon", {"v": 1, "profile": "nano"})   another Volmandaat device announced itself
        ("ready", peer_key or None)               the channel can be used
        ("message", msg)                          a decrypted and validated Volmandaat message
        ("text", payload)                         a ggwave payload that is not Volmandaat (see volmandaat.gibberlink)
        ("dropped", reason)                       a packet that was ignored (damaged, replayed, our own echo)
        ("failed", reason)                        the handshake broke on a bad message; the peer is back at
                                                  the beginning (the initiator calls start() again)

    When an expected answer does not come within a few seconds, call retry().

    A finished channel stays as it is when another handshake message arrives. Call reset() to
    listen for a new handshake.
    """

    def __init__(self, signer, pattern="NN", initiator=False, static=None, remote_static=None,
                 modem=None, profile="nano", hello=True, expect_peer=None):
        if pattern not in PATTERNS or mode_of(pattern) != "classic":
            raise SoundError(f"sound carries the classic patterns only: {PATTERNS}")
        if profile not in PROFILES:
            raise SoundError(f"profile must be one of {PROFILES}")
        if expect_peer is not None and not hello:
            raise SoundError("expect_peer needs hello=True")
        base = base_of(pattern)
        self._hs_args = (pattern, initiator, None if base == "NN" else static,
                         None if base == "NN" else remote_static)
        self.signer, self.profile, self.initiator = signer, profile, initiator
        self._use_hello, self._expect = hello, expect_peer
        self.outbox = []
        self.reset()
        self.modem = modem or Modem()

    def reset(self):
        """Forget the channel and the handshake; audio that is still queued stays queued."""
        pattern, initiator, s, rs = self._hs_args
        try:
            self._hs = Handshake(pattern, initiator, s=s, rs=rs)
        except NoiseError as e:
            raise SoundError(str(e)) from e
        self.session = None
        self.peer_key = None
        self.ready = False
        self._parts = b""
        self._started = False
        self._sent = set()      # handshake messages we sent, to recognise our own echo
        self._flight = []       # the sound packets of our last handshake step, until the peer answers
        self._last_rx = None    # the last handshake message we accepted
        self._peer_hello = None

    # ---- sending ----

    def beacon(self):
        self.outbox.append(self.modem.encode(beacon(self.profile)))

    def start(self):
        """Initiator: queue the first handshake message."""
        if not self.initiator:
            raise SoundError("only the initiator starts")
        if self._started:
            raise SoundError("the handshake was already started")
        self._started = True
        self._write_handshake()

    def send(self, msg):
        """Encrypt one Volmandaat message and queue its sound packets. Returns the seconds of audio."""
        if not self.ready:
            raise SoundError("the channel is not ready yet")
        return self._send(msg)

    def retry(self):
        """Call when the channel is not ready and no answer came: queues our last handshake step
        again, and a new hello if ours may have been lost. Returns True if anything was queued.
        Once the channel is ready, repeating a request is up to the application."""
        if self.ready:
            return False
        queued = bool(self._flight)
        self._queue(self._flight, again=True)
        if self.session is not None and self._use_hello and self.initiator:
            self._send(self.session.hello(), again=True)
            queued = True
        return queued

    def _queue(self, payloads, again=False):
        total = 0.0
        for payload in payloads:
            volume = self.modem.volume
            if again:   # some packets are never heard at one exact volume: play them at another
                step = 1 + os.urandom(1)[0] % 4
                volume += step if volume < 5 else -step
            pcm = self.modem.encode(payload, volume=volume)
            if again:   # nor at the same place in ggwave's frames as the first time
                pcm = b"\x00" * (2 * (256 + os.urandom(1)[0] * 2)) + pcm
            self.outbox.append(pcm)
            total += self.modem.seconds(pcm)
        return total

    def _send(self, msg, again=False):
        packet = self.session.seal(msg)
        if len(packet) > MAX_PACKET:
            raise SoundError(f"message is too long for sound ({len(packet)} bytes, limit {MAX_PACKET}): "
                             "hand off to a network link (SPEC §8)")
        # pieces of about equal size: a short last piece would be in ggwave's unreliable range
        count = -(-len(packet) // (MAX_PAYLOAD - 1))
        step = -(-len(packet) // count)
        chunks = [packet[i:i + step] for i in range(0, len(packet), step)]
        tags = [TAG_FIRST] + [TAG_MORE] * (count - 2) + [TAG_LAST] if count > 1 else [TAG_LAST]
        return self._queue([bytes([tag]) + chunk for tag, chunk in zip(tags, chunks)], again)

    def _write_handshake(self):
        hs, flight = self._hs, []
        while not hs.complete and (hs.step % 2 == 0) == hs.initiator:
            body = hs.write(b"")
            self._sent.add(body)
            flight.append(bytes([TAG_HANDSHAKE]) + body)
        if flight:
            self._flight = flight
            self._queue(flight)
        if hs.complete and self.session is None:
            self.session = Session(hs.result.datagram(), self.signer, self.profile)
            if not self._use_hello:
                self.ready = True
                return [("ready", None)]
            if self.initiator:      # the responder answers after it has checked ours: strict turns
                self._send(self.session.hello())
        return []

    # ---- receiving ----

    def hear(self, pcm):
        events = []
        for payload in self.modem.feed(pcm):
            events.extend(self._packet(payload))
        return events

    def _packet(self, payload):
        tag, body = payload[0], payload[1:]
        if tag == TAG_BEACON:
            info = read_beacon(payload)
            return [("beacon", info)] if info else [("dropped", "damaged beacon, or one of another version")]
        if tag == TAG_HANDSHAKE:
            return self._handshake(body)
        if tag in (TAG_FIRST, TAG_MORE, TAG_LAST):
            if self.session is None:
                return [("dropped", "data before the handshake was finished")]
            if tag == TAG_FIRST:
                self._parts = b""       # whatever was left of an earlier packet is lost
            elif tag == TAG_MORE and not self._parts:
                return [("dropped", "piece of a packet whose beginning was not heard")]
            if len(self._parts) + len(body) > MAX_PACKET:
                self._parts = b""
                return [("dropped", "packet longer than the limit")]
            self._parts += body
            if tag != TAG_LAST:
                return []
            packet, self._parts = self._parts, b""
            return self._data(packet)
        return [("text", payload)]

    def _handshake(self, body):
        hs = self._hs
        if body in self._sent:
            return [("dropped", "our own handshake message, heard back")]
        if body == self._last_rx:
            # the other side repeats itself: it did not hear our answer
            self._queue(self._flight, again=True)
            return [("dropped", "repeated handshake message" + ("; our answer is sent again" if self._flight else ""))]
        if hs.complete or (hs.step % 2 == 0) == hs.initiator or (self.initiator and not self._started):
            return [("dropped", "handshake message that was not expected")]
        try:
            hs.read(body)
        except (NoiseError, ValueError) as e:
            self.reset()        # a Noise handshake cannot continue after a bad message
            return [("failed", f"bad handshake message: {e}")]
        self._last_rx, self._flight = body, []
        return self._write_handshake()

    def _data(self, packet):
        try:
            msg = self.session.open(packet)
        except (NoiseError, m.VolmandaatError, ValueError) as e:
            return [("dropped", f"packet could not be opened: {e}")]
        self._flight = []           # the peer has our last handshake step
        if self.ready and self._use_hello and msg["op"] == "hello":
            # the initiator did not hear our hello and sent its own again
            if self.initiator or msg != self._peer_hello:
                return [("dropped", "hello that was not expected")]
            self._send(self.session.hello(), again=True)
            return [("dropped", "repeated hello; ours is sent again")]
        if self.ready:
            return [("message", msg)]
        try:
            key = self.session.accept_hello(msg)
        except (m.VolmandaatError, ValueError) as e:
            return [("dropped", f"hello refused: {e}")]
        if self._expect is not None and key != self._expect:
            self.session = None     # nothing more is accepted on this channel
            return [("dropped", "peer identity does not match the pinned key")]
        self.peer_key, self._peer_hello = key, msg
        if not self.initiator:
            self._send(self.session.hello())
        self.ready = True
        return [("ready", key)]

    def close(self):
        self.modem.close()
