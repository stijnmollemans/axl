"""Noise Protocol Framework (rev 34) subset for AXL v1.

Fixed suite: 25519_ChaChaPoly_BLAKE2s. Patterns: NN, KK, IK, XX, N, K.
Only primitives from the `cryptography` package and hashlib are used.
"""
import hashlib
import hmac

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives import serialization

SUITE = "25519_ChaChaPoly_BLAKE2s"
DHLEN, HASHLEN, BLOCKLEN = 32, 32, 64
MAX_NONCE = 2**64 - 1

# pre-messages, then message patterns
PATTERNS = {
    "N":  ([], ["s"], [["e", "es"]]),
    "K":  (["s"], ["s"], [["e", "es", "ss"]]),
    "NN": ([], [], [["e"], ["e", "ee"]]),
    "KK": (["s"], ["s"], [["e", "es", "ss"], ["e", "ee", "se"]]),
    "IK": ([], ["s"], [["e", "es", "s", "ss"], ["e", "ee", "se"]]),
    "XX": ([], [], [["e"], ["e", "ee", "s", "es"], ["s", "se"]]),
}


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
        return self._sk.exchange(X25519PublicKey.from_public_bytes(public))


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
        self.pattern, self.initiator = pattern, initiator
        self.s, self.rs, self.e, self.re = s, rs, None, None
        self._fixed_e = _e  # test vectors only
        self.ss = SymmetricState(f"Noise_{pattern}_{SUITE}")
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
        if self.complete or not self._my_turn():
            raise NoiseError("not our turn to write")
        out = b""
        for t in self.msgs[self.step]:
            if t == "e":
                self.e = self._fixed_e or KeyPair()
                out += self.e.public
                self.ss.mix_hash(self.e.public)
            elif t == "s":
                out += self.ss.encrypt_and_hash(self.s.public)
            else:
                self.ss.mix_key(self._dh(t))
        out += self.ss.encrypt_and_hash(payload)
        self._advance()
        return out

    def read(self, message):
        if self.complete or self._my_turn():
            raise NoiseError("not our turn to read")
        message = bytes(message)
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
                self.rs = self.ss.decrypt_and_hash(message[i:i + n])
                i += n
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
            self.result = Transport(send, recv, self.ss.h, self.rs, one_way=len(self.msgs) == 1)


class Transport:
    """Encrypted channel after the handshake. Every message carries a 16-byte tag."""

    def __init__(self, send, recv, handshake_hash, remote_static, one_way=False):
        self._send, self._recv = send, recv
        self.handshake_hash = handshake_hash
        self.remote_static = remote_static
        self.one_way = one_way

    def encrypt(self, plaintext):
        return self._send.encrypt(b"", plaintext)

    def decrypt(self, ciphertext):
        return self._recv.decrypt(b"", bytes(ciphertext))
