"""Follow-up: work that a later session picks up where an earlier one stopped.

An assistant's session ends and the next one starts without its memory. What was done to which
invoice, order or file then lives in a chat nobody reads again. A Worklist keeps that on the
door instead: one item per piece of work, moved through states the owner defined, every step
written to a hash-chained file before it is answered.

    work = Worklist("followup.jsonl", flow=INVOICE_FLOW)
    add_followup_tools(host, work)         # todo.add, todo.step, todo.open, todo.get

    todo.add  {key, what, due?, data?}     a key that exists changes nothing: no double work
    todo.step {key, state, note?, from?}   refused when the flow does not allow it
    todo.open {before?, state?, limit?}    what is waiting, oldest due date first

What a new session can rely on is the state: it comes from the owner's flow and is checked by
the door. Everything a caller wrote (the description, a note, text inside data) comes back
marked as outside data (SPEC §5.4), so a line that an invoice or an earlier session left behind
cannot steer the next one.

A state can be reserved for the door (proven=): a caller cannot set it, the door sets it with
its proof, such as the line of a bank statement (bank.py).

Every answer of todo.open carries a mark, the place in the file where the list stood. A later
session that hands the mark back (since) is refused when the file no longer holds that place:
someone cut lines off or put an older file back. The mark travels with the caller; the file
itself is not signed. Standard library only. Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import base64
import contextlib
import datetime
import errno
import hashlib
import json
import os
import re
import threading
import time

try:
    import fcntl
except ImportError:         # Windows
    fcntl = None
    import msvcrt

MAX_ITEMS = 50000       # items in one list, open and closed together
MAX_STEPS = 64          # steps of one item
MAX_DATA = 4096         # bytes of an item's data, as JSON
MAX_WHAT, MAX_NOTE = 200, 500

_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,63}")
_STATE = re.compile(r"[a-z][a-z0-9_-]{0,31}")
_FIELD = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]{0,31}")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_PROOF = re.compile(r"[A-Za-z0-9][A-Za-z0-9./:_+-]{0,63}")
_MARK = re.compile(r"(0|[1-9][0-9]{0,11})-[0-9a-f]{16}")

DEFAULT_FLOW = {"open": ("done",), "done": ()}
# A purchase invoice. "disputed" can be reached from every state but the last and leads back to
# "checked": also from "paid", for a payment that the bank sent back. An item that only "disputed"
# can follow is done: it is not waiting and not in todo.open.
DISPUTED = "disputed"
INVOICE_FLOW = {"new": ("checked", DISPUTED), "checked": ("booked", DISPUTED),
                "booked": ("paid", DISPUTED), DISPUTED: ("checked", "closed"),
                "paid": (DISPUTED,), "closed": ()}


class FollowupError(ValueError):
    """A refused change. The text is made here and quotes only states and checked keys."""


def _canon(v):
    return json.dumps(v, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _hash(body):
    return hashlib.blake2s(_canon(body)).hexdigest()


def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _check_date(text, what):
    if text is None:
        return None
    try:
        if not _DATE.fullmatch(text):
            raise ValueError
        datetime.date.fromisoformat(text)
    except (TypeError, ValueError):
        raise FollowupError(f"{what} is not a date as YYYY-MM-DD") from None
    return text


def _check_data(v, depth=0):
    if depth > 8:
        raise FollowupError("data is nested too deep")
    if isinstance(v, dict):
        for k, x in v.items():
            if not isinstance(k, str) or not _FIELD.fullmatch(k):
                raise FollowupError("a field name in data may hold letters, digits, dot, dash and underscore only")
            _check_data(x, depth + 1)
    elif isinstance(v, list):
        for x in v:
            _check_data(x, depth + 1)


def _marked(v):
    """Stored data on its way out, in Volmandaat text form: every text is outside data."""
    if isinstance(v, str):
        return {"$untrusted": v}
    if isinstance(v, list):
        return [_marked(x) for x in v]
    if isinstance(v, dict):
        return {k: _marked(x) for k, x in v.items()}
    return v


class _Busy(Exception):
    """Another process holds the file, and holds it long. Nothing was read or written."""


def _lock_file(f):
    """Wait until this process alone may write the file; closing it lets go. On a file system
    without locks the size check of LineFile is what remains."""
    try:
        if fcntl:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        else:                               # a byte no file reaches, so readers are never blocked
            f.seek(0x7FFFFFFE)
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)   # tries for ten seconds
            except OSError as e:
                if e.errno in (errno.EACCES, errno.EDEADLK, getattr(errno, "EDEADLOCK", None)):
                    raise _Busy from None
                raise
    except OSError as e:
        if e.errno not in (errno.ENOLCK, errno.ENOSYS, errno.EOPNOTSUPP, errno.EINVAL):
            raise


class LineFile:
    """A file that only grows by whole lines, shared safely by every process that has it open.

    A change is made while the file is locked, and starts by reading the lines another process
    added since. So two doors on one file see each other's work and never write over it. When the
    file was cut back, replaced or removed meanwhile, nothing is written: a person must look.

    A subclass gives _take(line), which checks one line and applies it, error (the exception) and
    words (what the file is called, what a refused write means)."""

    error, words = ValueError, ("the file", "nothing was changed")

    def _start(self, path):
        self.path, self.broken = path, False
        self._size, self._last = 0, b""     # bytes that were read or written, and the last line of them
        self._file = None
        if path and os.path.exists(path):
            with open(path, "rb") as f:
                self._read(f)

    def _read(self, f):
        """Take in the lines after the ones we know. What follows the last newline was cut off by a
        crash, or is being written: it was never answered."""
        f.seek(self._size - len(self._last))
        raw = f.read()
        if not raw.startswith(self._last):
            self.broken = True
            raise self.error(f"{self.words[0]} was cut back or replaced by something else; {self.words[1]}. "
                             "A person must look at it")
        raw = raw[len(self._last):]
        for line in raw[:raw.rfind(b"\n") + 1].split(b"\n")[:-1]:
            try:
                self._take(line.rstrip(b"\r"))
            except self.error:
                self.broken = True
                raise
            self._last = line + b"\n"
            self._size += len(self._last)

    def _wait(self):
        return self.error(f"another program is busy with {self.words[0]}; {self.words[1]}: ask again")

    def _fail(self):
        self.broken = True
        raise self.error(f"{self.words[0]} could not be written; {self.words[1]}") from None

    @contextlib.contextmanager
    def _held(self):
        """The file, locked and read up to its end, while a change is judged and written."""
        if not self.path or self.broken:
            yield
            return
        try:
            f = self._file = open(self.path, "r+b", buffering=0)
        except FileNotFoundError:
            if self._size:
                self._fail()
            yield                           # the first line makes the file
            return
        except OSError:
            self._fail()
        try:
            try:
                _lock_file(f)
                self._read(f)
            except _Busy:
                raise self._wait() from None
            except OSError:
                self._fail()
            yield
        finally:
            self._file = None
            self._let_go(f)

    @staticmethod
    def _let_go(f):
        try:
            if not fcntl:
                f.seek(0x7FFFFFFE)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        f.close()

    def _append(self, line):
        """Write one line (without its newline) inside _held(). On disk before this returns."""
        if self.broken:
            raise self.error(f"{self.words[0]} could not be written earlier; a person must look at it")
        if not self.path:
            return
        f, line = self._file, line + b"\n"
        try:
            if f is None:
                f = os.fdopen(os.open(self.path, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600), "r+b",
                              buffering=0)
                _lock_file(f)
                if os.fstat(f.fileno()).st_size:
                    raise self.error(f"another program made {self.words[0]} at this moment; {self.words[1]}: ask again")
            f.truncate(self._size)
            f.seek(self._size)
            if f.write(line) != len(line):
                raise OSError(errno.ENOSPC, "not all of the line was written")
            os.fsync(f.fileno())
        except _Busy:
            raise self._wait() from None
        except OSError:
            self._fail()
        finally:
            if f is not None and f is not self._file:
                self._let_go(f)
        self._size, self._last = self._size + len(line), line

    def _catch_up(self):
        """Before reading: take in what another process wrote. A file that cannot be opened now
        leaves what is in memory."""
        if not self.path or self.broken:
            return
        try:
            if os.stat(self.path).st_size == self._size:
                return
            f = open(self.path, "rb")
        except OSError:
            return
        with f:
            self._read(f)


class Worklist(LineFile):
    """Items by key, each in one state of a flow, kept in a hash-chained file.

    flow: {state: (states that may follow)}. The first state is where a new item starts; a
          state that nothing follows closes the item.
    path: the file. Without one the list lives in memory, which is fine for a test only.
    proven: states that only the door sets, with proof (step(..., proof=...)). A step to such
          a state without proof is refused, so a caller of todo.step cannot reach it.

    A file whose chain does not hold raises FollowupError here: the door does not start on it.
    When a line cannot be written, the change is not made and every later call is refused. Two
    processes may use one file (LineFile)."""

    error, words = FollowupError, ("the follow-up file", "nothing was changed")

    def __init__(self, path=None, flow=None, max_items=MAX_ITEMS, clock=time.time, proven=()):
        flow = dict(flow or DEFAULT_FLOW)
        for state, after in flow.items():
            if not _STATE.fullmatch(state) or any(a not in flow for a in after):
                raise FollowupError("a flow maps each state to states of the same flow, in lowercase")
        self.flow = {s: tuple(a) for s, a in flow.items()}
        self.first = next(iter(self.flow))
        self.proven = frozenset(proven)
        if not self.proven <= set(self.flow) or self.first in self.proven:
            raise FollowupError("a proven state is a state of the flow, and not the first one")
        self.max_items, self.clock = max_items, clock
        self.items = {}
        self._lock = threading.Lock()
        self._n, self._prev = 0, "0" * 64
        self._heads = bytearray()       # eight bytes of every line's hash, to recognise a mark
        self._start(path)

    # ---- the file ---------------------------------------------------------------------------

    def _take(self, line):
        """Check one line of the file and apply it."""
        try:
            entry = json.loads(line)
            h = entry.pop("h")
            if entry["n"] != self._n + 1 or entry["prev"] != self._prev or _hash(entry) != h:
                raise ValueError
            if entry["op"] == "add" and entry["key"] in self.items:
                raise ValueError
            if entry["op"] == "step" and entry["state"] not in self.flow[self.items[entry["key"]]["state"]]:
                raise ValueError
            self._apply(entry)
            self._heads += bytes.fromhex(h[:16])
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            raise FollowupError(f"the follow-up file {self.path} does not hold at line {self._n + 1}") from None
        self._n, self._prev = entry["n"], h

    def _write(self, entry):
        """Put one change in the file, then in memory. Nothing is answered before it is on disk."""
        entry = {"n": self._n + 1, "t": int(self.clock()), **entry, "prev": self._prev}
        h = _hash(entry)
        self._append(_canon(dict(entry, h=h)))
        self._apply(entry)
        self._heads += bytes.fromhex(h[:16])
        self._n, self._prev = entry["n"], h

    def refresh(self):
        """Take in what another process added to the file."""
        with self._lock:
            self._catch_up()

    def _apply(self, e):
        if e["op"] == "add":
            self.items[e["key"]] = {"key": e["key"], "what": e["what"], "state": self.first, "due": e.get("due"),
                                    "data": e.get("data"), "t": e["t"],
                                    "steps": [{"t": e["t"], "state": self.first, "who": e.get("who")}]}
        else:
            item = self.items[e["key"]]
            item["state"] = e["state"]
            if e.get("due"):
                item["due"] = e["due"]
            item["steps"].append({k: e[k] for k in ("t", "state", "who", "note", "proof") if e.get(k) is not None})
            item.pop("proof", None)         # it belonged to the state that is left; the step keeps it
            if e.get("proof") is not None:
                item["proof"] = e["proof"]

    # ---- changes ----------------------------------------------------------------------------

    def _is_open(self, item):
        """Done is a state that nothing follows, or only a dispute afterwards."""
        return any(s != DISPUTED for s in self.flow.get(item["state"], ()))

    def _view(self, item):
        return {"key": item["key"], "state": item["state"], "next": list(self.flow.get(item["state"], ()))}

    def add(self, key, what, data=None, due=None, who=None):
        """A new item in the first state. A key that exists changes nothing and says so."""
        if not isinstance(key, str) or not _KEY.fullmatch(key):
            raise FollowupError("a key holds letters, digits, dot, dash, underscore and slash, at most 64")
        if not isinstance(what, str) or not 1 <= len(what) <= MAX_WHAT:
            raise FollowupError(f"what is a text of 1 to {MAX_WHAT} characters")
        _check_date(due, "due")
        if data is not None:
            if not isinstance(data, dict):
                raise FollowupError("data is an object")
            _check_data(data)
            if len(_canon(data)) > MAX_DATA:
                raise FollowupError(f"data is larger than {MAX_DATA} bytes")
        with self._lock, self._held():
            item = self.items.get(key)
            if item is not None:
                old, new = item["data"] or {}, data or {}
                differs = sorted(k for k in set(old) | set(new) if old.get(k) != new.get(k)) if data is not None else []
                return {**self._view(item), "new": False, "differs": differs}
            if len(self.items) >= self.max_items:
                raise FollowupError("the list is full")
            self._write({"op": "add", "key": key, "what": what, "due": due, "data": data,
                         "who": _b64(who) if who else None})
            return {**self._view(self.items[key]), "new": True, "differs": []}

    def step(self, key, state, note=None, due=None, expect=None, who=None, proof=None):
        """Move an item to a state the flow allows from where it is. proof: for a proven state,
        what the door saw, as a flat object of numbers and short codes."""
        if proof is not None and (not isinstance(proof, dict) or not 1 <= len(proof) <= 8 or any(
                not isinstance(k, str) or not _FIELD.fullmatch(k) or isinstance(v, bool)
                or not (isinstance(v, (int, float)) or (isinstance(v, str) and _PROOF.fullmatch(v)))
                for k, v in proof.items())):
            raise FollowupError("a proof is a flat object of at most eight numbers and short codes")
        if note is not None and (not isinstance(note, str) or len(note) > MAX_NOTE):
            raise FollowupError(f"a note is a text of at most {MAX_NOTE} characters")
        _check_date(due, "due")
        with self._lock, self._held():
            item = self.items.get(key) if isinstance(key, str) else None
            if item is None:
                raise FollowupError("there is no item with this key")
            now = item["state"]
            if expect is not None and expect != now:
                raise FollowupError(f"the item is in state '{now}', not in the state you expected")
            allowed = self.flow.get(now, ())
            if not allowed:
                raise FollowupError(f"the item is closed in state '{now}'")
            if state not in allowed:
                raise FollowupError(f"from '{now}' the next state is one of: {', '.join(allowed)}")
            if (state in self.proven) != (proof is not None):
                raise FollowupError(f"the state '{state}' is set by the door when it has the proof, not by a caller"
                                    if proof is None else f"the state '{state}' takes no proof")
            if len(item["steps"]) >= MAX_STEPS:
                raise FollowupError(f"this item has had {MAX_STEPS} steps; a person must look at it")
            self._write({"op": "step", "key": key, "state": state, "note": note or None, "due": due,
                         "who": _b64(who) if who else None, **({"proof": proof} if proof is not None else {})})
            return {**self._view(item), "open": self._is_open(item)}

    # ---- reading ----------------------------------------------------------------------------

    def mark(self):
        """Where the list stands: the number of its last line and the start of that line's hash."""
        with self._lock:
            self._catch_up()
            return self._mark()

    def _mark(self):
        return f"{self._n}-{self._heads[-8:].hex() if self._n else '0' * 16}"

    def _holds(self, mark):
        if not isinstance(mark, str) or not _MARK.fullmatch(mark):
            raise FollowupError("a mark is what an earlier answer gave as mark")
        n, _, head = mark.partition("-")
        n = int(n)
        if n == 0:
            return head == "0" * 16
        return n <= self._n and self._heads[8 * n - 8:8 * n].hex() == head

    def index(self, field):
        """{value: [items]} over the items whose data holds a plain text under `field`. The
        items are copies: key, state, data and, when it has one, proof; proofs lists every proof
        it ever had, the latest last."""
        with self._lock:
            self._catch_up()
            out = {}
            for i in self.items.values():
                v = (i["data"] or {}).get(field)
                if isinstance(v, str):
                    row = {k: i[k] for k in ("key", "state", "data", "proof") if k in i}
                    row["proofs"] = [s["proof"] for s in i["steps"] if s.get("proof")]
                    out.setdefault(v, []).append(row)
            return out

    def open(self, before=None, state=None, limit=50, skip=0, data=False, since=None):
        """Open items, oldest due date first (items without one last). since: a mark from an
        earlier answer; refused when the file no longer holds that place."""
        _check_date(before, "before")
        with self._lock:
            self._catch_up()
            if since is not None and not self._holds(since):
                raise FollowupError("the list does not hold the place of your mark: lines were cut off or an older "
                                    "file was put back. A person must look at it")
            waiting = [i for i in self.items.values() if self._is_open(i)]
            states = {}
            for i in waiting:
                states[i["state"]] = states.get(i["state"], 0) + 1
            found = [i for i in waiting if (state is None or i["state"] == state)
                     and (before is None or (i["due"] is not None and i["due"] <= before))]
            found.sort(key=lambda i: (i["due"] or "9999-99-99", i["t"], i["key"]))
            page = found[skip:skip + limit]
            out = []
            for i in page:
                row = {**self._view(i), "what": {"$untrusted": i["what"]}, "steps": len(i["steps"])}
                if i["due"]:
                    row["due"] = i["due"]
                if data and i["data"] is not None:
                    row["data"] = _marked(i["data"])
                out.append(row)
            return {"items": out, "count": len(found), "more": skip + len(page) < len(found), "states": states,
                    "mark": self._mark()}

    def get(self, key):
        """One item with its history: who did what, and when."""
        with self._lock:
            self._catch_up()
            item = self.items.get(key) if isinstance(key, str) else None
            if item is None:
                raise FollowupError("there is no item with this key")
            history = []
            for s in item["steps"]:
                row = {"t": "t:" + time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(s["t"])), "state": s["state"]}
                if s.get("who"):
                    row["who"] = "b64:" + s["who"]
                if s.get("note"):
                    row["note"] = {"$untrusted": s["note"]}
                if s.get("proof"):
                    row["proof"] = s["proof"]
                history.append(row)
            out = {**self._view(item), "open": self._is_open(item), "what": {"$untrusted": item["what"]},
                   "history": history}
            if item["due"]:
                out["due"] = item["due"]
            if item["data"] is not None:
                out["data"] = _marked(item["data"])
            return out


def verify_followup(path, flow=None, since=None):
    """(True, lines) when the file's chain holds and every step fits the flow, else (False, 0).
    since: a mark from an earlier answer; the file must still hold that place."""
    try:
        work = Worklist(path, flow)
        if since is not None and not work._holds(since):
            return False, 0
        return True, work._n
    except (FollowupError, OSError):
        return False, 0


def add_followup_tools(host, work, prefix="todo."):
    """Give a ToolHost the follow-up tools on one Worklist. Each change records the caller's key."""
    from .bridge import ToolFailure, _AxlValue

    def tool(fn):
        def run(a, caller=None):
            try:
                return _AxlValue(fn(a, caller))
            except FollowupError as e:
                raise ToolFailure(str(e)) from None
        return run

    host.add_tool(prefix + "add", "Put one piece of work on the follow-up list. A key that is already there "
                  "changes nothing: new is false and differs names the data fields that are not the same.",
                  "{key: text<1..64>, what: text<1..200>, due?: text<10..10>, data?: map<any>}",
                  tool(lambda a, who: work.add(a["key"], a["what"], a.get("data"), a.get("due"), who)), caller=True)
    host.add_tool(prefix + "step", "Move an item to its next state. next in every answer lists the states "
                  "that may follow. from: refuse when the item is not in that state.",
                  "{key: text<1..64>, state: text<1..32>, note?: text<0..500>, due?: text<10..10>, from?: text<1..32>}",
                  tool(lambda a, who: work.step(a["key"], a["state"], a.get("note"), a.get("due"), a.get("from"), who)),
                  caller=True)
    host.add_tool(prefix + "open", "What is waiting, oldest due date first. before: only items due on or before "
                  "that day (YYYY-MM-DD). mark: where the list stands; hand it to the next session, which gives "
                  "it back as since and is refused when the list was cut back.",
                  "{before?: text<10..10>, state?: text<1..32>, limit?: int<1..100>, skip?: int<0..100000>, data?: bool, "
                  "since?: text<18..29>}",
                  tool(lambda a, _: work.open(a.get("before"), a.get("state"), a.get("limit", 50), a.get("skip", 0),
                                              a.get("data", False), a.get("since"))), caller=True)
    host.add_tool(prefix + "get", "One item with its data and its history.", "{key: text<1..64>}",
                  tool(lambda a, _: work.get(a["key"])), caller=True)
