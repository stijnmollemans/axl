"""AXL capability tokens: signed, attenuable, verifiable offline.

A token is a deterministic CBOR map:
    iss  bytes  Ed25519 public key of the issuer (who holds the right)
    aud  bytes  Ed25519 public key of the holder (who receives it)
    to   text   pattern of allowed targets: exact name, or prefix ending in "*"
    ops  list   allowed verbs, e.g. ["call", "sub"]
    lim  map    optional argument bounds: {"pct": [0, 60]}
    nbf  int    not valid before (epoch seconds)
    exp  int    expires at (epoch seconds)
    prf  bytes  BLAKE2s hash of the parent token (delegation only)
    rsc  bytes  optional: Ed25519 key of the device or service this token is for
                (prevents a token being used at another device of the same owner)
    nce  bytes  optional random nonce, makes every token unique
    sig  bytes  Ed25519 signature by iss over the map without sig

Post-quantum signature (optional; required in the post-quantum mode, SPEC §5.6):
    pqk  bytes  ML-DSA-87 public key of the issuer (FIPS 204, 2592 bytes)
    apq  bytes  BLAKE2s hash of the holder's ML-DSA-87 public key (32 bytes)
    pqs  bytes  ML-DSA-87 signature by pqk over the map without sig and pqs (context "AXL/1 token")
The Ed25519 signature covers pqk, apq and pqs, so both signatures must hold and neither can be
replaced on its own.

A limited argument (lim) that is absent from a call is allowed; a present one must be a
number (not a boolean) inside [lo, hi].
"""
import hashlib
import os
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from .cbor import CBORError, decode, encode
from .message import OPS


class TokenError(ValueError):
    pass


class Signer:
    def __init__(self, private=None):
        self._sk = Ed25519PrivateKey.from_private_bytes(private) if private else Ed25519PrivateKey.generate()
        self.public = self._sk.public_key().public_bytes(serialization.Encoding.Raw,
                                                         serialization.PublicFormat.Raw)

    def sign(self, data):
        return self._sk.sign(data)


PQ_KEYLEN, PQ_SIGLEN = 2592, 4627  # ML-DSA-87 (FIPS 204)
NONCE_MAX = 32  # longest nce: a token cannot be padded to any size
PQ_TOKEN_CONTEXT = b"AXL/1 token"
_MLDSA = None


def _mldsa():
    """The ML-DSA module of `cryptography`, checked once (version 48 or later)."""
    global _MLDSA
    if _MLDSA is None:
        try:
            from cryptography.hazmat.primitives.asymmetric import mldsa
            mldsa.MLDSA87PrivateKey.generate()
        except Exception as e:  # pragma: no cover - depends on the installed cryptography
            raise TokenError("post-quantum signatures need cryptography >= 48 with ML-DSA support") from e
        _MLDSA = mldsa
    return _MLDSA


def pq_signatures_available():
    """True if ML-DSA-87 signatures can be made and checked here."""
    try:
        _mldsa()
        return True
    except TokenError:
        return False


def pq_id(public):
    """The 32-byte name of an ML-DSA public key: its BLAKE2s hash. Used for pins and in tokens."""
    return hashlib.blake2s(bytes(public)).digest()


class PQSigner:
    """An ML-DSA-87 identity (FIPS 204) next to the Ed25519 one.

    private: the 32-byte seed. public: the 2592-byte key. id: BLAKE2s(public), 32 bytes.
    """

    def __init__(self, private=None):
        k = _mldsa().MLDSA87PrivateKey
        try:
            self._sk = k.from_seed_bytes(bytes(private)) if private else k.generate()
        except ValueError as e:
            raise TokenError("an ML-DSA-87 private key is a 32-byte seed") from e
        self.public = self._sk.public_key().public_bytes_raw()
        self.id = pq_id(self.public)

    @property
    def private(self):
        return self._sk.private_bytes_raw()

    def sign(self, data, context):
        return self._sk.sign(data, context)


def pq_verify(public, sig, data, context):
    """Check an ML-DSA-87 signature; raises TokenError when it does not hold."""
    if not (isinstance(public, bytes) and len(public) == PQ_KEYLEN
            and isinstance(sig, bytes) and len(sig) == PQ_SIGLEN):
        raise TokenError("ML-DSA-87 key must be 2592 bytes and signature 4627 bytes")
    try:
        _mldsa().MLDSA87PublicKey.from_public_bytes(public).verify(sig, data, context)
    except (InvalidSignature, ValueError) as e:
        raise TokenError("bad post-quantum signature") from e


def token_hash(token_bytes):
    return hashlib.blake2s(token_bytes).digest()


def issue(signer, aud, to, ops, exp, lim=None, nbf=None, parent=None, rsc=None, nonce=True,
          pq=None, aud_pq=None):
    """Issue a token. pq (a PQSigner) and aud_pq (pq_id of the holder's ML-DSA key) add the
    post-quantum signature; give both or neither."""
    if (pq is None) != (aud_pq is None):
        raise TokenError("a post-quantum token needs both pq (our PQSigner) and aud_pq (the holder's pq id)")
    body = {"iss": signer.public, "aud": aud, "to": to, "ops": sorted(ops), "exp": int(exp)}
    if rsc is not None:
        body["rsc"] = rsc
    if nonce:
        body["nce"] = os.urandom(12)
    if lim:
        body["lim"] = {k: list(v) for k, v in lim.items()}
    if nbf is not None:
        body["nbf"] = int(nbf)
    if parent is not None:
        body["prf"] = token_hash(parent)
    if pq is not None:
        if not (isinstance(aud_pq, bytes) and len(aud_pq) == 32):
            raise TokenError("aud_pq must be the 32-byte pq id of the holder")
        body["pqk"], body["apq"] = pq.public, aud_pq
        body["pqs"] = pq.sign(encode(body), PQ_TOKEN_CONTEXT)
    body["sig"] = signer.sign(encode({k: v for k, v in body.items() if k != "sig"}))
    return encode(body)


_PQ_FIELDS = ("pqk", "apq", "pqs")
_FIELDS = {"iss", "aud", "to", "ops", "lim", "nbf", "exp", "prf", "rsc", "nce", "sig", *_PQ_FIELDS}


def _num(x):
    return type(x) in (int, float)


def _check_schema(tok):
    if not isinstance(tok, dict) or not set(tok) <= _FIELDS:
        raise TokenError("token must be a map with known fields only")
    for f in ("iss", "aud"):
        if not (isinstance(tok.get(f), bytes) and len(tok[f]) == 32):
            raise TokenError(f"{f} must be a 32-byte key")
    if not (isinstance(tok.get("sig"), bytes) and len(tok["sig"]) == 64):
        raise TokenError("sig must be 64 bytes")
    if not isinstance(tok.get("to"), str) or not tok["to"]:
        raise TokenError("to must be non-empty text")
    ops = tok.get("ops")
    if not (isinstance(ops, list) and ops and all(isinstance(o, str) and o in OPS for o in ops)):
        raise TokenError("ops must be a non-empty list of AXL verbs")
    for f in ("exp", "nbf"):
        if f in tok and type(tok[f]) is not int:
            raise TokenError(f"{f} must be whole epoch seconds")
    if "exp" not in tok:
        raise TokenError("exp is required")
    for f in ("prf", "rsc"):
        if f in tok and not (isinstance(tok[f], bytes) and len(tok[f]) == 32):
            raise TokenError(f"{f} must be 32 bytes")
    if "nce" in tok and not (isinstance(tok["nce"], bytes) and len(tok["nce"]) <= NONCE_MAX):
        raise TokenError(f"nce must be at most {NONCE_MAX} bytes")
    if any(f in tok for f in _PQ_FIELDS):
        if not all(f in tok for f in _PQ_FIELDS):
            raise TokenError("pqk, apq and pqs go together")
        if not (isinstance(tok["pqk"], bytes) and len(tok["pqk"]) == PQ_KEYLEN):
            raise TokenError("pqk must be a 2592-byte ML-DSA-87 key")
        if not (isinstance(tok["apq"], bytes) and len(tok["apq"]) == 32):
            raise TokenError("apq must be 32 bytes")
        if not (isinstance(tok["pqs"], bytes) and len(tok["pqs"]) == PQ_SIGLEN):
            raise TokenError("pqs must be a 4627-byte ML-DSA-87 signature")
    lim = tok.get("lim", {})
    if not isinstance(lim, dict):
        raise TokenError("lim must be a map")
    for k, v in lim.items():
        if not (isinstance(k, str) and isinstance(v, list) and len(v) == 2
                and all(_num(x) for x in v) and v[0] <= v[1]):
            raise TokenError(f"lim '{k}' must be [lo, hi] numbers")


def _check_sig(tok):
    body = {k: v for k, v in tok.items() if k != "sig"}
    try:
        Ed25519PublicKey.from_public_bytes(tok["iss"]).verify(tok["sig"], encode(body))
    except (InvalidSignature, KeyError, ValueError) as e:
        raise TokenError("bad signature") from e
    if "pqs" in tok:
        pq_verify(tok["pqk"], tok["pqs"], encode({k: v for k, v in tok.items() if k not in ("sig", "pqs")}),
                  PQ_TOKEN_CONTEXT)


def _pattern_within(child, parent):
    if parent.endswith("*"):
        return child.startswith(parent[:-1])
    return child == parent


def _matches(target, pattern):
    return target.startswith(pattern[:-1]) if pattern.endswith("*") else target == pattern


def verify_chain(chain, root, holder, op, target, args=None, now=None, verifier=None,
                 require_pq=False, root_pq=None, holder_pq=None, sig_cache=None):
    """Verify a delegation chain [root_token, ..., leaf_token] (each as bytes).

    root:     public key the verifier trusts (usually its owner).
    holder:   Ed25519 key of the peer presenting the chain (proven by its hello).
    verifier: our own Ed25519 key; tokens carrying rsc must name it.
    require_pq: every token must also carry a valid ML-DSA-87 signature (post-quantum mode).
    root_pq:  pq id (BLAKE2s of the ML-DSA key) of the trusted root; holder_pq: pq id of the
              peer, proven by its hello. Both are needed with require_pq. Without require_pq a
              post-quantum signature that is present must still be valid and chain correctly.
    sig_cache: an optional set kept by the caller for one connection. Tokens whose signatures were
              verified are remembered by the hash of their exact bytes, so a chain that is checked
              again (per tool, per plan step) costs no further signature checks. Every other check
              is always repeated.
    Returns the decoded leaf token or raises TokenError (never another exception).
    """
    try:
        if require_pq and not (isinstance(root_pq, bytes) and len(root_pq) == 32
                               and isinstance(holder_pq, bytes) and len(holder_pq) == 32):
            raise TokenError("post-quantum verification needs the root's and the peer's pq id")
        return _verify(chain, root, holder, op, target, args, now, verifier, require_pq, root_pq, holder_pq,
                       sig_cache)
    except TokenError:
        raise
    except (CBORError, TypeError, ValueError, KeyError, AttributeError) as e:
        raise TokenError(f"malformed token: {e}") from e


SIG_CACHE_MAX = 64


def _verify(chain, root, holder, op, target, args, now, verifier, require_pq=False, root_pq=None,
            holder_pq=None, sig_cache=None):
    now = time.time() if now is None else now
    args = args or {}
    if not chain or len(chain) > 8:
        raise TokenError("chain must hold 1 to 8 tokens")
    if not isinstance(target, str):
        raise TokenError("target must be text (expand dictionary indices before verifying)")
    prev, prev_bytes = None, None
    for raw in chain:
        tok = decode(raw)
        _check_schema(tok)
        if sig_cache is None:
            _check_sig(tok)
        else:
            h = token_hash(raw)
            if h not in sig_cache:
                _check_sig(tok)
                if len(sig_cache) >= SIG_CACHE_MAX:
                    sig_cache.clear()
                sig_cache.add(h)
        has_pq = "pqs" in tok
        if require_pq and not has_pq:
            raise TokenError("token has no post-quantum signature (required in post-quantum mode)")
        if "rsc" in tok and tok["rsc"] != verifier:
            raise TokenError("token is for another device or service")
        if tok.get("nbf", 0) > now or tok["exp"] <= now:
            raise TokenError("token not valid at this time")
        if prev is None:
            if tok["iss"] != root:
                raise TokenError("root token not issued by trusted key")
            if "prf" in tok:
                raise TokenError("root token must not have prf")
            if has_pq and root_pq is not None and pq_id(tok["pqk"]) != root_pq:
                raise TokenError("root token not signed by the trusted post-quantum key")
        else:
            if has_pq and "apq" in prev and pq_id(tok["pqk"]) != prev["apq"]:
                raise TokenError("delegation not signed by the previous holder's post-quantum key")
            if has_pq and "apq" not in prev:
                raise TokenError("a post-quantum delegation needs a post-quantum parent")
            if tok["iss"] != prev["aud"]:
                raise TokenError("delegation not issued by previous holder")
            if tok.get("prf") != token_hash(prev_bytes):
                raise TokenError("prf does not match parent")
            if not set(tok["ops"]) <= set(prev["ops"]):
                raise TokenError("delegation widens ops")
            if not _pattern_within(tok["to"], prev["to"]):
                raise TokenError("delegation widens target")
            if tok["exp"] > prev["exp"]:
                raise TokenError("delegation outlives parent")
            if "rsc" in prev and tok.get("rsc") != prev["rsc"]:
                raise TokenError("delegation drops or changes rsc")
            for k, (lo, hi) in prev.get("lim", {}).items():
                child = tok.get("lim", {}).get(k)
                if child is None or child[0] < lo or child[1] > hi:
                    raise TokenError(f"delegation widens limit '{k}'")
        prev, prev_bytes = tok, raw
    if prev["aud"] != holder:
        raise TokenError("token not addressed to this peer")
    if "apq" in prev and holder_pq is not None and prev["apq"] != holder_pq:
        raise TokenError("token not addressed to this peer's post-quantum key")
    if op not in prev["ops"]:
        raise TokenError(f"op '{op}' not allowed")
    if not _matches(target, prev["to"]):
        raise TokenError(f"target '{target}' not allowed")
    for k, (lo, hi) in prev.get("lim", {}).items():
        if k in args and not (_num(args[k]) and lo <= args[k] <= hi):
            raise TokenError(f"argument '{k}'={args[k]} outside [{lo}, {hi}]")
    return prev
