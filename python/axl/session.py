"""An AXL session: Noise channel + identity binding + message codec + capabilities.

Identity binding (anti man-in-the-middle): after the handshake each side sends
`hello` with ext.key = its Ed25519 public key and ext.sig = an Ed25519 signature over

    "AXL/1 hello" || role ("I" or "R") || handshake hash || sender's Noise static key (or 32 zero bytes)

The handshake hash is unique to this channel, the role byte stops a hello from being
reflected back to its sender, and the Noise static key ties the Ed25519 identity to
the key that was authenticated in the handshake.

Early data (0-RTT): a payload in the first handshake message of IK, KK, K or N can be
replayed by an attacker. Only `hello` and `discover` are accepted there (see accept_early).
"""
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from . import message as m
from .noise import Handshake

HELLO_LABEL = b"AXL/1 hello"
EARLY_DATA_OPS = ("hello", "discover")


def frame(data):
    """Stream framing (TCP, stdio, serial before COBS): 2-byte big-endian length."""
    if len(data) > 0xFFFF:
        raise ValueError("frame too large")
    return len(data).to_bytes(2, "big") + data


def unframe(buf):
    """Return (message, rest) or (None, buf) if incomplete."""
    if len(buf) < 2:
        return None, buf
    n = int.from_bytes(buf[:2], "big")
    if len(buf) < 2 + n:
        return None, buf
    return buf[2:2 + n], buf[2 + n:]


def accept_early(payload, profile="full"):
    """Decode a 0-RTT payload; refuse anything that is unsafe to replay."""
    if not payload:
        return None
    msg = m.from_binary(payload, profile)
    if msg["op"] not in EARLY_DATA_OPS:
        raise m.AXLError(f"'{msg['op']}' is not allowed as early data (replayable); send it after the handshake")
    return msg


def accept_seq(expected, msg):
    """Replay check for one-way reports (patterns K and N have no handshake reply, so a
    recorded report can be sent again). `expected` is the next counter for this sender
    (start at 0, keep it per sender, persist it across restarts). Returns the new value;
    raises AXLError for a report without meta.seq or with a counter that was already seen.
    Same rule as axl_seq_accept in the C core."""
    meta = msg.get("meta")
    seq = meta.get("seq") if isinstance(meta, dict) else None
    if not isinstance(seq, int) or isinstance(seq, bool) or seq < 0:
        raise m.AXLError("one-way report needs a counter in meta.seq")
    if seq < expected:
        raise m.AXLError("replayed or out-of-order report (meta.seq already seen)")
    return seq + 1


def _hello_data(role, transport, static):
    return HELLO_LABEL + role + transport.handshake_hash + (static or b"\x00" * 32)


class Session:
    def __init__(self, transport, signer, profile="full"):
        self.t = transport
        self.signer = signer
        self.profile = profile
        self.peer_key = None  # peer's Ed25519 key once hello is verified
        self._next_id = 1

    def next_id(self):
        i, self._next_id = self._next_id, self._next_id + 1
        return i

    def seal(self, msg):
        return self.t.encrypt(m.to_binary(msg, self.profile))

    def open(self, data):
        return m.from_binary(self.t.decrypt(data), self.profile)

    def hello(self, info=None):
        role = b"I" if self.t.initiator else b"R"
        sig = self.signer.sign(_hello_data(role, self.t, self.t.local_static))
        ext = {"key": "b64:" + m.b64e(self.signer.public), "sig": "b64:" + m.b64e(sig)}
        msg = {"v": 1, "op": "hello", "id": 0, "ext": ext}
        if info:
            msg["meta"] = info
        return msg

    def accept_hello(self, msg):
        if msg.get("op") != "hello":
            raise m.AXLError("expected hello")
        ext = msg.get("ext")
        if not (isinstance(ext, dict) and isinstance(ext.get("key"), str) and isinstance(ext.get("sig"), str)
                and ext["key"].startswith("b64:") and ext["sig"].startswith("b64:")):
            raise m.AXLError("hello needs ext.key and ext.sig as b64 bytes")
        key, sig = m.b64d(ext["key"][4:]), m.b64d(ext["sig"][4:])
        if len(key) != 32 or len(sig) != 64:
            raise m.AXLError("hello key must be 32 bytes and sig 64 bytes")
        if key == self.signer.public:
            raise m.AXLError("hello carries our own key (reflection)")
        peer_role = b"R" if self.t.initiator else b"I"
        try:
            Ed25519PublicKey.from_public_bytes(key).verify(sig, _hello_data(peer_role, self.t, self.t.remote_static))
        except (InvalidSignature, ValueError) as e:
            raise m.AXLError("hello signature does not match this channel") from e
        self.peer_key = key
        return key


def initiator(pattern, s=None, rs=None):
    return Handshake(pattern, True, s=s, rs=rs)


def responder(pattern, s=None, rs=None):
    return Handshake(pattern, False, s=s, rs=rs)
