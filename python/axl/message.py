"""AXL messages: one data model, two forms.

Binary form: a deterministic CBOR map with small integer keys.
Text form:   a JSON object with short names, readable and writable by any LLM.

    to_binary(text_msg)  -> bytes
    from_binary(bytes)   -> text_msg
    parse_text(str)      -> text_msg (validated)

Text conventions (all reversible):
    bytes      "b64:<base64url, no padding>"
    time       "t:<RFC 3339 UTC>"           (CBOR tag 1, epoch seconds)
    untrusted  {"$untrusted": "<text>"}     (CBOR tag UNTRUSTED_TAG)
A real string that starts with "b64:", "t:" or "~" is written with a leading "~".
"""
import base64
import json
from datetime import datetime, timezone

from .cbor import Tag, decode, encode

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

PROFILE_LIMITS = {"nano": 256, "core": 64 * 1024, "full": 16 * 1024 * 1024}


class AXLError(ValueError):
    pass


def _b64e(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _b64d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _time_to_text(epoch):
    dt = datetime.fromtimestamp(epoch, tz=timezone.utc)
    s = dt.isoformat(timespec="seconds" if float(epoch).is_integer() else "milliseconds")
    return "t:" + s.replace("+00:00", "Z")


def _text_to_time(s):
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise AXLError("time must carry a timezone")
    ts = dt.timestamp()
    return int(ts) if ts.is_integer() else ts


# ---- value conversion -------------------------------------------------------

def _to_wire(v):
    if isinstance(v, str):
        if v.startswith("~"):
            return v[1:]
        if v.startswith("b64:"):
            return _b64d(v[4:])
        if v.startswith("t:"):
            return Tag(1, _text_to_time(v[2:]))
        return v
    if isinstance(v, list):
        return [_to_wire(x) for x in v]
    if isinstance(v, dict):
        if len(v) == 1 and "$untrusted" in v:
            if not isinstance(v["$untrusted"], str):
                raise AXLError("$untrusted must hold text")
            return Tag(UNTRUSTED_TAG, v["$untrusted"])
        return {k: _to_wire(x) for k, x in v.items()}
    return v


def _to_text(v):
    if isinstance(v, bytes):
        return "b64:" + _b64e(v)
    if isinstance(v, str):
        return "~" + v if v.startswith(("~", "b64:", "t:")) else v
    if isinstance(v, Tag):
        if v.tag == 1 and isinstance(v.value, (int, float)):
            return _time_to_text(v.value)
        if v.tag == UNTRUSTED_TAG and isinstance(v.value, str):
            return {"$untrusted": v.value}
        raise AXLError(f"unknown tag {v.tag}")
    if isinstance(v, list):
        return [_to_text(x) for x in v]
    if isinstance(v, dict):
        out = {}
        for k, x in v.items():
            if not isinstance(k, (str, int)):
                raise AXLError("map keys must be text or integers")
            out[k if isinstance(k, str) else str(k)] = _to_text(x)
        return out
    return v


# ---- validation -------------------------------------------------------------

def validate(msg):
    """Validate a text-form message. Returns it unchanged or raises AXLError."""
    if not isinstance(msg, dict):
        raise AXLError("message must be an object")
    unknown = [k for k in msg if k not in KEY]
    if unknown:
        raise AXLError(f"unknown field(s) {unknown}; put extensions in 'ext'")
    if msg.get("v") != VERSION:
        raise AXLError(f"unsupported version {msg.get('v')!r}; supported: [{VERSION}]")
    op = msg.get("op")
    if op not in OP_CODE:
        raise AXLError(f"unknown op {op!r}; expected one of {OPS}")
    if not isinstance(msg.get("id"), int) or isinstance(msg.get("id"), bool) or msg["id"] < 0:
        raise AXLError("id must be a non-negative integer")
    for f in REQUIRED.get(op, ()):
        if f not in msg:
            raise AXLError(f"op '{op}' requires field '{f}'")
    if "to" in msg and not isinstance(msg["to"], (str, int)):
        raise AXLError("to must be text (or an integer from the agreed dictionary)")
    for f in ("args", "meta", "ext", "err"):
        if f in msg and not isinstance(msg[f], dict):
            raise AXLError(f"{f} must be an object")
    if op == "error" and not {"code", "msg"} <= set(msg["err"]):
        raise AXLError("err needs 'code' and 'msg'")
    return msg


# ---- public API -------------------------------------------------------------

def to_binary(msg, profile="full"):
    validate(msg)
    wire = {}
    for name, value in msg.items():
        if name == "op":
            wire[KEY[name]] = OP_CODE[value]
        elif name in ("v", "id"):
            wire[KEY[name]] = value
        else:
            wire[KEY[name]] = _to_wire(value)
    data = encode(wire)
    if len(data) > PROFILE_LIMITS[profile]:
        raise AXLError(f"message is {len(data)} bytes; profile '{profile}' allows {PROFILE_LIMITS[profile]}")
    return data


def from_binary(data, profile="full"):
    if len(data) > PROFILE_LIMITS[profile]:
        raise AXLError("message exceeds profile limit")
    wire = decode(data)
    if not isinstance(wire, dict):
        raise AXLError("message must be a map")
    msg = {}
    for k, value in wire.items():
        if not isinstance(k, int) or k not in NAME:
            if isinstance(k, int) and k >= 24:
                continue  # optional future field: ignore
            raise AXLError(f"unknown core key {k!r}")
        name = NAME[k]
        if name == "op":
            if not isinstance(value, int) or value >= len(OPS):
                raise AXLError("bad op code")
            msg[name] = OPS[value]
        elif name in ("v", "id"):
            msg[name] = value
        else:
            msg[name] = _to_text(value)
    return validate(msg)


def parse_text(s):
    return validate(json.loads(s))


def dump_text(msg):
    return json.dumps(msg, separators=(",", ":"), ensure_ascii=False)
