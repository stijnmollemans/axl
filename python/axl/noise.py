"""Noise Protocol Framework (rev 34) subset for AXL v1.

Fixed suite: 25519_ChaChaPoly_BLAKE2s. Patterns: NN, KK, IK, XX, N, K.
Optional post-quantum hybrid forward secrecy (SPEC §5.5): NNhfs, XXhfs, IKhfs, KKhfs add an
ephemeral ML-KEM-768 exchange (FIPS 203) to the X25519 exchanges, following the Noise "hfs"
extension (tokens e1 and ekem1). Suite name 25519+MLKEM768_ChaChaPoly_BLAKE2s.
Only primitives from the `cryptography` package (ML-KEM needs version 48 or later) and hashlib
are used.
"""
import hashlib
import hmac

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives import serialization

SUITE = "25519_ChaChaPoly_BLAKE2s"
DHLEN, HASHLEN, BLOCKLEN = 32, 32, 64
MAX_MESSAGE = 65535
MAX_NONCE = 2**64 - 1

# pre-messages, then message patterns
PATTERNS = {
    "N":  ([], ["s"], [["e", "es"]]),
    "K":  (["s"], ["s"], [["e", "es", "ss"]]),
    "NN": ([], [], [["e"], ["e", "ee"]]),
    "KK": (["s"], ["s"], [["e", "es", "ss"], ["e", "ee", "se"]]),
    "IK": ([], ["s"], [["e", "es", "s", "ss"], ["e", "ee", "se"]]),
    "XX": ([], [], [["e"], ["e", "ee", "s", "es"], ["s", "se"]]),
    # hybrid forward secrecy: e1 = ephemeral ML-KEM public key, ekem1 = encapsulation to it.
    # e1 follows the first DH of its message when there is one, so it is encrypted (Noise HFS).
    "NNhfs": ([], [], [["e", "e1"], ["e", "ee", "ekem1"]]),
    "XXhfs": ([], [], [["e", "e1"], ["e", "ee", "ekem1", "s", "es"], ["s", "se"]]),
    "IKhfs": ([], ["s"], [["e", "es", "e1", "s", "ss"], ["e", "ee", "ekem1", "se"]]),
    "KKhfs": (["s"], ["s"], [["e", "es", "e1", "ss"], ["e", "ee", "ekem1", "se"]]),
}
SUITE_HFS = "25519+MLKEM768_ChaChaPoly_BLAKE2s"
KEM_PUBLEN, KEM_CTLEN = 1184, 1088  # ML-KEM-768 (FIPS 203)


_MLKEM = None


def _mlkem():
    """The ML-KEM module of `cryptography`, checked once (it needs version 48 or later and a
    backend with ML-KEM, which the official wheels have)."""
    global _MLKEM
    if _MLKEM is None:
        try:
            from cryptography.hazmat.primitives.asymmetric import mlkem
            mlkem.MLKEM768PrivateKey.generate()
        except Exception as e:  # pragma: no cover - depends on the installed cryptography
            raise NoiseError("hybrid (hfs) patterns need cryptography >= 48 with ML-KEM support") from e
        _MLKEM = mlkem
    return _MLKEM


def hybrid_available():
    """True if the post-quantum hybrid (hfs) patterns can be used here."""
    try:
        _mlkem()
        return True
    except NoiseError:
        return False


class NoiseError(Exception):
    pass


class KeyPair:
    def __init__(self, private=None):
        self._sk = X25519PrivateKey.from_private_bytes(private) if private else X25519PrivateKey.generate()
        self.public = self._sk.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)

    @property
    def private(self):
        return self._sk.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                      serialization.NoEncryption())

    def dh(self, public):
        try:
            return self._sk.exchange(X25519PublicKey.from_public_bytes(bytes(public)))
        except ValueError as e:  # wrong length or low-order point (all-zero shared secret)
            raise NoiseError("invalid public key") from e


def _hash(data):
    return hashlib.blake2s(data).digest()


def _hmac(key, data):
    return hmac.new(key, data, hashlib.blake2s).digest()


def _hkdf(ck, ikm, n):
    temp = _hmac(ck, ikm)
    o1 = _hmac(temp, b"\x01")
    o2 = _hmac(temp, o1 + b"\x02")
    if n == 2:
        return o1, o2
    return o1, o2, _hmac(temp, o2 + b"\x03")


class CipherState:
    def __init__(self, k=None):
        self.k, self.n = k, 0

    def _nonce(self):
        if self.n >= MAX_NONCE:
            raise NoiseError("nonce exhausted")
        return b"\x00" * 4 + self.n.to_bytes(8, "little")

    def encrypt(self, ad, plaintext):
        if self.k is None:
            return plaintext
        out = ChaCha20Poly1305(self.k).encrypt(self._nonce(), plaintext, ad)
        self.n += 1
        return out

    def decrypt(self, ad, ciphertext):
        if self.k is None:
            return ciphertext
        try:
            out = ChaCha20Poly1305(self.k).decrypt(self._nonce(), ciphertext, ad)
        except Exception as e:
            raise NoiseError("decryption failed") from e
        self.n += 1
        return out


class SymmetricState:
    def __init__(self, name):
        n = name.encode()
        self.h = n.ljust(HASHLEN, b"\x00") if len(n) <= HASHLEN else _hash(n)
        self.ck = self.h
        self.cs = CipherState()

    def mix_key(self, ikm):
        self.ck, k = _hkdf(self.ck, ikm, 2)
        self.cs = CipherState(k)

    def mix_hash(self, data):
        self.h = _hash(self.h + data)

    def encrypt_and_hash(self, pt):
        ct = self.cs.encrypt(self.h, pt)
        self.mix_hash(ct)
        return ct

    def decrypt_and_hash(self, ct):
        pt = self.cs.decrypt(self.h, ct)
        self.mix_hash(ct)
        return pt

    def split(self):
        k1, k2 = _hkdf(self.ck, b"", 2)
        return CipherState(k1), CipherState(k2)


class Handshake:
    """One side of a Noise handshake.

    s: our static KeyPair (if the pattern uses one); rs: remote static public key (if known).
    """

    def __init__(self, pattern, initiator, s=None, rs=None, prologue=b"AXL/1", _e=None):
        if pattern not in PATTERNS:
            raise NoiseError(f"unsupported pattern {pattern}")
        pre_i, pre_r, _ = PATTERNS[pattern]
        need_s = (pre_i if initiator else pre_r) or any("s" in m for i_, m in enumerate(PATTERNS[pattern][2]) if (i_ % 2 == 0) == initiator)
        need_rs = pre_r if initiator else pre_i
        if need_s and s is None:
            raise NoiseError(f"pattern {pattern} needs our static key")
        if need_rs and rs is None:
            raise NoiseError(f"pattern {pattern} needs the remote static key")
        self.failed = False
        self.pattern, self.initiator = pattern, initiator
        self.s, self.rs, self.e, self.re = s, rs, None, None
        self._fixed_e = _e  # test vectors only
        self.hfs = pattern.endswith("hfs")
        self.e1, self.re1 = None, None  # our ML-KEM private key, their ML-KEM public key
        if self.hfs:
            _mlkem()  # fail early if ML-KEM is unavailable
        self.ss = SymmetricState(f"Noise_{pattern}_{SUITE_HFS if self.hfs else SUITE}")
        self.ss.mix_hash(prologue)
        pre_i, pre_r, self.msgs = PATTERNS[pattern]
        for token in pre_i:
            self.ss.mix_hash(s.public if initiator else rs)
        for token in pre_r:
            self.ss.mix_hash(rs if initiator else s.public)
        self.step = 0
        self.result = None

    @property
    def complete(self):
        return self.result is not None

    def _my_turn(self):
        return (self.step % 2 == 0) == self.initiator

    def _dh(self, token):
        # token like "es": first letter = initiator's key, second = responder's key
        a, b = token
        if self.initiator:
            mine = self.e if a == "e" else self.s
            theirs = self.re if b == "e" else self.rs
        else:
            mine = self.e if b == "e" else self.s
            theirs = self.re if a == "e" else self.rs
        if mine is None or theirs is None:
            raise NoiseError(f"missing key for {token}")
        return mine.dh(theirs)

    def write(self, payload=b""):
        if self.failed:
            raise NoiseError("handshake failed earlier; start a new one")
        if self.complete or not self._my_turn():
            raise NoiseError("not our turn to write")
        try:
            return self._write(payload)
        except Exception:
            self.failed = True
            raise

    def _write(self, payload):
        out = b""
        for t in self.msgs[self.step]:
            if t == "e":
                self.e = self._fixed_e or KeyPair()
                out += self.e.public
                self.ss.mix_hash(self.e.public)
            elif t == "s":
                out += self.ss.encrypt_and_hash(self.s.public)
            elif t == "e1":
                self.e1 = _mlkem().MLKEM768PrivateKey.generate()
                out += self.ss.encrypt_and_hash(self.e1.public_key().public_bytes_raw())
            elif t == "ekem1":
                shared, ct = self.re1.encapsulate()
                out += self.ss.encrypt_and_hash(ct)
                self.ss.mix_key(shared)
            else:
                self.ss.mix_key(self._dh(t))
        out += self.ss.encrypt_and_hash(payload)
        if len(out) > MAX_MESSAGE:
            raise NoiseError("handshake message exceeds 65535 bytes")
        self._advance()
        return out

    def read(self, message):
        if self.failed:
            raise NoiseError("handshake failed earlier; start a new one")
        if self.complete or self._my_turn():
            raise NoiseError("not our turn to read")
        if len(message) > MAX_MESSAGE:
            raise NoiseError("handshake message exceeds 65535 bytes")
        try:
            return self._read(bytes(message))
        except NoiseError:
            self.failed = True
            raise
        except Exception as e:
            self.failed = True
            raise NoiseError(f"malformed handshake message: {e}") from e

    def _read(self, message):
        i = 0
        for t in self.msgs[self.step]:
            if t == "e":
                self.re = message[i:i + DHLEN]
                if len(self.re) != DHLEN:
                    raise NoiseError("truncated handshake message")
                i += DHLEN
                self.ss.mix_hash(self.re)
            elif t == "s":
                n = DHLEN + (16 if self.ss.cs.k else 0)
                if len(message) < i + n:
                    raise NoiseError("truncated handshake message")
                rs = self.ss.decrypt_and_hash(message[i:i + n])
                if self.rs is not None and not hmac.compare_digest(rs, self.rs):
                    # a key given beforehand is a pin: the peer must prove exactly that key
                    # (same rule as the C core, audit round 2 R-C6)
                    raise NoiseError("the peer's static key is not the expected one")
                self.rs = rs
                i += n
            elif t in ("e1", "ekem1"):
                n = (KEM_PUBLEN if t == "e1" else KEM_CTLEN) + (16 if self.ss.cs.k else 0)
                if len(message) < i + n:
                    raise NoiseError("truncated handshake message")
                data = self.ss.decrypt_and_hash(message[i:i + n])
                i += n
                if t == "e1":
                    self.re1 = _mlkem().MLKEM768PublicKey.from_public_bytes(data)  # checks the key (FIPS 203)
                else:
                    if self.e1 is None:
                        raise NoiseError("missing ML-KEM key for ekem1")
                    self.ss.mix_key(self.e1.decapsulate(data))
                    self.e1 = None  # used once
            else:
                self.ss.mix_key(self._dh(t))
        payload = self.ss.decrypt_and_hash(message[i:])
        self._advance()
        return payload

    def _advance(self):
        self.step += 1
        if self.step == len(self.msgs):
            c1, c2 = self.ss.split()
            send, recv = (c1, c2) if self.initiator else (c2, c1)
            self.result = Transport(send, recv, self.ss.h, self.rs, one_way=len(self.msgs) == 1,
                                    initiator=self.initiator,
                                    local_static=self.s.public if self.s else None)


class Transport:
    """Encrypted stream channel after the handshake (TCP, WebSocket, stdio, serial).

    Messages must arrive in order and without loss; every message carries a 16-byte tag.
    For UDP and other lossy links use datagram() instead.
    """

    def __init__(self, send, recv, handshake_hash, remote_static, one_way=False,
                 initiator=True, local_static=None):
        self._send, self._recv = send, recv
        self.handshake_hash = handshake_hash
        self.remote_static = remote_static
        self.local_static = local_static
        self.initiator = initiator
        self.one_way = one_way
        self._dgram = None

    def encrypt(self, plaintext):
        if self._dgram is not None:
            raise NoiseError("transport is in datagram mode")
        if self.one_way and not self.initiator:
            raise NoiseError("one-way pattern: the responder cannot send")
        if len(plaintext) + 16 > MAX_MESSAGE:
            raise NoiseError("transport message exceeds 65535 bytes")
        return self._send.encrypt(b"", plaintext)

    def decrypt(self, ciphertext):
        if self._dgram is not None:
            raise NoiseError("transport is in datagram mode")
        if self.one_way and self.initiator:
            raise NoiseError("one-way pattern: the initiator cannot receive")
        if len(ciphertext) > MAX_MESSAGE:
            raise NoiseError("transport message exceeds 65535 bytes")
        return self._recv.decrypt(b"", bytes(ciphertext))

    def datagram(self, window=2048):
        """Switch to datagram mode (UDP, LoRa, sound): explicit 8-byte counter + replay window.

        Datagram counters start at 0 under the same keys as the stream nonces, so this
        may be called only once and only before any stream message was sent or
        received; otherwise (key, nonce) pairs would repeat (audit 2026-12-19, P3).
        """
        if self._dgram is not None:
            raise NoiseError("datagram mode was already chosen for this transport")
        if self._send.n or self._recv.n:
            raise NoiseError("datagram mode must be chosen before any stream message")
        if not isinstance(window, int) or window < 64:
            raise NoiseError("replay window must be an integer >= 64")
        self._dgram = DatagramTransport(self, window)
        return self._dgram


class DatagramTransport:
    """Datagram channel: each packet = 8-byte big-endian counter || ciphertext.

    The counter is the AEAD nonce, so packets may be lost or reordered. A sliding
    window (as in WireGuard and RFC 6479) rejects replays and packets that are too old.
    """

    def __init__(self, stream, window):
        self.s = stream
        self.window = window
        self._send_n = 0
        self._max = -1
        self._bits = 0  # bit i set = counter (max - i) seen

    @property
    def handshake_hash(self):
        return self.s.handshake_hash

    @property
    def remote_static(self):
        return self.s.remote_static

    @property
    def local_static(self):
        return self.s.local_static

    @property
    def initiator(self):
        return self.s.initiator

    def encrypt(self, plaintext):
        if self.s.one_way and not self.s.initiator:
            raise NoiseError("one-way pattern: the responder cannot send")
        if self._send_n >= MAX_NONCE:
            raise NoiseError("nonce exhausted; rekey with a new handshake")
        if len(plaintext) + 24 > MAX_MESSAGE:
            raise NoiseError("datagram exceeds 65535 bytes")
        n = self._send_n
        self._send_n += 1
        nonce = b"\x00" * 4 + n.to_bytes(8, "little")
        return n.to_bytes(8, "big") + ChaCha20Poly1305(self.s._send.k).encrypt(nonce, plaintext, b"")

    def decrypt(self, packet):
        packet = bytes(packet)
        if len(packet) < 24 or len(packet) > MAX_MESSAGE:
            raise NoiseError("bad datagram length")
        n = int.from_bytes(packet[:8], "big")
        if n >= MAX_NONCE:
            raise NoiseError("bad counter")
        if n <= self._max and (self._max - n >= self.window or self._bits >> (self._max - n) & 1):
            raise NoiseError("replayed or too old datagram")
        nonce = b"\x00" * 4 + n.to_bytes(8, "little")
        try:
            pt = ChaCha20Poly1305(self.s._recv.k).decrypt(nonce, packet[8:], b"")
        except Exception as e:
            raise NoiseError("decryption failed") from e
        # only authenticated packets move the window
        if n > self._max:
            shift = n - self._max
            self._bits = ((self._bits << shift) | 1) & ((1 << self.window) - 1) if shift < self.window else 1
            self._max = n
        else:
            self._bits |= 1 << (self._max - n)
        return pt
