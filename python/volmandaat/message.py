"""Volmandaat messages: one data model, two forms.

Binary form: a deterministic CBOR map with small integer keys.
Text form:   a JSON object with short names, readable and writable by any LLM.

    to_binary(text_msg)  -> bytes
    from_binary(bytes)   -> text_msg
    parse_text(str)      -> text_msg (validated)

Text conventions (all reversible):
    bytes      "b64:<base64url, no padding>"
    time       "t:<RFC 3339 UTC, whole seconds>"   (CBOR tag 1, integer epoch seconds)
    untrusted  {"$untrusted": "<text>"}            (CBOR tag UNTRUSTED_TAG)
    escape     a string value, or a map key, that starts with "b64:", "t:", "$" or "~"
               is written with one extra leading "~".
Value rules: nested map keys are text; floats are finite (no NaN or Infinity).
"""
import base64
import binascii
import json
import math
import re
from datetime import datetime, timedelta, timezone

from .cbor import CBORError, Tag, decode, encode

VERSION = 1
UNTRUSTED_TAG = 41800  # provisional, first-come-first-served IANA range; not registered

FIELDS = ["v", "op", "id", "to", "cap", "args", "res", "err", "meta", "ext"]
KEY = {name: i for i, name in enumerate(FIELDS)}
NAME = {i: name for name, i in KEY.items()}

OPS = ["hello", "discover", "describe", "call", "result", "error",
       "sub", "event", "cancel", "delegate"]
OP_CODE = {name: i for i, name in enumerate(OPS)}

REQUIRED = {
    "call": ("to",), "sub": ("to",), "result": ("res",), "event": ("res",),
    "error": ("err",), "describe": ("to",), "delegate": ("cap",),
}

# Maximum plaintext size so that message + 16-byte AEAD tag fits a 65535-byte Noise message.
MAX_PLAINTEXT = 65535 - 16
PROFILE_LIMITS = {"pico": 128, "nano": 512, "core": MAX_PLAINTEXT, "full": MAX_PLAINTEXT}
MAX_TIME = 253402300799  # 9999-12-31T23:59:59Z

_ESCAPE_VALUE = ("~", "b64:", "t:")
_ESCAPE_KEY = ("~", "$")


class VolmandaatError(ValueError):
    pass


def _is_int(x):
    return type(x) is int


def b64e(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def b64d(s):
    """Strict base64url without padding: rejects foreign characters and non-canonical input."""
    if not isinstance(s, str) or any(c not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_" for c in s):
        raise VolmandaatError("bytes must be base64url without padding")
    if len(s) % 4 == 1:
        raise VolmandaatError("invalid base64url length")
    try:
        out = base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
    except (binascii.Error, ValueError) as e:
        raise VolmandaatError("invalid base64url") from e
    if b64e(out) != s:
        raise VolmandaatError("non-canonical base64url")
    return out


# kept for backward compatibility with 0.1.0 callers
_b64e, _b64d = b64e, b64d


_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def _time_to_text(epoch):
    if not _is_int(epoch) or not 0 <= epoch <= MAX_TIME:
        raise VolmandaatError("time must be whole epoch seconds between 1970 and 9999")
    # not fromtimestamp: Windows refuses it after the year 3000
    return "t:" + (_EPOCH + timedelta(seconds=epoch)).strftime("%Y-%m-%dT%H:%M:%SZ")


_TIME = re.compile(r"[0-9]{4}(?:-[0-9]{2}){2}T[0-9]{2}(?::[0-9]{2}){2}Z")


def _text_to_time(s):
    try:
        if not _TIME.fullmatch(s):  # strptime also takes 2026-1-2T3:4:5Z: two texts for one time
            raise ValueError("another form")
        dt = datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError as e:
        raise VolmandaatError("time must look like t:2026-12-19T00:00:00Z (UTC, whole seconds)") from e
    epoch = int(dt.timestamp())
    if epoch < 0:
        raise VolmandaatError("time must be between 1970 and 9999")
    return epoch


def _check_float(x):
    if not math.isfinite(x):
        raise VolmandaatError("NaN and Infinity are not allowed")


# ---- value conversion -------------------------------------------------------

def _text(s):
    """JSON can write half a character ("\\ud800", a lone surrogate). UTF-8 and so the binary form cannot."""
    if not s.isascii():
        try:
            s.encode("utf-8")
        except UnicodeEncodeError:
            raise VolmandaatError("text holds half a character (a lone surrogate)") from None
    return s


MAX_NESTING = 16  # levels below the message map, as in the CBOR decoders (cbor.py, c/src/axl_cbor.c)


def _to_wire(v, depth=1):
    """Text form to wire form. depth: the level of v; the value of a field is at level 1. What this
    accepts, both decoders accept, and the other way round (SPEC §3)."""
    if depth > MAX_NESTING:
        raise VolmandaatError("value nested too deep")
    if isinstance(v, str):
        _text(v)
        if v.startswith("~"):
            return v[1:]
        if v.startswith("b64:"):
            return b64d(v[4:])
        if v.startswith("t:"):
            if depth == MAX_NESTING:  # the number in a tag is one level further down
                raise VolmandaatError("value nested too deep")
            return Tag(1, _text_to_time(v[2:]))
        return v
    if isinstance(v, float):
        _check_float(v)
        return v
    if v is None or isinstance(v, (bool, int)):
        return v
    if isinstance(v, list):
        return [_to_wire(x, depth + 1) for x in v]
    if isinstance(v, dict):
        if len(v) == 1 and "$untrusted" in v:
            if not isinstance(v["$untrusted"], str):
                raise VolmandaatError("$untrusted must hold text")
            if depth == MAX_NESTING:
                raise VolmandaatError("value nested too deep")
            return Tag(UNTRUSTED_TAG, _text(v["$untrusted"]))
        out = {}
        for k, x in v.items():
            if not isinstance(k, str):
                raise VolmandaatError("map keys must be text")
            if k.startswith("$"):
                raise VolmandaatError(f"map key {k!r} is reserved; write '~{k}' for a literal key")
            key = _text(k[1:] if k.startswith("~") else k)
            if key in out:  # "a" and "~a": the last one would win without a word
                raise VolmandaatError(f"key {key!r} is written twice, once with '~'")
            out[key] = _to_wire(x, depth + 1)
        return out
    raise VolmandaatError(f"unsupported value type {type(v).__name__}")


def check_value(v):
    """Raise VolmandaatError when v (text form) holds something that no message can carry: another type
    than JSON has, a key that is not text. Size, nesting and large whole numbers are not judged:
    a plan or meta.pick may still take out the part that is sent."""
    if isinstance(v, int):  # True and False too
        if v.bit_length() > 10_000:  # Python refuses to write such a number as text, in the log too
            raise VolmandaatError("integer too large")
    elif isinstance(v, float):
        _check_float(v)
    elif isinstance(v, list):
        for x in v:
            check_value(x)
    elif isinstance(v, dict):
        for k, x in v.items():
            if not isinstance(k, str):
                raise VolmandaatError("map keys must be text")
            check_value(x)
    elif not (v is None or isinstance(v, str)):
        raise VolmandaatError(f"unsupported value type {type(v).__name__}")


def _to_text(v):
    if isinstance(v, bytes):
        return "b64:" + b64e(v)
    if isinstance(v, str):
        return "~" + v if v.startswith(_ESCAPE_VALUE) else v
    if isinstance(v, float):
        _check_float(v)
        return v
    if v is None or isinstance(v, (bool, int)):
        return v
    if isinstance(v, Tag):
        if v.tag == 1:
            return _time_to_text(v.value)
        if v.tag == UNTRUSTED_TAG and isinstance(v.value, str):
            return {"$untrusted": v.value}
        raise VolmandaatError(f"unknown or malformed tag {v.tag}")
    if isinstance(v, list):
        return [_to_text(x) for x in v]
    if isinstance(v, dict):
        out = {}
        for k, x in v.items():
            if not isinstance(k, str):
                raise VolmandaatError("nested map keys must be text")
            out["~" + k if k.startswith(_ESCAPE_KEY) else k] = _to_text(x)
        return out
    raise VolmandaatError(f"unsupported value type {type(v).__name__}")


# ---- validation -------------------------------------------------------------

def _plain_text(v):
    """Is v text, and still text in binary form? "b64:..." would become bytes and "t:..." a time."""
    return isinstance(v, str) and not v.startswith(("b64:", "t:"))


def _untrusted(v):
    return isinstance(v, dict) and set(v) == {"$untrusted"}


def validate(msg):
    """Validate a text-form message. Returns it unchanged or raises VolmandaatError."""
    if not isinstance(msg, dict):
        raise VolmandaatError("message must be an object")
    unknown = [k for k in msg if k not in KEY]
    if unknown:
        raise VolmandaatError(f"unknown field(s) {unknown}; put extensions in 'ext'")
    if not (_is_int(msg.get("v")) and msg["v"] == VERSION):
        raise VolmandaatError(f"unsupported version {msg.get('v')!r}; supported: [{VERSION}]")
    op = msg.get("op")
    if not isinstance(op, str) or op not in OP_CODE:
        raise VolmandaatError(f"unknown op {op!r}; expected one of {OPS}")
    if not (_is_int(msg.get("id")) and 0 <= msg["id"] < 2**64):
        raise VolmandaatError("id must be an integer between 0 and 2^64-1")
    for f in REQUIRED.get(op, ()):
        if f not in msg:
            raise VolmandaatError(f"op '{op}' requires field '{f}'")
    if "to" in msg and not (_plain_text(msg["to"]) or (_is_int(msg["to"]) and msg["to"] >= 0)):
        raise VolmandaatError("to must be text, not bytes or a time (or a non-negative integer from the agreed dictionary)")
    for f in ("args", "meta", "ext", "err", "cap"):
        if f in msg and (not isinstance(msg[f], dict) or _untrusted(msg[f])):
            raise VolmandaatError(f"{f} must be an object" + (", not untrusted text" if isinstance(msg[f], dict) else ""))
    if "err" in msg:
        e = msg["err"]
        if not (_plain_text(e.get("code")) and (_plain_text(e.get("msg")) or _untrusted(e.get("msg")))):
            raise VolmandaatError("err needs text 'code' and 'msg' (msg may be untrusted text)")
    if "cap" in msg:
        c = msg["cap"]
        if not ((set(c) == {"chain"} and isinstance(c["chain"], list) and c["chain"]
                 and all(isinstance(t, str) and t.startswith("b64:") for t in c["chain"]))
                or (set(c) == {"h"} and isinstance(c["h"], str) and c["h"].startswith("b64:"))):
            raise VolmandaatError("cap must be {\"chain\": [tokens]} or {\"h\": hash}, each written as b64:...")
    return msg


# ---- public API -------------------------------------------------------------

def to_binary(msg, profile="full"):
    validate(msg)
    wire = {}
    for name, value in msg.items():
        if name == "op":
            wire[KEY[name]] = OP_CODE[value]
        elif name in ("v", "id") or (name == "to" and _is_int(value)):
            wire[KEY[name]] = value
        else:
            wire[KEY[name]] = _to_wire(value)
    try:
        data = encode(wire)
    except CBORError as e:
        raise VolmandaatError(str(e)) from e
    if len(data) > PROFILE_LIMITS[profile]:
        raise VolmandaatError(f"message is {len(data)} bytes; profile '{profile}' allows {PROFILE_LIMITS[profile]}")
    return data


def from_binary(data, profile="full"):
    if len(data) > PROFILE_LIMITS[profile]:
        raise VolmandaatError("message exceeds profile limit")
    try:
        wire = decode(data)
    except CBORError as e:
        raise VolmandaatError(f"malformed CBOR: {e}") from e
    if not isinstance(wire, dict):
        raise VolmandaatError("message must be a map")
    msg = {}
    for k, value in wire.items():
        if not _is_int(k) or k not in NAME:
            if _is_int(k) and k >= 24:
                continue  # optional future field: ignore
            raise VolmandaatError(f"unknown core key {k!r}")
        name = NAME[k]
        if name == "op":
            if not (_is_int(value) and 0 <= value < len(OPS)):
                raise VolmandaatError("bad op code")
            msg[name] = OPS[value]
        elif name in ("v", "id") or (name == "to" and _is_int(value)):
            msg[name] = value
        else:
            msg[name] = _to_text(value)
    return validate(msg)


def _no_duplicates(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise VolmandaatError(f"duplicate key {k!r}")
        out[k] = v
    return out


def parse_text(s):
    try:
        msg = json.loads(s, object_pairs_hook=_no_duplicates,
                         parse_constant=lambda c: (_ for _ in ()).throw(VolmandaatError(f"{c} is not allowed")))
    except json.JSONDecodeError as e:
        raise VolmandaatError(f"invalid JSON: {e}") from e
    except (RecursionError, ValueError) as e:  # deep nesting, huge integers (audit P7)
        if isinstance(e, VolmandaatError):
            raise
        raise VolmandaatError(f"invalid JSON: {type(e).__name__}") from None
    validate(msg)
    _to_wire({k: v for k, v in msg.items() if k not in ("v", "op", "id")})  # checks values
    return msg


def dump_text(msg):
    return json.dumps(msg, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
