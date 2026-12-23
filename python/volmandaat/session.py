"""A Volmandaat session: Noise channel + identity binding + message codec + capabilities.

Identity binding (anti man-in-the-middle): after the handshake each side sends
`hello` with ext.key = its Ed25519 public key and ext.sig = an Ed25519 signature over

    "AXL/1 hello" || role ("I" or "R") || handshake hash || sender's Noise static key (or 32 zero bytes)

The handshake hash is unique to this channel, the role byte stops a hello from being
reflected back to its sender, and the Noise static key ties the Ed25519 identity to
the key that was authenticated in the handshake.

Post-quantum identity (SPEC §5.6): a side that has an ML-DSA-87 key adds ext.pqk (the key) and
ext.pqs, an ML-DSA-87 signature with context "AXL/1 hello" over

    "AXL/1 hello-pq" || role || handshake hash || sender's Ed25519 key || sender's Noise static key

It ties the ML-DSA key to the same channel and to the Ed25519 identity. In the post-quantum mode
(pq patterns) both signatures are required; in the other modes the second one is optional unless
the receiver asks for it (require_pq).

Early data (0-RTT): a payload in the first handshake message of IK, KK, K or N can be
replayed by an attacker. Only `hello` and `discover` are accepted there (see accept_early).
"""
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from . import message as m
from .noise import Handshake
from .token import PQ_KEYLEN, PQ_SIGLEN, TokenError, pq_id, pq_verify

HELLO_LABEL = b"AXL/1 hello"
HELLO_PQ_LABEL = b"AXL/1 hello-pq"
HELLO_PQ_CONTEXT = b"AXL/1 hello"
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
        raise m.VolmandaatError(f"'{msg['op']}' is not allowed as early data (replayable); send it after the handshake")
    return msg


def accept_seq(expected, msg):
    """Replay check for one-way reports (patterns K and N have no handshake reply, so a
    recorded report can be sent again). `expected` is the next counter for this sender
    (start at 0, keep it per sender, persist it across restarts). Returns the new value;
    raises VolmandaatError for a report without meta.seq or with a counter that was already seen.
    Same rule as axl_seq_accept in the C core."""
    meta = msg.get("meta")
    seq = meta.get("seq") if isinstance(meta, dict) else None
    if not isinstance(seq, int) or isinstance(seq, bool) or not 0 <= seq < 2**64 - 1:
        raise m.VolmandaatError("one-way report needs a counter in meta.seq")
    if seq < expected:
        raise m.VolmandaatError("replayed or out-of-order report (meta.seq already seen)")
    return seq + 1


def _hello_data(role, transport, static):
    return HELLO_LABEL + role + transport.handshake_hash + (static or b"\x00" * 32)


def _hello_pq_data(role, transport, ed_key, static):
    return HELLO_PQ_LABEL + role + transport.handshake_hash + ed_key + (static or b"\x00" * 32)


class Session:
    """signer: our Ed25519 identity. pq_signer: our ML-DSA-87 identity (token.PQSigner), needed
    in the post-quantum mode. require_pq: demand the peer's ML-DSA signature too; by default
    only when the channel was made with a pq pattern."""

    def __init__(self, transport, signer, profile="full", pq_signer=None, require_pq=None):
        self.t = transport
        self.signer = signer
        self.pq_signer = pq_signer
        self.profile = profile
        self.require_pq = getattr(transport, "mode", "classic") == "pq" if require_pq is None else bool(require_pq)
        if self.require_pq and pq_signer is None:
            raise m.VolmandaatError("the post-quantum mode needs our own ML-DSA identity (pq_signer)")
        self.peer_key = None  # peer's Ed25519 key once hello is verified
        self.peer_pq_key = None  # peer's ML-DSA-87 key once hello is verified (if it sent one)
        self.peer_pq = None  # its 32-byte pq id (BLAKE2s of the key)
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
        if self.pq_signer is not None:
            pqs = self.pq_signer.sign(_hello_pq_data(role, self.t, self.signer.public, self.t.local_static),
                                      HELLO_PQ_CONTEXT)
            ext["pqk"] = "b64:" + m.b64e(self.pq_signer.public)
            ext["pqs"] = "b64:" + m.b64e(pqs)
        msg = {"v": 1, "op": "hello", "id": 0, "ext": ext}
        if info:
            msg["meta"] = info
        return msg

    def accept_hello(self, msg):
        if msg.get("op") != "hello":
            raise m.VolmandaatError("expected hello")
        ext = msg.get("ext")
        if not (isinstance(ext, dict) and isinstance(ext.get("key"), str) and isinstance(ext.get("sig"), str)
                and ext["key"].startswith("b64:") and ext["sig"].startswith("b64:")):
            raise m.VolmandaatError("hello needs ext.key and ext.sig as b64 bytes")
        key, sig = m.b64d(ext["key"][4:]), m.b64d(ext["sig"][4:])
        if len(key) != 32 or len(sig) != 64:
            raise m.VolmandaatError("hello key must be 32 bytes and sig 64 bytes")
        if key == self.signer.public:
            raise m.VolmandaatError("hello carries our own key (reflection)")
        peer_role = b"R" if self.t.initiator else b"I"
        try:
            Ed25519PublicKey.from_public_bytes(key).verify(sig, _hello_data(peer_role, self.t, self.t.remote_static))
        except (InvalidSignature, ValueError) as e:
            raise m.VolmandaatError("hello signature does not match this channel") from e
        pq_key = None
        if "pqk" in ext or "pqs" in ext:
            if not (isinstance(ext.get("pqk"), str) and isinstance(ext.get("pqs"), str)
                    and ext["pqk"].startswith("b64:") and ext["pqs"].startswith("b64:")):
                raise m.VolmandaatError("hello needs ext.pqk and ext.pqs together, as b64 bytes")
            pq_key, pq_sig = m.b64d(ext["pqk"][4:]), m.b64d(ext["pqs"][4:])
            if len(pq_key) != PQ_KEYLEN or len(pq_sig) != PQ_SIGLEN:
                raise m.VolmandaatError("hello pqk must be 2592 bytes and pqs 4627 bytes (ML-DSA-87)")
            if self.pq_signer is not None and pq_key == self.pq_signer.public:
                raise m.VolmandaatError("hello carries our own post-quantum key (reflection)")
            try:
                pq_verify(pq_key, pq_sig, _hello_pq_data(peer_role, self.t, key, self.t.remote_static),
                          HELLO_PQ_CONTEXT)
            except TokenError as e:
                raise m.VolmandaatError("hello post-quantum signature does not match this channel") from e
        elif self.require_pq:
            raise m.VolmandaatError("hello has no post-quantum signature (required on this channel)")
        self.peer_key = key
        if pq_key is not None:
            self.peer_pq_key, self.peer_pq = pq_key, pq_id(pq_key)
        return key


def initiator(pattern, s=None, rs=None):
    return Handshake(pattern, True, s=s, rs=rs)


def responder(pattern, s=None, rs=None):
    return Handshake(pattern, False, s=s, rs=rs)
