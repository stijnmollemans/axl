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

Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import hashlib
import re
from collections import OrderedDict

PLAN_TOOL = "axl.plan"
MAX_STEPS = 32          # steps in one plan
MAX_CALLS = 256         # calls in one plan, counting every element of "each"
MAX_PICK = 32
IDEM_MAX_LEN = 64
MAX_RESOLVED = 65519    # bytes: a resolved value never exceeds the largest Volmandaat message
MAX_KEPT = 4 << 20      # bytes of named results one plan may keep for later steps


class PlanError(ValueError):
    """The plan itself is malformed (answered as invalid_args)."""


def is_ref(v):
    return isinstance(v, str) and v.startswith("@") and not v.startswith("@@")


def path_get(value, path):
    """Follow a dotted path ("a.b.0.c") into a JSON value. Missing -> KeyError. Text marked
    {"$untrusted": ...} is one value: no path reaches under the mark and loses it."""
    for part in path.split(".") if path else ():
        if isinstance(value, dict) and set(value) == {"$untrusted"}:
            raise KeyError(part)
        if isinstance(value, dict) and part in value:
            value = value[part]
        elif isinstance(value, list) and re.fullmatch("[0-9]{1,9}", part) and int(part) < len(value):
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


def _check_refs(v, names, where, depth=0):
    """Every reference in v must name a step that came before: a plan with a slip in a name is
    refused before its first call, not after its last (a payment made, and an error for an answer)."""
    if depth > 32:
        raise PlanError(f"{where}: arguments nest too deeply")
    if is_ref(v):
        name = v[1:].partition(".")[0]
        if name not in names:
            raise PlanError(f"{where}: reference {v!r}: no earlier step named {name!r}")
    elif isinstance(v, list):
        for x in v:
            _check_refs(x, names, where, depth + 1)
    elif isinstance(v, dict) and set(v) != {"$untrusted"}:
        for x in v.values():
            _check_refs(x, names, where, depth + 1)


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
        if "each" in s and not is_ref(s["each"]):
            raise PlanError(f"step {i}: 'each' must be a reference such as \"@list.items\"")
        _check_refs(s.get("each"), names, f"step {i}")
        _check_refs(s.get("args"), names | {"item"} if "each" in s else names, f"step {i}")
        if "as" in s:
            n = s["as"]
            if not (isinstance(n, str) and n.isidentifier() and n != "item" and n not in names):
                raise PlanError(f"step {i}: 'as' must be a new identifier other than 'item'")
            names.add(n)
    _check_refs(args.get("return"), names, "return")
    return steps


def check_pick(paths):
    """Validate meta.pick before anything runs (a bad pick must never follow a finished call)."""
    if not (isinstance(paths, list) and 1 <= len(paths) <= MAX_PICK and all(isinstance(p, str) for p in paths)):
        raise PlanError(f"meta.pick must be a list of 1 to {MAX_PICK} field paths")
    return paths


def pick(res, paths):
    """meta.pick: keep only the listed dotted paths of a result ({path: value}, null if absent)."""
    out = {}
    for p in check_pick(paths):
        try:
            out[p] = path_get(res, p)
        except KeyError:
            out[p] = None
    return out


class IdemStore:
    """Replies to calls that carried meta.idem. Bounded; callers hold their own lock.

    A key belongs to one peer (its Ed25519 identity): two peers can use the same key text
    without seeing each other's replies. The *quota* belongs to the principal: the holder of
    the root token of the capability the peer used. A holder can create as many delegated
    identities as it likes, so a quota per peer would let it push out everyone else's keys
    (audit round 2, R-P2); now it can only fill its own share.

    When there is no room, the oldest finished entry of the same peer is dropped, else the oldest
    finished one of a delegate. Peers the principal delegated to hold at most a quarter of the
    share each and three quarters together, and never push out a key of the principal itself: its
    call would run twice on a retry (audit of 1.0.0rc1, H4). The principal's own keys hold at most
    three quarters too, so that a delegate always finds room. An entry whose call is still running
    is never dropped; if nothing can be dropped, put() returns False and the host answers
    `unavailable` without running anything.
    A host for finance or legal work SHOULD keep these for at least 24 hours and persist them;
    this in-memory store is the reference behaviour.
    """

    def __init__(self, per_principal=1024, max_principals=1024, per_peer=None, max_peers=None):
        # per_peer / max_peers: the names used before audit round 2
        self.per_principal = per_peer if per_peer is not None else per_principal
        self.max_principals = max_peers if max_peers is not None else max_principals
        self._d = OrderedDict()  # principal -> OrderedDict((peer, key) -> (fp, reply, pending))
        self._owner = {}         # (peer, key) -> principal whose share holds the entry

    @staticmethod
    def fingerprint(msg):
        from .cbor import encode
        from .message import _to_wire
        body = {"to": msg.get("to"), "args": _to_wire(msg.get("args", {}))}
        return hashlib.blake2s(encode(body)).digest()

    def get(self, peer, key):
        """(fingerprint, reply) of the entry for this peer and key, or None."""
        principal = self._owner.get((peer, key))
        if principal is None:
            return None
        return self._d[principal][(peer, key)][:2]

    def put(self, principal, peer, key, fp, reply, pending=False):
        """Store or replace an entry. False if there is no room in the principal's share.

        An existing entry stays in the share of the principal that created it, whichever
        capability the peer presents later: one key, one entry."""
        k = (peer, key)
        principal = self._owner.get(k, principal)
        d = self._d.get(principal)
        if d is None:
            if len(self._d) >= self.max_principals and not self._drop_principal():
                return False
            d = self._d[principal] = OrderedDict()
        self._d.move_to_end(principal)
        if k not in d and not self._room(d, principal, peer):
            if not d:
                del self._d[principal]
            return False
        d[k] = (fp, reply, pending)
        d.move_to_end(k)
        self._owner[k] = principal
        return True

    def _room(self, d, principal, peer):
        """Make room in the share d for one more entry of `peer`."""
        mine = [x for x in d if x[0] == peer]
        others = d if peer == principal else [x for x in d if x[0] != principal]
        kept = self.per_principal // 4      # for the other side
        if peer != principal and len(mine) >= max(2, kept) or peer == principal and len(mine) >= self.per_principal - kept:
            others = ()
        elif len(d) < self.per_principal and \
                (peer == principal or len(others) < self.per_principal - kept):
            return True
        old = next((x for x in mine if not d[x][2]), None) or next((x for x in others if not d[x][2]), None)
        if old is None:
            return False
        del d[old]
        del self._owner[old]
        return True

    def _drop_principal(self):
        """Forget the least recently active principal that has no running call."""
        for principal, d in self._d.items():
            if not any(e[2] for e in d.values()):
                for k in d:
                    del self._owner[k]
                del self._d[principal]
                return True
        return False

    def delete(self, peer, key):
        k = (peer, key)
        principal = self._owner.pop(k, None)
        if principal is not None:
            d = self._d[principal]
            del d[k]
            if not d:
                del self._d[principal]
