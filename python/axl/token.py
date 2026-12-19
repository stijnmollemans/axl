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
    sig  bytes  Ed25519 signature by iss over the map without sig
"""
import hashlib
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from .cbor import decode, encode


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


def issue(signer, aud, to, ops, exp, lim=None, nbf=None, parent=None):
    body = {"iss": signer.public, "aud": aud, "to": to, "ops": sorted(ops), "exp": int(exp)}
    if lim:
        body["lim"] = {k: list(v) for k, v in lim.items()}
    if nbf is not None:
        body["nbf"] = int(nbf)
    if parent is not None:
        body["prf"] = token_hash(parent)
    body["sig"] = signer.sign(encode({k: v for k, v in body.items() if k != "sig"}))
    return encode(body)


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


def verify_chain(chain, root, holder, op, target, args=None, now=None):
    """Verify a delegation chain [root_token, ..., leaf_token] (each as bytes).

    root:   public key the verifier trusts (usually its owner).
    holder: public key of the peer presenting the chain (from the Noise handshake).
    Returns the decoded leaf token or raises TokenError.
    """
    now = time.time() if now is None else now
    args = args or {}
    if not chain:
        raise TokenError("empty chain")
    prev, prev_bytes = None, None
    for raw in chain:
        tok = decode(raw)
        if not isinstance(tok, dict):
            raise TokenError("token must be a map")
        _check_sig(tok)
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
            for k, (lo, hi) in prev.get("lim", {}).items():
                clo, chi = tok.get("lim", {}).get(k, (None, None))
                if clo is None or clo < lo or chi > hi:
                    raise TokenError(f"delegation widens limit '{k}'")
        prev, prev_bytes = tok, raw
    if prev["aud"] != holder:
        raise TokenError("token not addressed to this peer")
    if op not in prev["ops"]:
        raise TokenError(f"op '{op}' not allowed")
    if not _matches(target, prev["to"]):
        raise TokenError(f"target '{target}' not allowed")
    for k, (lo, hi) in prev.get("lim", {}).items():
        if k in args and not (lo <= args[k] <= hi):
            raise TokenError(f"argument '{k}'={args[k]} outside [{lo}, {hi}]")
    return prev
