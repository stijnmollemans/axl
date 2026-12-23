"""Volmandaat capability tokens: signed, attenuable, verifiable offline.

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
    bud  map    optional budget over the token's whole life, counted by the device (SPEC §5.9):
                {"n": 10} at most 10 calls; {"sum": {"amount": 2000}} the amounts of all calls
                together stay at or below 2000; with "per": 86400 (seconds) or "per": "month" the
                count starts again in every period
    apr  map    optional approval rule (SPEC §5.10): {"k": key} every call needs a signed approval
                of that exact call by the holder of key; with "or": [keys] a signature by any one of
                them will do instead; with "n": 2 two different people of k and "or" must sign; with
                "free": {"amount": [0, 500]} only the calls outside those bounds need one
    sig  bytes  Ed25519 signature by iss over the map without sig

bud and apr are not narrowed by delegation: a verifier applies the budget and the approval rule of
EVERY token in a chain, so a delegated token can add to them but never escape them.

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
          pq=None, aud_pq=None, bud=None, apr=None):
    """Issue a token. pq (a PQSigner) and aud_pq (pq_id of the holder's ML-DSA key) add the
    post-quantum signature; give both or neither.

    bud: a budget, {"n": calls} and/or {"sum": {argument: maximum}}, with optional "per": seconds or
    "month" when the budget is for every period and not for the whole life of the token.
    apr: an approval rule, {"k": approver's Ed25519 key} with optional "or": [keys of deputies, any
    one signature is enough], "n": how many different people of k and "or" must sign, and
    "free": {argument: [lo, hi]}."""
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
    if bud is not None:
        body["bud"] = {k: (dict(v) if k == "sum" else v) for k, v in bud.items()}
    if apr is not None:
        body["apr"] = {k: ({a: list(b) for a, b in v.items()} if k == "free" else list(v) if k == "or" else v)
                       for k, v in apr.items()}
    if bud is not None or apr is not None:
        _check_terms(body)  # never sign a rule that no verifier would accept
    if pq is not None:
        if not (isinstance(aud_pq, bytes) and len(aud_pq) == 32):
            raise TokenError("aud_pq must be the 32-byte pq id of the holder")
        body["pqk"], body["apq"] = pq.public, aud_pq
        body["pqs"] = pq.sign(encode(body), PQ_TOKEN_CONTEXT)
    body["sig"] = signer.sign(encode({k: v for k, v in body.items() if k != "sig"}))
    return encode(body)


_PQ_FIELDS = ("pqk", "apq", "pqs")
_FIELDS = {"iss", "aud", "to", "ops", "lim", "nbf", "exp", "prf", "rsc", "nce", "bud", "apr", "sig", *_PQ_FIELDS}
BUDGET_MAX_ARGS = 8       # arguments one budget can add up
MAX_DEPUTIES = 3          # keys in the "or" of one approval rule
BUDGET_MAX_CALLS = 2 ** 32
MAX_PERIOD = 366 * 86400  # longest period of a budget, in seconds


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
        raise TokenError("ops must be a non-empty list of Volmandaat verbs")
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
    _bounds(tok.get("lim", {}), "lim")
    _check_terms(tok)


def _bounds(v, what):
    if not isinstance(v, dict):
        raise TokenError(f"{what} must be a map")
    for k, b in v.items():
        if not (isinstance(k, str) and isinstance(b, list) and len(b) == 2
                and all(_num(x) for x in b) and b[0] <= b[1]):
            raise TokenError(f"{what} '{k}' must be [lo, hi] numbers")


def _check_terms(tok):
    """The shape of a budget (bud) and an approval rule (apr)."""
    if "bud" in tok:
        bud = tok["bud"]
        if not (isinstance(bud, dict) and set(bud) & {"n", "sum"} and set(bud) <= {"n", "sum", "per"}):
            raise TokenError("bud must be a map with n and/or sum, and optionally per")
        if "per" in bud:
            per = bud["per"]
            if not (type(per) is int and 1 <= per <= MAX_PERIOD or isinstance(per, str) and per == "month"):
                raise TokenError(f"bud per must be 1 to {MAX_PERIOD} seconds or 'month'")
            if tok.get("nbf", 0) < 0:  # periods are counted from nbf
                raise TokenError("a budget per period needs an nbf of 0 or later")
        if "n" in bud and not (type(bud["n"]) is int and 1 <= bud["n"] <= BUDGET_MAX_CALLS):
            raise TokenError(f"bud n must be a whole number from 1 to {BUDGET_MAX_CALLS}")
        if "sum" in bud:
            sums = bud["sum"]
            if not (isinstance(sums, dict) and 1 <= len(sums) <= BUDGET_MAX_ARGS):
                raise TokenError(f"bud sum must name 1 to {BUDGET_MAX_ARGS} arguments")
            for k, v in sums.items():
                if not (isinstance(k, str) and _num(v) and v == v and 0 <= v < 2 ** 64):
                    raise TokenError(f"bud sum '{k}' must be a number from 0 to below 2^64")
    if "apr" in tok:
        apr = tok["apr"]
        if not (isinstance(apr, dict) and set(apr) <= {"k", "or", "n", "free"}
                and isinstance(apr.get("k"), bytes) and len(apr["k"]) == 32):
            raise TokenError("apr must be a map with k (a 32-byte key) and optionally or, n and free")
        if "or" in apr and not (isinstance(apr["or"], list) and 1 <= len(apr["or"]) <= MAX_DEPUTIES
                                and all(isinstance(k, bytes) and len(k) == 32 for k in apr["or"])):
            raise TokenError(f"apr or must be a list of 1 to {MAX_DEPUTIES} 32-byte keys")
        if len({apr["k"], *apr.get("or", ())}) != 1 + len(apr.get("or", ())):
            raise TokenError("no key may appear twice in apr")
        # one signature is the rule without n; more than there are people can never be met
        if "n" in apr and not (type(apr["n"]) is int and 2 <= apr["n"] <= 1 + len(apr.get("or", ()))):
            raise TokenError("apr n must be a whole number from 2 to the number of keys in k and or")
        if "free" in apr:
            _bounds(apr["free"], "apr free")
            if not apr["free"]:
                raise TokenError("apr free must name at least one argument")


def chain_terms(chain):
    """The budgets and approval rules of a chain that verify_chain accepted, root first:
    [{"h": token hash, "path": hashes of the tokens above it (root first), "exp": ..., "nbf": ...,
    "bud": ... or None, "apr": ... or None}], only the tokens that carry one. Each applies to
    every call made with the chain (SPEC §5.9, §5.10)."""
    out, path = [], []
    for raw in chain:
        tok, h = decode(raw), token_hash(raw)
        if isinstance(tok, dict) and ("bud" in tok or "apr" in tok):
            out.append({"h": h, "path": tuple(path), "exp": tok["exp"], "nbf": tok.get("nbf", 0),
                        "bud": tok.get("bud"), "apr": tok.get("apr")})
        path.append(h)
    return out


def _narrows(tok, prev, prev_bytes):
    """A delegated token must come from the holder of the token above it and stay inside it."""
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


def chain_links(chain, root):
    """Check that `chain` is a delegation chain from `root` that could be used: signatures, and
    every token comes from the holder of the one above it and stays inside it. Return the decoded
    tokens. Validity in time, the holder and the call are NOT checked: this is for statements
    about a token (a withdrawal, SPEC §5.11), not for using it. Raises TokenError."""
    try:
        if not isinstance(chain, (list, tuple)) or not 1 <= len(chain) <= 8:
            raise TokenError("chain must hold 1 to 8 tokens")
        toks, prev_raw = [], None
        for raw in chain:
            if not isinstance(raw, bytes):
                raise TokenError("a token is bytes")
            tok = decode(raw)
            _check_schema(tok)
            # who it claims to come from first: a stranger's chain costs no signature check
            if not toks:
                if tok["iss"] != root or "prf" in tok:
                    raise TokenError("root token not issued by trusted key")
            else:
                _narrows(tok, toks[-1], prev_raw)
            _check_sig(tok)
            toks.append(tok)
            prev_raw = raw
        return toks
    except TokenError:
        raise
    except (CBORError, TypeError, ValueError, KeyError, AttributeError) as e:
        raise TokenError(f"malformed token: {e}") from e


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
    """Does every target that matches child match parent? Only a last "*" is a wildcard: it is not
    part of the text that is compared, or "a*" would fit inside "a**"."""
    if parent.endswith("*"):
        return (child[:-1] if child.endswith("*") else child).startswith(parent[:-1])
    return child == parent


def _matches(target, pattern):
    return target.startswith(pattern[:-1]) if pattern.endswith("*") else target == pattern


def verify_chain(chain, root, holder, op, target, args=None, now=None, verifier=None,
                 require_pq=False, root_pq=None, holder_pq=None, sig_cache=None, terms=False):
    """Verify a delegation chain [root_token, ..., leaf_token] (each as bytes).

    root:     public key the verifier trusts (usually its owner).
    holder:   Ed25519 key of the peer presenting the chain (proven by its hello).
    args:     the arguments of the call with their names as the message carries them: plain
              values, not the text form with its "~" escape (a host passes axl_to_json(args)).
    verifier: our own Ed25519 key; tokens carrying rsc must name it.
    require_pq: every token must also carry a valid ML-DSA-87 signature (post-quantum mode).
    root_pq:  pq id (BLAKE2s of the ML-DSA key) of the trusted root; holder_pq: pq id of the
              peer, proven by its hello. Both are needed with require_pq. Without require_pq a
              post-quantum signature that is present must still be valid and chain correctly.
    sig_cache: an optional set kept by the caller for one connection. Tokens whose signatures were
              verified are remembered by the hash of their exact bytes, so a chain that is checked
              again (per tool, per plan step) costs no further signature checks. Every other check
              is always repeated.
    terms:    say True only if you enforce budgets and approval rules yourself (chain_terms,
              volmandaat.guard; ToolHost does). Otherwise a chain in which any token carries bud or apr
              is refused: a verifier that cannot count or check approvals must not let the call
              through as if the rule were not there.
    Returns the decoded leaf token or raises TokenError (never another exception).
    """
    try:
        if require_pq and not (isinstance(root_pq, bytes) and len(root_pq) == 32
                               and isinstance(holder_pq, bytes) and len(holder_pq) == 32):
            raise TokenError("post-quantum verification needs the root's and the peer's pq id")
        leaf = _verify(chain, root, holder, op, target, args, now, verifier, require_pq, root_pq, holder_pq,
                       sig_cache)
        if not terms and chain_terms(chain):
            raise TokenError("this right carries a budget or an approval rule, which this verifier does not enforce")
        if op not in ("call", "discover", "describe") and chain_terms(chain):
            # a budget counts calls and an approval names one call: no other verb can be held to them
            raise TokenError(f"a right with a budget or an approval rule covers calls, not '{op}'")
        return leaf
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
            _narrows(tok, prev, prev_bytes)
        prev, prev_bytes = tok, raw
    if prev["aud"] != holder:
        raise TokenError("token not addressed to this peer")
    if "apq" in prev and holder_pq is not None and prev["apq"] != holder_pq:
        raise TokenError("token not addressed to this peer's post-quantum key")
    if op not in prev["ops"]:
        raise TokenError(f"op '{op}' not allowed")
    if not _matches(target, prev["to"]):
        raise TokenError(f"target '{target}' not allowed")
    # the names in lim are the names of the arguments as the message carries them (no "~" escape)
    if prev.get("lim") and not isinstance(args, dict):
        raise TokenError("this right bounds named arguments, and the call has none by name")
    for k, (lo, hi) in prev.get("lim", {}).items():
        if k in args and not (_num(args[k]) and lo <= args[k] <= hi):
            # only a number is repeated: text here can come from outside (SPEC §5.4)
            raise TokenError(f"argument '{k}'={args[k]} outside [{lo}, {hi}]" if _num(args[k]) else
                             f"argument '{k}' must be a number in [{lo}, {hi}]")
    return prev
