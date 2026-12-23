"""Noise Protocol Framework (rev 34) subset for Volmandaat v1.

Three security modes, chosen by the pattern (SPEC §5.5):

classic   25519_ChaChaPoly_BLAKE2s. Patterns NN, KK, IK, XX, N, K.
          With a pre-shared key (32 bytes, the Noise "psk" modifier): Npsk0, Kpsk0, NNpsk0, KKpsk0,
          IKpsk2, XXpsk3. Same sizes, so it fits the smallest chips and one-packet links; recorded
          traffic stays secret from a quantum computer as long as that key stays secret (SPEC §5.5.3).
hybrid    25519+MLKEM768_ChaChaPoly_BLAKE2s. Patterns NNhfs, XXhfs, IKhfs, KKhfs add an ephemeral
          ML-KEM-768 exchange (FIPS 203) to the X25519 exchanges, following the Noise "hfs"
          extension (tokens e1 and ekem1). Secret as long as X25519 or ML-KEM holds.
pq        MLKEM1024_ChaChaPoly_BLAKE2s. Patterns pqNN, pqXX, pqIK, pqKK replace every
          Diffie-Hellman by ML-KEM-1024, following PQNoise (Angel, Dowling, Hülsing, Schwabe,
          Wiggers, CCS 2022; tokens ekem and skem). Static keys are ML-KEM keys (KemKeyPair).
          No elliptic curve is used; security rests on ML-KEM alone.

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
# classic with a pre-shared symmetric key (Noise rev 34 §9): "psk" = MixKeyAndHash(psk), and every
# "e" is also mixed into the key. psk0 where both sides know each other beforehand (everything is
# covered from the first byte); psk2/psk3 for IK and XX, so the key can be chosen per peer once its
# static key is known (as WireGuard does with IKpsk2).
PSK_PATTERNS = {"N": "Npsk0", "K": "Kpsk0", "NN": "NNpsk0", "KK": "KKpsk0", "IK": "IKpsk2", "XX": "XXpsk3"}
PATTERNS.update({
    "Npsk0": ([], ["s"], [["psk", "e", "es"]]),
    "Kpsk0": (["s"], ["s"], [["psk", "e", "es", "ss"]]),
    "NNpsk0": ([], [], [["psk", "e"], ["e", "ee"]]),
    "KKpsk0": (["s"], ["s"], [["psk", "e", "es", "ss"], ["e", "ee", "se"]]),
    "IKpsk2": ([], ["s"], [["e", "es", "s", "ss"], ["e", "ee", "se", "psk"]]),
    "XXpsk3": ([], [], [["e"], ["e", "ee", "s", "es"], ["s", "se", "psk"]]),
})
PSKLEN = 32
# Reopening a channel (SPEC §5.8): a short handshake keyed by a ticket both ends kept from an
# earlier channel. psk2, so the first message can name the ticket before its key is mixed in.
RESUME_PATTERN = "NNpsk2"
PATTERNS[RESUME_PATTERN] = ([], [], [["e"], ["e", "ee", "psk"]])
_PSK_NAMES = frozenset(PSK_PATTERNS.values()) | {RESUME_PATTERN}
RESUME_LABEL = b"AXL/1 resume"
TICKET_IDLEN = 16
SUITE_HFS = "25519+MLKEM768_ChaChaPoly_BLAKE2s"
KEM_PUBLEN, KEM_CTLEN = 1184, 1088  # ML-KEM-768 (FIPS 203)

# pure post-quantum (PQNoise): e = ephemeral ML-KEM-1024 public key, ekem = encapsulation to it,
# s = static ML-KEM-1024 public key, skem = encapsulation to the receiver's static key.
PATTERNS.update({
    "pqNN": ([], [], [["e"], ["ekem"]]),
    "pqXX": ([], [], [["e"], ["ekem", "s"], ["skem", "s"], ["skem"]]),
    "pqIK": ([], ["s"], [["skem", "e", "s"], ["ekem", "skem"]]),
    "pqKK": (["s"], ["s"], [["skem", "e"], ["ekem", "skem"]]),
})
SUITE_PQ = "MLKEM1024_ChaChaPoly_BLAKE2s"
PQ_PUBLEN, PQ_CTLEN = 1568, 1568  # ML-KEM-1024 (FIPS 203)

MODES = ("classic", "hybrid", "pq")


def mode_of(pattern):
    """The security mode a pattern belongs to: 'classic', 'hybrid' or 'pq'."""
    if pattern not in PATTERNS:
        raise NoiseError(f"unsupported pattern {pattern}")
    return "pq" if pattern.startswith("pq") else "hybrid" if pattern.endswith("hfs") else "classic"


def has_psk(pattern):
    """True for the patterns that mix in a symmetric key: Npsk0 ... XXpsk3, and NNpsk2 (resume)."""
    mode_of(pattern)
    return pattern in _PSK_NAMES


def base_of(pattern):
    """The Noise base pattern: 'XXhfs' and 'pqXX' are both 'XX'."""
    mode_of(pattern)
    if pattern in _PSK_NAMES:
        return pattern[:-4]
    return pattern.removeprefix("pq").removesuffix("hfs")


def pattern_for(base, mode="classic", psk=False):
    """The pattern name for a base pattern (XX, IK, KK, NN, K, N) in a security mode.

    psk=True gives the classic pattern with a pre-shared key (XX -> XXpsk3)."""
    if mode not in MODES:
        raise NoiseError(f"security mode must be one of {MODES}")
    if psk and mode != "classic":
        raise NoiseError("a pre-shared key goes with the classic mode only")
    name = {"classic": PSK_PATTERNS.get(base, "?") if psk else base, "hybrid": base + "hfs", "pq": "pq" + base}[mode]
    if name not in PATTERNS:
        raise NoiseError(f"pattern {base} is not available in mode {mode}" + (" with a pre-shared key" if psk else ""))
    return name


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
            raise NoiseError("hybrid (hfs) and post-quantum (pq) patterns need cryptography >= 48 "
                             "with ML-KEM support") from e
        _MLKEM = mlkem
    return _MLKEM


def hybrid_available():
    """True if the hybrid (hfs) and post-quantum (pq) patterns can be used here."""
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


pq_available = hybrid_available


class KemKeyPair:
    """Static ML-KEM-1024 key pair for the post-quantum patterns (pqXX, pqIK, pqKK).

    private: the 64-byte seed (FIPS 203 d || z). public: the 1568-byte encapsulation key.
    """

    def __init__(self, private=None):
        k = _mlkem().MLKEM1024PrivateKey
        try:
            self._sk = k.from_seed_bytes(bytes(private)) if private else k.generate()
        except ValueError as e:
            raise NoiseError("an ML-KEM-1024 private key is a 64-byte seed") from e
        self.public = self._sk.public_key().public_bytes_raw()

    @property
    def private(self):
        return self._sk.private_bytes_raw()

    def decapsulate(self, ct):
        return self._sk.decapsulate(ct)


def _kem_public(data):
    """Parse and check an ML-KEM-1024 public key (FIPS 203 input validation)."""
    try:
        return _mlkem().MLKEM1024PublicKey.from_public_bytes(bytes(data))
    except ValueError as e:
        raise NoiseError("invalid ML-KEM public key") from e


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

    def mix_key_and_hash(self, ikm):
        self.ck, temp_h, temp_k = _hkdf(self.ck, ikm, 3)
        self.mix_hash(temp_h)
        self.cs = CipherState(temp_k)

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

    s: our static key pair (if the pattern uses one): a KeyPair, or a KemKeyPair for the pq
    patterns; rs: remote static public key (if known), 32 bytes or 1568 bytes for pq.
    psk: the 32-byte pre-shared key for the psk patterns, or a function that gets the peer's static
    key (None if not known yet) and returns the key, to choose one per peer in IKpsk2 and XXpsk3.
    resume: also derive a ticket (id and key) from the finished handshake, to reopen the channel
    later with NNpsk2 (SPEC §5.8); take it once with Transport.take_ticket().
    """

    def __init__(self, pattern, initiator, s=None, rs=None, prologue=b"AXL/1", _e=None, psk=None,
                 _kem=None, resume=False):
        if pattern not in PATTERNS:
            raise NoiseError(f"unsupported pattern {pattern}")
        pre_i, pre_r, _ = PATTERNS[pattern]
        need_s = (pre_i if initiator else pre_r) or any("s" in m for i_, m in enumerate(PATTERNS[pattern][2]) if (i_ % 2 == 0) == initiator)
        need_rs = pre_r if initiator else pre_i
        if need_s and s is None:
            raise NoiseError(f"pattern {pattern} needs our static key")
        if need_rs and rs is None:
            raise NoiseError(f"pattern {pattern} needs the remote static key")
        self.pq = pattern.startswith("pq")
        if self.pq:
            _mlkem()  # fail early if ML-KEM is unavailable
            if need_s and not isinstance(s, KemKeyPair):
                raise NoiseError(f"pattern {pattern} needs an ML-KEM static key (KemKeyPair)")
            if need_rs:
                _kem_public(rs)
        else:
            if need_s and not isinstance(s, KeyPair):
                raise NoiseError(f"pattern {pattern} needs an X25519 static key (KeyPair)")
            if need_rs and len(rs) != DHLEN:
                raise NoiseError("the remote static key must be 32 bytes")
        self.failed = False
        self.pattern, self.initiator = pattern, initiator
        self.s, self.rs, self.e, self.re = s, rs, None, None
        self._fixed_e = _e  # test vectors only
        self._kem = _kem or {}  # test vectors only: {"seed": 64 bytes, "encaps": f(public) -> (secret, ct)}
        self.psk_mode = pattern in _PSK_NAMES
        self._resume = bool(resume)
        if self._resume and len(PATTERNS[pattern][2]) == 1:
            raise NoiseError(f"pattern {pattern} is one-way: there is no channel to reopen")
        if self.psk_mode:
            if psk is None:
                raise NoiseError(f"pattern {pattern} needs a pre-shared key")
            if not callable(psk) and not (isinstance(psk, (bytes, bytearray)) and len(psk) == PSKLEN):
                raise NoiseError("the pre-shared key must be 32 bytes")
        elif psk is not None:
            raise NoiseError(f"pattern {pattern} takes no pre-shared key: use {PSK_PATTERNS.get(pattern, 'a psk pattern')}")
        self._psk = psk
        self.hfs = pattern.endswith("hfs")
        self.e1, self.re1 = None, None  # our ML-KEM private key, their ML-KEM public key
        if self.hfs:
            _mlkem()  # fail early if ML-KEM is unavailable
        suite = SUITE_PQ if self.pq else SUITE_HFS if self.hfs else SUITE
        self.ss = SymmetricState(f"Noise_{pattern}_{suite}")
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
            self._fail()
            raise

    def _write_pq(self, payload):
        out = b""
        for t in self.msgs[self.step]:
            if t == "e":
                self.e = _mlkem().MLKEM1024PrivateKey.generate()
                pub = self.e.public_key().public_bytes_raw()
                out += pub
                self.ss.mix_hash(pub)
            elif t == "ekem":
                if self.re is None:
                    raise NoiseError("missing key for ekem")
                shared, ct = self.re.encapsulate()
                out += ct
                self.ss.mix_hash(ct)
                self.ss.mix_key(shared)
            elif t == "s":
                out += self.ss.encrypt_and_hash(self.s.public)
            elif t == "skem":
                if self.rs is None:
                    raise NoiseError("missing key for skem")
                shared, ct = _kem_public(self.rs).encapsulate()
                out += self.ss.encrypt_and_hash(ct)
                self.ss.mix_key_and_hash(shared)
            else:  # pragma: no cover - the pattern table holds no other token
                raise NoiseError(f"unexpected token {t}")
        return out

    def _read_pq(self, message):
        i = 0

        def take(n, encrypted):
            nonlocal i
            n += 16 if encrypted and self.ss.cs.k else 0
            if len(message) < i + n:
                raise NoiseError("truncated handshake message")
            part, i = message[i:i + n], i + n
            return part

        for t in self.msgs[self.step]:
            if t == "e":
                pub = take(PQ_PUBLEN, False)
                self.re = _kem_public(pub)
                self.ss.mix_hash(pub)
            elif t == "ekem":
                ct = take(PQ_CTLEN, False)
                if self.e is None:
                    raise NoiseError("missing key for ekem")
                self.ss.mix_hash(ct)
                self.ss.mix_key(self.e.decapsulate(ct))
                self.e = None  # used once
            elif t == "s":
                rs = self.ss.decrypt_and_hash(take(PQ_PUBLEN, True))
                if self.rs is not None and not hmac.compare_digest(rs, self.rs):
                    raise NoiseError("the peer's static key is not the expected one")  # a given key is a pin
                self.rs = rs
                _kem_public(self.rs)
            elif t == "skem":
                ct = self.ss.decrypt_and_hash(take(PQ_CTLEN, True))
                self.ss.mix_key_and_hash(self.s.decapsulate(ct))
            else:  # pragma: no cover
                raise NoiseError(f"unexpected token {t}")
        return i

    def _write(self, payload):
        if self.pq:
            out = self._write_pq(payload) + self.ss.encrypt_and_hash(payload)
            if len(out) > MAX_MESSAGE:
                raise NoiseError("handshake message exceeds 65535 bytes")
            self._advance()
            return out
        out = b""
        for t in self.msgs[self.step]:
            if t == "e":
                self.e = self._fixed_e or KeyPair()
                out += self.e.public
                self.ss.mix_hash(self.e.public)
                if self.psk_mode:
                    self.ss.mix_key(self.e.public)
            elif t == "psk":
                self._mix_psk()
            elif t == "s":
                out += self.ss.encrypt_and_hash(self.s.public)
            elif t == "e1":
                k = _mlkem().MLKEM768PrivateKey
                self.e1 = k.from_seed_bytes(self._kem["seed"]) if "seed" in self._kem else k.generate()
                out += self.ss.encrypt_and_hash(self.e1.public_key().public_bytes_raw())
            elif t == "ekem1":
                shared, ct = self._kem["encaps"](self.re1.public_bytes_raw()) if "encaps" in self._kem \
                    else self.re1.encapsulate()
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
            self._fail()
            raise
        except Exception as e:
            self._fail()
            raise NoiseError(f"malformed handshake message: {e}") from e

    def _read(self, message):
        if self.pq:
            payload = self.ss.decrypt_and_hash(message[self._read_pq(message):])
            self._advance()
            return payload
        i = 0
        for t in self.msgs[self.step]:
            if t == "e":
                self.re = message[i:i + DHLEN]
                if len(self.re) != DHLEN:
                    raise NoiseError("truncated handshake message")
                i += DHLEN
                self.ss.mix_hash(self.re)
                if self.psk_mode:
                    self.ss.mix_key(self.re)
            elif t == "psk":
                self._mix_psk()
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

    def _fail(self):
        self.failed = True
        self._forget()

    def _forget(self):
        """Nothing that could open this handshake later stays here once it is over, done or failed: our
        ephemeral keys, the pre-shared key and the chaining and handshake keys. Python cannot overwrite
        the memory they were in; it can stop holding on to them."""
        self.e = self.e1 = self._psk = self._fixed_e = None
        self.ss.ck = self.ss.cs = None

    def _mix_psk(self):
        psk = self._psk
        if callable(psk):
            try:  # the caller's lookup may not know this peer: that is a refusal, not a crash
                psk = psk(self.rs)
            except Exception as e:
                raise NoiseError("no 32-byte pre-shared key for this peer") from e
        if not isinstance(psk, (bytes, bytearray)) or len(psk) != PSKLEN:
            raise NoiseError("no 32-byte pre-shared key for this peer")
        self.ss.mix_key_and_hash(bytes(psk))

    def _advance(self):
        self.step += 1
        if self.step == len(self.msgs):
            c1, c2 = self.ss.split()
            send, recv = (c1, c2) if self.initiator else (c2, c1)
            ticket = None
            if self._resume:
                # its own HKDF input, so it is independent of the two transport keys (input "")
                tid, tkey = _hkdf(self.ss.ck, RESUME_LABEL, 2)
                ticket = (tid[:TICKET_IDLEN], tkey)
            self.result = Transport(send, recv, self.ss.h, self.rs, one_way=len(self.msgs) == 1,
                                    initiator=self.initiator,
                                    local_static=self.s.public if self.s else None,
                                    pattern=self.pattern,
                                    # pq: the responder's last message carried skem, so the initiator's
                                    # static key is proven only by the first message it sends afterwards
                                    # resume: the initiator shows that it holds the ticket key
                                    # only with its first message after the handshake
                                    confirm_first=not self.initiator and (
                                        self.pattern == RESUME_PATTERN or
                                        (self.pq and "skem" in self.msgs[-1] and len(self.msgs) % 2 == 0)),
                                    ticket=ticket)
            self._forget()


class Transport:
    """Encrypted stream channel after the handshake (TCP, WebSocket, stdio, serial).

    Messages must arrive in order and without loss; every message carries a 16-byte tag.
    For UDP and other lossy links use datagram() instead.
    """

    def __init__(self, send, recv, handshake_hash, remote_static, one_way=False,
                 initiator=True, local_static=None, pattern=None, confirm_first=False, ticket=None):
        self._send, self._recv = send, recv
        self.pattern = pattern
        self.mode = mode_of(pattern) if pattern else "classic"
        self.psk = has_psk(pattern) if pattern else False  # a pre-shared key was mixed in
        # False until the peer's first message has been decrypted, on a pq responder whose peer has
        # not yet shown that it owns its static key (SPEC §5.5.2). Sending is refused until then.
        self.peer_confirmed = not confirm_first
        self.handshake_hash = handshake_hash
        self.remote_static = remote_static
        self.local_static = local_static
        self.initiator = initiator
        self.one_way = one_way
        self._dgram = None
        self._ticket = ticket

    def take_ticket(self):
        """The ticket (16-byte id, 32-byte key) of a handshake made with resume=True; given once,
        then forgotten here. None when there is none."""
        t, self._ticket = self._ticket, None
        return t

    def encrypt(self, plaintext):
        if self._dgram is not None:
            raise NoiseError("transport is in datagram mode")
        if self.one_way and not self.initiator:
            raise NoiseError("one-way pattern: the responder cannot send")
        if len(plaintext) + 16 > MAX_MESSAGE:
            raise NoiseError("transport message exceeds 65535 bytes")
        self._check_confirmed()
        return self._send.encrypt(b"", plaintext)

    def _check_confirmed(self):
        if not self.peer_confirmed:
            if self.pattern == RESUME_PATTERN:
                raise NoiseError("the initiator has not shown that it holds the ticket yet: read its first "
                                 "message before sending (reopened channel)")
            raise NoiseError("the initiator has not proven its static key yet: read its first message "
                             "before sending (post-quantum patterns)")

    def decrypt(self, ciphertext):
        if self._dgram is not None:
            raise NoiseError("transport is in datagram mode")
        if self.one_way and self.initiator:
            raise NoiseError("one-way pattern: the initiator cannot receive")
        if len(ciphertext) > MAX_MESSAGE:
            raise NoiseError("transport message exceeds 65535 bytes")
        out = self._recv.decrypt(b"", bytes(ciphertext))
        self.peer_confirmed = True
        return out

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

    @property
    def pattern(self):
        return self.s.pattern

    @property
    def mode(self):
        return self.s.mode

    def encrypt(self, plaintext):
        if self.s.one_way and not self.s.initiator:
            raise NoiseError("one-way pattern: the responder cannot send")
        if self._send_n >= MAX_NONCE:
            raise NoiseError("nonce exhausted; rekey with a new handshake")
        if len(plaintext) + 24 > MAX_MESSAGE:
            raise NoiseError("datagram exceeds 65535 bytes")
        self.s._check_confirmed()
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
        self.s.peer_confirmed = True
        # only authenticated packets move the window
        if n > self._max:
            shift = n - self._max
            self._bits = ((self._bits << shift) | 1) & ((1 << self.window) - 1) if shift < self.window else 1
            self._max = n
        else:
            self._bits |= 1 << (self._max - n)
        return pt
