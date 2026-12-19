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


def resolve(v, env, depth=0):
    """Replace every reference in v by its value from env (step name -> result)."""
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
        return [resolve(x, env, depth + 1) for x in v]
    if isinstance(v, dict):
        if set(v) == {"$untrusted"}:
            return v  # outside text is data: never a reference
        return {k: resolve(x, env, depth + 1) for k, x in v.items()}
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

    A host for finance or legal work SHOULD keep these for at least 24 hours and persist them;
    this in-memory store is the reference behaviour.
    """

    def __init__(self, size=4096):
        self.size, self._d = size, OrderedDict()

    @staticmethod
    def fingerprint(msg):
        from .cbor import encode
        from .message import _to_wire
        body = {"to": msg.get("to"), "args": _to_wire(msg.get("args", {}))}
        return hashlib.blake2s(encode(body)).digest()

    def get(self, peer, key):
        return self._d.get((peer, key))

    def put(self, peer, key, fp, reply):
        self._d[(peer, key)] = (fp, reply)
        self._d.move_to_end((peer, key))
        while len(self._d) > self.size:
            self._d.popitem(last=False)
