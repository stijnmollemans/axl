"""Certainty around a single action (SPEC §5.9 to §5.12).

Four things that practice asks for and that a signed right with limits does not give by itself:

* a budget    (token field bud): "at most 10 calls" or "at most 2,000 euro in total". The device
              counts, per token, for the token's whole life or for every day, week or month of it.
* an approval (token field apr): "a call above 500 euro needs the signature of this second
              person, on exactly this call, usable once" (four eyes), or of two out of three.
* a withdrawal: a signed statement "the right with hash H is withdrawn". Everything delegated
              from it stops too. Sent to the reserved tool "axl.revoke".
* a receipt   (meta.rcpt): a statement signed by the device, "I ran exactly this call for this
              caller at this time and this was the result". It can be shown to a third party,
              who needs nothing but the device's public key to check it.

Each signed statement starts its signed bytes with its own label ("AXL/1 approval", ...), so one
kind can never pass for another or for a token.

Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import calendar
import hashlib
import json
import math
import os
import threading
import time
from fractions import Fraction

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .cbor import CBORError, decode, encode
from .message import VolmandaatError, _to_wire
from .token import TokenError, chain_links, token_hash

REVOKE_TOOL = "axl.revoke"
APPROVAL_CONTEXT = b"AXL/1 approval"
RECEIPT_CONTEXT = b"AXL/1 receipt"
REVOKE_CONTEXT = b"AXL/1 revoke"
APPROVAL_MAX_LIFE = 86400   # seconds an approval may still have to run when it is used
MAX_APPROVALS = 8           # approvals in one message
MAX_RECORD = 512            # bytes of an approval, a receipt or a withdrawal
SHARES = (256, 64, 16, 4)   # rows a table keeps beneath one token: a token issued by the owner,
#                             one delegated from it, one below that, and any deeper one
KEEP_ENDED = 3600           # seconds a table still holds a row after its token or approval ended


class GuardError(ValueError):
    """A refusal by one of the guards. code is the Volmandaat error code; meta goes into the reply."""

    def __init__(self, code, text, meta=None):
        super().__init__(text)
        self.code, self.meta = code, meta


def act_hash(to, args):
    """The 32-byte name of one exact call: BLAKE2s over the tool name and the arguments in
    deterministic binary form. `args` is in text form (as in a message)."""
    try:
        return hashlib.blake2s(encode({"to": to, "args": _to_wire(args if args is not None else {})})).digest()
    except (CBORError, UnicodeError) as e:  # a number or a text no Volmandaat message can carry
        raise VolmandaatError(f"this call cannot be put in binary form: {e}") from e


def result_hash(res):
    """BLAKE2s over a result in deterministic binary form. `res` is in text form."""
    try:
        return hashlib.blake2s(encode(_to_wire(res))).digest()
    except (CBORError, UnicodeError) as e:
        raise VolmandaatError(f"this result cannot be put in binary form: {e}") from e


def _signed(signer, context, body):
    body = dict(body)
    body["sig"] = signer.sign(context + encode(body))
    return encode(body)


def _open(raw, context, key_field, fields, what, optional=()):
    """Decode a signed statement, check its shape and its signature; return the map.
    optional: names of 32-byte fields that may be present."""
    try:
        if not isinstance(raw, bytes) or len(raw) > MAX_RECORD:
            raise GuardError("denied", f"{what} must be at most {MAX_RECORD} bytes")
        body = decode(raw)
        if not isinstance(body, dict) or not set(fields) | {"sig"} <= set(body) <= set(fields) | {"sig", *optional}:
            raise GuardError("denied", f"{what} must hold exactly: {', '.join(sorted(fields))}, sig")
        for f in body:
            if f == "sig":
                continue
            kind, v = fields.get(f, "b32"), body[f]
            good = (isinstance(v, bytes) and len(v) == 32) if kind == "b32" else \
                   (isinstance(v, bytes) and 8 <= len(v) <= 32) if kind == "nce" else \
                   (type(v) is int and v >= 0) if kind == "int" else \
                   (isinstance(v, str) and 1 <= len(v) <= 32)
            if not good:
                raise GuardError("denied", f"{what}: field '{f}' is malformed")
        sig = body["sig"]
        if not (isinstance(sig, bytes) and len(sig) == 64):
            raise GuardError("denied", f"{what}: sig must be 64 bytes")
        signed = context + encode({k: v for k, v in body.items() if k != "sig"})
        Ed25519PublicKey.from_public_bytes(body[key_field]).verify(sig, signed)
        return body
    except GuardError:
        raise
    except InvalidSignature:
        raise GuardError("denied", f"{what}: bad signature") from None
    except (CBORError, VolmandaatError, TypeError, ValueError, KeyError) as e:
        raise GuardError("denied", f"{what} is malformed: {type(e).__name__}") from e


# ---- approvals (four eyes) ------------------------------------------------------------------

_APPROVAL = {"k": "b32", "act": "b32", "aud": "b32", "rsc": "b32", "exp": "int", "nce": "nce"}


def approve(signer, to, args, aud, rsc, exp):
    """Sign an approval of one exact call.

    signer: the approver.  to, args: the call exactly as it will be sent (text form).
    aud: Ed25519 key of the agent that will make the call.  rsc: Ed25519 key of the device.
    exp: epoch seconds; keep it short (minutes). The approver's software MUST build `to` and
    `args` from what it showed the person, never from a hash someone else supplied."""
    return _signed(signer, APPROVAL_CONTEXT, {"k": signer.public, "act": act_hash(to, args), "aud": aud,
                                              "rsc": rsc, "exp": int(exp), "nce": os.urandom(12)})


def open_approval(raw):
    """Decode an approval and check its signature (not yet what it is for)."""
    return _open(raw, APPROVAL_CONTEXT, "k", _APPROVAL, "approval")


def approvers(apr):
    """The keys of an approval rule that may sign: the approver, then the deputies."""
    return (apr["k"], *apr.get("or", ()))


def signatures(apr):
    """How many different people of approvers(apr) must sign."""
    return apr.get("n", 1)


def approvals_wanted(terms, args):
    """The approval rules in `terms` (from chain_terms) that a call with `args` must meet:
    [(keys that may sign, how many of them must, path)]. A rule that an earlier one already covers
    is left out: whoever may sign for the earlier one may sign for it too, and it asks for at
    least as many."""
    wanted = []
    for term in terms:
        if term["apr"] and needs_approval(term["apr"], args):
            keys, need = approvers(term["apr"]), signatures(term["apr"])
            if not any(set(earlier) <= set(keys) and n >= need for earlier, n, _ in wanted):
                wanted.append((keys, need, term["path"] + (term["h"],)))
    return wanted


def needs_approval(apr, args):
    """Does the approval rule `apr` of a token ask for an approval of a call with `args`?
    Without "free" every call does. With it, a call is free only if every named argument is
    present, a number, and inside its bounds."""
    free = apr.get("free")
    if not free:
        return True
    for k, (lo, hi) in free.items():
        v = args.get(k) if isinstance(args, dict) else None
        if type(v) not in (int, float) or not lo <= v <= hi:
            return True
    return False


# ---- receipts -------------------------------------------------------------------------------

_RECEIPT = {"by": "b32", "for": "b32", "act": "b32", "res": "b32", "t": "int", "nce": "nce"}


def make_receipt(signer, caller, to, args, res, now=None, log=None):
    """A receipt signed by the device: who asked (caller), what (act), the result (res), when,
    and a random number that makes the receipt of every run different.
    log: optional 32-byte hash of an entry of the device's audit log, written at or after this
    call, so the receipt also pins down the log up to there."""
    body = {"by": signer.public, "for": caller, "act": act_hash(to, args), "res": result_hash(res),
            "t": int(time.time() if now is None else now), "nce": os.urandom(12)}
    if log is not None:
        body["log"] = log
    return _signed(signer, RECEIPT_CONTEXT, body)


_UNSET = object()


def verify_receipt(raw, device, to=_UNSET, args=_UNSET, res=_UNSET, caller=None):
    """Check a receipt against the device's public key and, when given, against the call (to
    and args, always together), the whole result, and the caller. Returns the fields of the
    receipt without the signature. Raises GuardError.

    Anyone can do this, offline, with nothing but the device's public key."""
    if (to is _UNSET) != (args is _UNSET):
        raise TypeError("give to and args together: a receipt names the two as one")
    body = _open(raw, RECEIPT_CONTEXT, "by", _RECEIPT, "receipt", optional=("log",))
    try:
        if body["by"] != device:
            raise GuardError("denied", "receipt was not signed by this device")
        if to is not _UNSET and body["act"] != act_hash(to, args):
            raise GuardError("denied", "receipt is for another call")
        if res is not _UNSET and body["res"] != result_hash(res):
            raise GuardError("denied", "receipt is for another result")
        if caller is not None and body["for"] != caller:
            raise GuardError("denied", "receipt was given to another caller")
    except VolmandaatError as e:
        raise GuardError("denied", f"receipt cannot be compared: {e}") from e
    return {k: v for k, v in body.items() if k != "sig"}


# ---- tables the device keeps ----------------------------------------------------------------

class _Table:
    """Rows a device keeps until a token expires: key -> {"exp": ..., "path": ...}.

    path holds the hashes of the tokens above the one a row belongs to, root first. A table is
    bounded, and so is the number of rows beneath any one token (SHARES): whoever holds a
    right can fill the room beneath that right and no more. Delegating to oneself or to
    throw-away keys does not help, because those rows are still beneath the same token.
    reserve rows are kept free for the owner's own (rows with an empty path).

    With path set the table is a JSON file that survives a restart. A change that cannot be
    saved is undone and refused, so memory and file never say different things."""

    def __init__(self, size, shares, path, clock):
        self.size, self.shares, self.reserve = size, tuple(shares), size // 4
        self.path, self.clock = path, clock
        self._d, self._ended, self._now = {}, {}, 0
        self._lock = threading.RLock()
        if path and os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self._d = {bytes.fromhex(k): self._row_in(r) for k, r in json.load(f)["rows"]}

    @staticmethod
    def _row_in(r):
        return dict(r, path=tuple(bytes.fromhex(h) for h in r["path"]))

    @staticmethod
    def _row_out(r):
        return dict(r, path=[h.hex() for h in r["path"]])

    def _purge(self):
        """Look at the clock, and forget rows that ended long enough ago. Returns the time that was
        read: whoever decides whether something is still valid MUST use that same reading.

        A row that has ended stops counting toward room but stays for KEEP_ENDED seconds of a clock
        that nobody sets (monotonic): when the device's clock ran ahead for a moment and is set
        right again, no count, used approval or withdrawal is lost with it."""
        now, tick = self.clock(), time.monotonic()
        self._now = now
        ended = {k: self._ended.get(k, tick) for k, r in self._d.items() if r["exp"] <= now}
        drop, under = [k for k, since in ended.items() if tick - since >= KEEP_ENDED], {}
        gone = set(drop)
        kept = sorted((k for k in ended if k not in gone), key=lambda k: self._d[k]["exp"], reverse=True)
        for n, k in enumerate(kept):    # the newest stay, as many as could have been there at once
            row = self._d[k]
            path = row["path"] if self._counts(row) else ()
            if n >= self.size or any(under.get(h, 0) >= self._share(i) for i, h in enumerate(path)):
                drop.append(k)
                continue
            for h in path:
                under[h] = under.get(h, 0) + 1
        for k in drop:
            del self._d[k], ended[k]
        self._ended = ended
        return now

    def _live(self, skip=lambda r: False):
        """How many rows take up room."""
        return sum(1 for r in self._d.values() if r["exp"] > self._now and not skip(r))

    def _counts(self, r):
        return True

    def _under(self, h, extra=()):
        """Rows beneath the token with hash h (and paths in `extra`, about to be added)."""
        return self._live(lambda r: not self._counts(r) or h not in r["path"]) + sum(1 for p in extra if h in p)

    def _share(self, depth):
        return self.shares[min(depth, len(self.shares) - 1)]

    def _full(self, path, extra=()):
        """Index in `path` of the deepest token that has no room for another row beneath it."""
        for i in range(len(path) - 1, -1, -1):
            if self._under(path[i], extra) >= self._share(i):
                return i
        return None

    def _commit(self, before):
        """Save, or put the table back as it was and refuse."""
        if not self.path:
            return
        try:
            tmp = f"{self.path}.{os.getpid()}.tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"v": 1, "rows": [[k.hex(), self._row_out(r)] for k, r in self._d.items()]}, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)  # the old file or the new one, never half of one
            if os.name == "posix":
                fd = os.open(os.path.dirname(os.path.abspath(self.path)), os.O_RDONLY)
                try:
                    os.fsync(fd)  # the new name must survive a power cut too
                finally:
                    os.close(fd)
        except OSError as e:
            self._d = before
            raise GuardError("unavailable", f"the device could not save its state ({type(e).__name__}); "
                                            "nothing was changed") from e


# ---- withdrawals ----------------------------------------------------------------------------

_REVOCATION = {"rev": "b32", "iss": "b32"}


def revoke(signer, token):
    """Sign a withdrawal of `token` (its bytes). It cannot be taken back: to give the right
    again, issue a new token."""
    return _signed(signer, REVOKE_CONTEXT, {"rev": token_hash(token), "iss": signer.public})


def revoke_args(record, chain):
    """Arguments (text form) of the call to "axl.revoke": the record and the chain that proves
    the signer's place, from the device's root down to the withdrawn token."""
    from .message import b64e
    return {"rec": "b64:" + b64e(record), "chain": ["b64:" + b64e(t) for t in chain]}


class Revocations(_Table):
    """The withdrawn tokens a device knows: token hash -> when it ends and what is above it.

    A record is accepted only together with the chain that proves it: a usable chain from the
    device's root down to the withdrawn token, and a signature by one of the issuers in that
    chain (the root included) or by the holder of the withdrawn token itself. Nobody can
    withdraw a stranger's right.

    The list never drops a record before its token has ended (see _Table._purge). Room is bounded per token (see
    _Table): when there is no room left beneath a token for one more record, the device does
    not refuse the withdrawal. It replaces the records beneath that token by ONE record that
    withdraws that token itself. That covers everything the dropped records covered, so nothing
    withdrawn comes back to life; the price is paid inside the subtree that used up its room.
    The owner's own records count against no token and have reserved room. `unavailable` is the
    answer only when the whole list is full, and then the right is NOT withdrawn.
    """

    def __init__(self, size=4096, shares=SHARES, path=None, clock=time.time):
        super().__init__(size, shares, path, clock)

    def _counts(self, r):
        return not r["owner"]

    def __len__(self):
        with self._lock:
            self._purge()
            return self._live()

    def hit(self, chain):
        """The hash of the first withdrawn token in `chain` (a list of token bytes), or None."""
        with self._lock:
            if not self._d:
                return None
            for raw in chain:
                h = token_hash(raw)
                if h in self._d:
                    return h
            return None

    def add(self, record, chain, root, verifier=None, owner=True, dry=False):
        """Take in a withdrawal. Returns {"revoked": hash, "by": signer, "stored": bool,
        "collapsed": hash?}.

        stored is False when nothing needed storing: the token has ended, is for another device,
        or it (or a token above it) is withdrawn already. owner: `root` is the device's owner
        (and not the root of a side door), so its records use the reserved room. dry: check
        everything and say what would happen, store nothing."""
        rec = _open(record, REVOKE_CONTEXT, "iss", _REVOCATION, "withdrawal")
        try:
            toks = chain_links(chain, root)
        except TokenError as e:
            raise GuardError("denied", f"withdrawal: the chain does not prove it ({e})") from None
        hashes = [token_hash(raw) for raw in chain]
        if hashes[-1] != rec["rev"]:
            raise GuardError("denied", "withdrawal: the chain must end in the withdrawn token")
        signer = rec["iss"]
        if signer not in [t["iss"] for t in toks] and signer != toks[-1]["aud"]:
            raise GuardError("denied", "withdrawal: signed by a key that neither issued this right, "
                                       "nor a right above it, nor holds it")
        free = owner and signer == root
        out = {"revoked": rec["rev"], "by": signer, "stored": False}
        # a right ends when the first token above it ends, whatever its own exp says
        ends = [min(t["exp"] for t in toks[:i + 1]) for i in range(len(toks))]
        with self._lock:
            self._purge()
            if ends[-1] <= self.clock():
                return out  # ended: it is refused anyway
            if verifier is not None and any("rsc" in t and t["rsc"] != verifier for t in toks):
                return out  # a right for another device: it is refused here anyway
            if any(h in self._d for h in hashes):
                return out  # this token, or one above it, is withdrawn already
            target, path, exp = rec["rev"], tuple(hashes[:-1]), ends[-1]
            full = None if free else self._full(path)
            if full is not None:  # no room beneath that token: withdraw the token itself
                target, path, exp = path[full], path[:full], ends[full]
                out["collapsed"] = target
            before = dict(self._d)
            if full is not None:
                for h in [h for h, r in self._d.items() if target in r["path"]]:
                    del self._d[h]
            others = self._live(lambda r: r["owner"])
            if self._live() >= self.size or (not free and others >= self.size - self.reserve):
                self._d = before
                raise GuardError("unavailable", "withdrawal: the list of withdrawn rights is full; "
                                                "the right is NOT withdrawn on this device")
            if dry:
                self._d = before
                return dict(out, dry=True)
            self._d[target] = {"exp": exp, "path": path, "owner": free}
            self._commit(before)
            out["stored"] = True
        return out


# ---- budgets --------------------------------------------------------------------------------

def _exact(v):
    """A number as people write it: 0.1 is one tenth, so 0.1 + 0.2 is 0.3."""
    return Fraction(v) if type(v) is int else Fraction(repr(v))


def _countable(v):
    """A finite number of 0 or more, which a budget can add up."""
    return type(v) in (int, float) and not (type(v) is float and not math.isfinite(v)) and v >= 0


def _until(later):
    return time.strftime("; it starts again at %Y-%m-%dT%H:%M:%SZ", time.gmtime(later["again"])) if later else ""


def _show(q):
    return str(q.numerator) if q.denominator == 1 else repr(float(q))


def period(per, nbf, now):
    """The period of a budget that `now` falls in: (its first second, the first second after it).
    per: seconds, counted from nbf (the token's start, or 0 = 1970-01-01T00:00Z when it has none),
    or "month": a calendar month in UTC."""
    now = math.floor(now)
    if per == "month":
        y, mon = time.gmtime(now)[:2]
        after = (y + 1, 1) if mon == 12 else (y, mon + 1)
        return calendar.timegm((y, mon, 1, 0, 0, 0)), calendar.timegm((*after, 1, 0, 0, 0))
    start = nbf + (now - nbf) // per * per
    return start, start + per


class Budgets(_Table):
    """What has been used of each token's budget: token hash -> calls, sums, end, path, and for a
    budget per period the first second of the period that was counted last ("w").

    A period that has started never comes back: with a clock that was set back, the device goes on
    counting in the latest period it has seen, so nothing that was used is given out twice.

    Counting happens on the device that checks the token, so a budget holds per device; bind the
    token to one device (rsc) when it must hold overall. A call counts from the moment its tool
    is started, whatever the outcome: an amount that may have left is not available again.
    Amounts are added exactly, as the decimal numbers people write.
    """

    def __init__(self, size=4096, shares=SHARES, path=None, clock=time.time):
        super().__init__(size, shares, path, clock)

    @staticmethod
    def _row_in(r):
        return dict(_Table._row_in(r), sums={k: Fraction(v) for k, v in r["sums"].items()})

    @staticmethod
    def _row_out(r):
        return dict(_Table._row_out(r), sums={k: str(v) for k, v in r["sums"].items()})

    def used(self, token_h):
        """(calls, {argument: sum}) used so far of the token with this hash; of a budget per period,
        in the period in which it was used last."""
        with self._lock:
            r = self._d.get(token_h)
            return (r["n"], {k: (int(v) if v.denominator == 1 else float(v)) for k, v in r["sums"].items()}) \
                if r else (0, {})

    def _so_far(self, t, now, scratch):
        """(what counts now of this token's budget, start of its period, start of the next one)."""
        r = (scratch or {}).get(t["h"]) or self._d.get(t["h"]) or {"n": 0, "sums": {}}
        per = t["bud"].get("per")
        if per is None:
            return r, None, None
        w, end = period(per, t["nbf"], now)
        if r.get("w", w) < w:
            r = {"n": 0, "sums": {}}  # a new period
        elif r.get("w", w) > w:  # the clock was set back: go on in the period that was reached
            w, end = period(per, t["nbf"], r["w"])
        return r, w, end

    def _again(self, terms, args, now, scratch):
        """For a call that does not fit now: {"again": the first second at which every budget has room
        for it and every right still runs}, or None if that never comes."""
        at = 0
        for t in terms:
            bud = t["bud"]
            if not bud:
                continue
            r, _, end = self._so_far(t, now, scratch)
            fits = "n" not in bud or r["n"] < bud["n"]
            for k, top in bud.get("sum", {}).items():
                v = args.get(k) if isinstance(args, dict) else None
                if not _countable(v) or _exact(v) > _exact(top):
                    return None  # not in an unused period either
                fits = fits and r["sums"].get(k, Fraction(0)) + _exact(v) <= _exact(top)
            if not fits:
                if end is None:
                    return None  # a budget for the whole life of the right is used up
                at = max(at, end)
        return {"again": at} if at and all(at < t["exp"] for t in terms) else None

    def check(self, terms, args, commit=False, scratch=None):
        """Would this call fit the budget of every token in `terms` (from chain_terms)? Raises
        GuardError("over_budget") if not. With commit=True the call is counted, all or nothing.
        scratch: a dict that carries the counts of a dry run from step to step of a plan."""
        with self._lock:
            now = self._purge()
            todo = []
            for t in terms:
                bud = t["bud"]
                if not bud:
                    continue
                if t["exp"] <= now:  # it ended while the call waited
                    raise GuardError("denied", "token not valid at this time")
                r, w, _ = self._so_far(t, now, scratch)
                if "n" in bud and r["n"] + 1 > bud["n"]:
                    later = self._again(terms, args, now, scratch)
                    raise GuardError("over_budget", f"the budget of {bud['n']} call(s) of this right is used up"
                                                    + _until(later), later)
                sums = dict(r["sums"])
                for k, top in bud.get("sum", {}).items():
                    v = args.get(k) if isinstance(args, dict) else None
                    if not _countable(v):
                        raise GuardError("over_budget", f"this right has a budget on '{k}': the call must "
                                                        "give it as a number of 0 or more")
                    had = sums.get(k, Fraction(0))
                    sums[k] = had + _exact(v)
                    if sums[k] > _exact(top):
                        later = self._again(terms, args, now, scratch)
                        raise GuardError("over_budget", f"'{k}' = {v} does not fit the budget of this right: "
                                                        f"{_show(_exact(top) - had)} of {_show(_exact(top))} is left"
                                                        + _until(later), later)
                row = {"n": r["n"] + 1, "sums": sums, "exp": t["exp"], "path": t["path"]}
                todo.append((t["h"], row if w is None else dict(row, w=w)))
            # room for the rows that do not exist yet, beneath every token above them
            fresh = [row["path"] for h, row in todo if h not in self._d]
            for n, path in enumerate(fresh):
                delegated = self._live(lambda r: not r["path"]) + sum(1 for p in fresh[:n] if p)
                if self._full(path, fresh[:n]) is not None or self._live() + n >= self.size \
                        or (path and delegated >= self.size - self.reserve):
                    raise GuardError("unavailable", "no room to count another budget beneath this right; "
                                                    "nothing was run")
            if scratch is not None:
                scratch.update(todo)
            if not commit or not todo:
                return
            before = dict(self._d)
            self._d.update(todo)
            self._commit(before)


# ---- approvals that were used ---------------------------------------------------------------

class UsedApprovals(_Table):
    """Approvals that were used, kept until they expire: an approval works once."""

    def __init__(self, size=4096, shares=SHARES, path=None, clock=time.time):
        super().__init__(size, shares, path, clock)

    def find(self, wanted, offered, act, caller, device):
        """wanted: [(keys that may sign, how many must, path)] from approvals_wanted, path being the
        hashes of the tokens down to and with the one whose rule asks for the approval. For every
        rule, find among `offered` (approval bytes) enough by different keys of the rule that are
        valid for this call now; an approval that was found counts for every rule that names its
        signer. Returns [(approval, path, signer)] to use up; raises
        GuardError("approval_required") naming the keys that can still sign."""
        chosen, missing, why = [], [], {}
        with self._lock:
            now = self._purge()
            for keys, need, path in wanted:
                have = {signer for _, _, signer in chosen if signer in keys}
                for raw in offered:
                    if len(have) >= need:
                        break
                    try:
                        a = open_approval(raw)
                    except GuardError as e:
                        why.setdefault(keys, str(e))
                        continue
                    if a["k"] not in keys or a["k"] in have:  # two signatures by one person count once
                        continue
                    reason = ("it is for another call" if a["act"] != act else
                              "it was given to another agent" if a["aud"] != caller else
                              "it is for another device" if a["rsc"] != device else
                              "it has expired" if a["exp"] <= now else
                              "it is valid for longer than a day" if a["exp"] > now + APPROVAL_MAX_LIFE else
                              "it was used already" if hashlib.blake2s(raw).digest() in self._d else None)
                    if reason is None:
                        chosen.append((raw, tuple(path), a["k"]))
                        have.add(a["k"])
                    else:
                        why[keys] = reason
                if len(have) < need:
                    missing.append((keys, [k for k in dict.fromkeys(keys) if k not in have], need - len(have)))
            if not missing:
                paths = [p for _, p, _ in chosen]
                for n, path in enumerate(paths):
                    if self._full(path, paths[:n]) is not None or self._live() + n >= self.size:
                        raise GuardError("unavailable", "no room to remember another approval beneath this "
                                                        "right; nothing was run")
        if missing:
            from .message import b64e
            count = sum(n for _, _, n in missing)
            text = "this call needs a signed approval" if count == 1 else f"this call needs {count} more signed approvals"
            told = sorted({why[keys] for keys, _, _ in missing if keys in why})
            if told:
                text += " (an approval was sent, but " + "; ".join(told) + ")"
            asked = []
            for _, left, n in missing:  # the people who have not signed yet, and how many of them must
                entry = {"k": "b64:" + b64e(left[0]), "act": "b64:" + b64e(act)}
                if len(left) > 1:
                    entry["or"] = ["b64:" + b64e(k) for k in left[1:]]
                if n > 1:
                    entry["n"] = n
                asked.append(entry)
            raise GuardError("approval_required", text, {"apr": asked})
        return chosen

    def use(self, chosen):
        """Mark approvals (from find) as used. Raises GuardError if one was used meanwhile."""
        with self._lock:
            rows = [(hashlib.blake2s(raw).digest(), {"exp": decode(raw)["exp"], "path": path}) for raw, path, _ in chosen]
            if any(h in self._d for h, _ in rows):
                raise GuardError("approval_required", "this call needs a signed approval (it was used already)")
            if not rows:
                return
            before = dict(self._d)
            self._d.update(rows)
            self._commit(before)

    def forget(self, chosen):
        """Take back use(): the call could not start after all. If even that cannot be saved the
        approvals stay used, which is the safe side."""
        with self._lock:
            before = dict(self._d)
            for raw, *_ in chosen:
                self._d.pop(hashlib.blake2s(raw).digest(), None)
            try:
                self._commit(before)
            except GuardError:
                pass
