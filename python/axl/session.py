"""An AXL session: Noise channel + identity binding + message codec + capabilities.

Identity binding (anti man-in-the-middle): after the handshake each side sends
`hello` with ext.key = its Ed25519 public key and ext.sig = an Ed25519 signature
over the Noise handshake hash. The handshake hash is unique to this channel, so
a relayed or replayed hello fails.
"""
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from . import message as m
from .noise import Handshake


def frame(data):
    """Stream framing (TCP, stdio, serial before COBS): 2-byte big-endian length."""
    if len(data) > 0xFFFF:
        raise ValueError("frame too large; use chunking")
    return len(data).to_bytes(2, "big") + data


def unframe(buf):
    """Return (message, rest) or (None, buf) if incomplete."""
    if len(buf) < 2:
        return None, buf
    n = int.from_bytes(buf[:2], "big")
    if len(buf) < 2 + n:
        return None, buf
    return buf[2:2 + n], buf[2 + n:]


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
        sig = self.signer.sign(self.t.handshake_hash)
        ext = {"key": "b64:" + m._b64e(self.signer.public), "sig": "b64:" + m._b64e(sig)}
        msg = {"v": 1, "op": "hello", "id": 0, "ext": ext}
        if info:
            msg["meta"] = info
        return msg

    def accept_hello(self, msg):
        if msg["op"] != "hello":
            raise m.AXLError("expected hello")
        key = m._b64d(msg["ext"]["key"][4:])
        sig = m._b64d(msg["ext"]["sig"][4:])
        try:
            Ed25519PublicKey.from_public_bytes(key).verify(sig, self.t.handshake_hash)
        except (InvalidSignature, ValueError) as e:
            raise m.AXLError("hello signature does not match this channel") from e
        self.peer_key = key
        return key


def initiator(pattern, s=None, rs=None):
    return Handshake(pattern, True, s=s, rs=rs)


def responder(pattern, s=None, rs=None):
    return Handshake(pattern, False, s=s, rs=rs)
