"""Plans, dry runs, exactly-once calls and result projection (SPEC §15).

These are the features that matter most to an AI agent doing repetitive work:

* plan (call to the reserved tool "axl.plan"): several calls in one message. The host runs them
  in order, passes results from step to step and returns only what the agent asks for. Every step
  is checked against the caller's capability and the tool's schema, exactly like a single call.
  Intermediate data never passes through the model, which saves tokens, time and round trips.
* meta.dry: check capability and schema without running anything (a "preview" for finance,
  legal and robots).
* meta.idem: an idempotency key; a retried call with the same key returns the stored result
  instead of running twice (no double booking after a network error).
* meta.pick: return only some fields of the result.

References inside a plan are whole strings that start with "@": "@inv.total" is field "total"
of the result of the step named "inv"; "@item" is the current element in a step with "each".
A literal string that starts with "@" is written with "@@".

AXL was conceived by Stijn Mollemans. See NOTICE.
"""
import hashlib
from collections import OrderedDict

PLAN_TOOL = "axl.plan"
MAX_STEPS = 32          # steps in one plan
MAX_CALLS = 256         # calls in one plan, counting every element of "each"
MAX_PICK = 32
IDEM_MAX_LEN = 64
MAX_RESOLVED = 65519    # bytes: a resolved value never exceeds the largest AXL message


class PlanError(ValueError):
    """The plan itself is malformed (answered as invalid_args)."""


def is_ref(v):
    return isinstance(v, str) and v.startswith("@") and not v.startswith("@@")


def path_get(value, path):
    """Follow a dotted path ("a.b.0.c") into a JSON value. Missing -> KeyError."""
    for part in path.split(".") if path else ():
        if isinstance(value, dict) and part in value:
            value = value[part]
        elif isinstance(value, list) and part.isdigit() and int(part) < len(value):
            value = value[int(part)]
        else:
            raise KeyError(part)
    return value


def value_size(v, memo=None):
    """Upper bound of the CBOR size of a JSON value, linear in its *distinct* parts.

    resolve() puts the same stored result object in every place a reference names it, so
    a small plan can expand to a huge value. Sizes are memoised by object identity, which
    makes measuring cheap even when the expanded value would be enormous (audit P1).
    """
    memo = {} if memo is None else memo
    key = id(v)
    if key in memo:
        return memo[key]
    if isinstance(v, str):
        n = 9 + len(v.encode("utf-8", "surrogatepass"))
    elif isinstance(v, (bytes, bytearray)):
        n = 9 + len(v)
    elif isinstance(v, list):
        n = 9 + sum(value_size(x, memo) for x in v)
    elif isinstance(v, dict):
        n = 9 + sum(value_size(k, memo) + value_size(x, memo) for k, x in v.items())
    else:
        n = 9 + (len(str(v)) if isinstance(v, int) and not isinstance(v, bool) and abs(v) >= 2 ** 64 else 0)
    memo[key] = n  # safe: the measured value keeps every part alive while we measure
    return n


def resolve(v, env, depth=0, limit=MAX_RESOLVED):
    """Replace every reference in v by its value from env (step name -> result).

    Raises PlanError if the resolved value would be larger than `limit` bytes."""
    out = _resolve(v, env, depth)
    if limit is not None and value_size(out) > limit:
        raise PlanError(f"resolved value is larger than {limit} bytes")
    return out


def _resolve(v, env, depth=0):
    if depth > 32:
        raise PlanError("plan arguments nest too deeply")
    if isinstance(v, str):
        if v.startswith("@@"):
            return v[1:]
        if v.startswith("@"):
            name, _, path = v[1:].partition(".")
            if name not in env:
                raise PlanError(f"reference {v!r}: no earlier step named {name!r}")
            try:
                return path_get(env[name], path)
            except KeyError as e:
                raise PlanError(f"reference {v!r}: no field {e.args[0]!r}") from None
        return v
    if isinstance(v, list):
        return [_resolve(x, env, depth + 1) for x in v]
    if isinstance(v, dict):
        if set(v) == {"$untrusted"}:
            return v  # outside text is data: never a reference
        return {k: _resolve(x, env, depth + 1) for k, x in v.items()}
    return v


def has_ref(v):
    if is_ref(v):
        return True
    if isinstance(v, list):
        return any(has_ref(x) for x in v)
    if isinstance(v, dict):
        return set(v) != {"$untrusted"} and any(has_ref(x) for x in v.values())
    return False


def strip_refs(args):
    """Top-level arguments without references (used for dry-run capability checks)."""
    return {k: v for k, v in args.items() if not has_ref(v)}


def check_plan(args):
    """Validate the shape of plan arguments; return the list of steps."""
    if not isinstance(args, dict) or set(args) - {"steps", "return"}:
        raise PlanError("plan arguments are {steps: [...], return?: ...}")
    steps = args.get("steps")
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
        raise PlanError(f"plan needs 1 to {MAX_STEPS} steps")
    names = set()
    for i, s in enumerate(steps, 1):
        if not isinstance(s, dict) or set(s) - {"to", "args", "as", "each"} or "to" not in s:
            raise PlanError(f"step {i}: a step is {{to, args?, as?, each?}}")
        if not isinstance(s["to"], str) or s["to"] == PLAN_TOOL:
            raise PlanError(f"step {i}: 'to' must name a tool (plans do not nest)")
        if not isinstance(s.get("args", {}), dict):
            raise PlanError(f"step {i}: args must be an object")
        if "as" in s:
            n = s["as"]
            if not (isinstance(n, str) and n.isidentifier() and n != "item" and n not in names):
                raise PlanError(f"step {i}: 'as' must be a new identifier other than 'item'")
            names.add(n)
        if "each" in s and not is_ref(s["each"]):
            raise PlanError(f"step {i}: 'each' must be a reference such as \"@list.items\"")
    return steps


def pick(res, paths):
    """meta.pick: keep only the listed dotted paths of a result ({path: value}, null if absent)."""
    if not (isinstance(paths, list) and 1 <= len(paths) <= MAX_PICK and all(isinstance(p, str) for p in paths)):
        raise PlanError(f"meta.pick must be a list of 1 to {MAX_PICK} field paths")
    out = {}
    for p in paths:
        try:
            out[p] = path_get(res, p)
        except KeyError:
            out[p] = None
    return out


class IdemStore:
    """Results of calls that carried meta.idem, per peer key. Bounded, oldest dropped first.

    Each peer has its own quota (per_peer entries), so one peer cannot push out another
    peer's entries; at most max_peers peers are tracked (least recently active dropped).
    A host for finance or legal work SHOULD keep these for at least 24 hours and persist them;
    this in-memory store is the reference behaviour. Callers hold their own lock.
    """

    def __init__(self, per_peer=1024, max_peers=1024):
        self.per_peer, self.max_peers = per_peer, max_peers
        self._d = OrderedDict()  # peer -> OrderedDict(key -> (fp, reply))

    @staticmethod
    def fingerprint(msg):
        from .cbor import encode
        from .message import _to_wire
        body = {"to": msg.get("to"), "args": _to_wire(msg.get("args", {}))}
        return hashlib.blake2s(encode(body)).digest()

    def get(self, peer, key):
        d = self._d.get(peer)
        return None if d is None else d.get(key)

    def put(self, peer, key, fp, reply):
        d = self._d.get(peer)
        if d is None:
            d = self._d[peer] = OrderedDict()
        self._d.move_to_end(peer)
        d[key] = (fp, reply)
        d.move_to_end(key)
        while len(d) > self.per_peer:
            d.popitem(last=False)
        while len(self._d) > self.max_peers:
            self._d.popitem(last=False)

    def delete(self, peer, key):
        d = self._d.get(peer)
        if d is not None:
            d.pop(key, None)
