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


def token_hash(token_bytes):
    return hashlib.blake2s(token_bytes).digest()


def issue(signer, aud, to, ops, exp, lim=None, nbf=None, parent=None, rsc=None, nonce=True):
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
    body["sig"] = signer.sign(encode({k: v for k, v in body.items() if k != "sig"}))
    return encode(body)


_FIELDS = {"iss", "aud", "to", "ops", "lim", "nbf", "exp", "prf", "rsc", "nce", "sig"}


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
    if "nce" in tok and not isinstance(tok["nce"], bytes):
        raise TokenError("nce must be bytes")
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


def _pattern_within(child, parent):
    if parent.endswith("*"):
        return child.startswith(parent[:-1])
    return child == parent


def _matches(target, pattern):
    return target.startswith(pattern[:-1]) if pattern.endswith("*") else target == pattern


def verify_chain(chain, root, holder, op, target, args=None, now=None, verifier=None):
    """Verify a delegation chain [root_token, ..., leaf_token] (each as bytes).

    root:     public key the verifier trusts (usually its owner).
    holder:   Ed25519 key of the peer presenting the chain (proven by its hello).
    verifier: our own Ed25519 key; tokens carrying rsc must name it.
    Returns the decoded leaf token or raises TokenError (never another exception).
    """
    try:
        return _verify(chain, root, holder, op, target, args, now, verifier)
    except TokenError:
        raise
    except (CBORError, TypeError, ValueError, KeyError, AttributeError) as e:
        raise TokenError(f"malformed token: {e}") from e


def _verify(chain, root, holder, op, target, args, now, verifier):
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
        _check_sig(tok)
        if "rsc" in tok and tok["rsc"] != verifier:
            raise TokenError("token is for another device or service")
        if tok.get("nbf", 0) > now or tok["exp"] <= now:
            raise TokenError("token not valid at this time")
        if prev is None:
            if tok["iss"] != root:
                raise TokenError("root token not issued by trusted key")
            if "prf" in tok:
                raise TokenError("root token must not have prf")
        else:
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
    if op not in prev["ops"]:
        raise TokenError(f"op '{op}' not allowed")
    if not _matches(target, prev["to"]):
        raise TokenError(f"target '{target}' not allowed")
    for k, (lo, hi) in prev.get("lim", {}).items():
        if k in args and not (_num(args[k]) and lo <= args[k] <= hi):
            raise TokenError(f"argument '{k}'={args[k]} outside [{lo}, {hi}]")
    return prev
