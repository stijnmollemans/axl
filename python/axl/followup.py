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

The file's head is not signed or anchored elsewhere: cutting off its last lines is not
detected. Standard library only. AXL was conceived by Stijn Mollemans. See NOTICE.
"""
import base64
import datetime
import hashlib
import json
import os
import re
import threading
import time

MAX_ITEMS = 50000       # items in one list, open and closed together
MAX_STEPS = 64          # steps of one item
MAX_DATA = 4096         # bytes of an item's data, as JSON
MAX_WHAT, MAX_NOTE = 200, 500

_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,63}")
_STATE = re.compile(r"[a-z][a-z0-9_-]{0,31}")
_FIELD = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]{0,31}")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

DEFAULT_FLOW = {"open": ("done",), "done": ()}
# A purchase invoice. "disputed" can be reached from every open state and leads back to "checked".
INVOICE_FLOW = {"new": ("checked", "disputed"), "checked": ("booked", "disputed"),
                "booked": ("paid", "disputed"), "disputed": ("checked", "closed"),
                "paid": (), "closed": ()}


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
    """Stored data on its way out, in AXL text form: every text is outside data."""
    if isinstance(v, str):
        return {"$untrusted": v}
    if isinstance(v, list):
        return [_marked(x) for x in v]
    if isinstance(v, dict):
        return {k: _marked(x) for k, x in v.items()}
    return v


class Worklist:
    """Items by key, each in one state of a flow, kept in a hash-chained file.

    flow: {state: (states that may follow)}. The first state is where a new item starts; a
          state that nothing follows closes the item.
    path: the file. Without one the list lives in memory, which is fine for a test only.

    A file whose chain does not hold raises FollowupError here: the door does not start on it.
    When a line cannot be written, the change is not made and every later call is refused."""

    def __init__(self, path=None, flow=None, max_items=MAX_ITEMS, clock=time.time):
        flow = dict(flow or DEFAULT_FLOW)
        for state, after in flow.items():
            if not _STATE.fullmatch(state) or any(a not in flow for a in after):
                raise FollowupError("a flow maps each state to states of the same flow, in lowercase")
        self.flow = {s: tuple(a) for s, a in flow.items()}
        self.first = next(iter(self.flow))
        self.path, self.max_items, self.clock = path, max_items, clock
        self.items, self.broken = {}, False
        self._lock = threading.Lock()
        self._n, self._prev, self._size = 0, "0" * 64, 0
        if path and os.path.exists(path):
            self._load()

    # ---- the file ---------------------------------------------------------------------------

    def _load(self):
        with open(self.path, "rb") as f:
            raw = f.read()
        end = raw.rfind(b"\n") + 1          # a last line cut off by a crash was never answered
        for number, line in enumerate(raw[:end].splitlines(), 1):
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
            except (ValueError, KeyError, TypeError, AttributeError):
                raise FollowupError(f"the follow-up file {self.path} does not hold at line {number}") from None
            self._n, self._prev = entry["n"], h
        self._size = end

    def _write(self, entry):
        """Put one change in the file, then in memory. Nothing is answered before it is on disk."""
        if self.broken:
            raise FollowupError("the follow-up file could not be written earlier; a person must look at it")
        entry = {"n": self._n + 1, "t": int(self.clock()), **entry, "prev": self._prev}
        h = _hash(entry)
        if self.path:
            try:
                fd = os.open(self.path, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600)
                with os.fdopen(fd, "r+b") as f:
                    f.truncate(self._size)
                    f.seek(self._size)
                    f.write(_canon(dict(entry, h=h)) + b"\n")
                    f.flush()
                    os.fsync(f.fileno())
                    self._size = f.tell()
            except OSError:
                self.broken = True
                raise FollowupError("the follow-up file could not be written; nothing was changed") from None
        self._apply(entry)
        self._n, self._prev = entry["n"], h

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
            item["steps"].append({k: e[k] for k in ("t", "state", "who", "note") if e.get(k) is not None})

    # ---- changes ----------------------------------------------------------------------------

    def _is_open(self, item):
        return bool(self.flow.get(item["state"]))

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
        with self._lock:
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

    def step(self, key, state, note=None, due=None, expect=None, who=None):
        """Move an item to a state the flow allows from where it is."""
        if note is not None and (not isinstance(note, str) or len(note) > MAX_NOTE):
            raise FollowupError(f"a note is a text of at most {MAX_NOTE} characters")
        _check_date(due, "due")
        with self._lock:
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
            if len(item["steps"]) >= MAX_STEPS:
                raise FollowupError(f"this item has had {MAX_STEPS} steps; a person must look at it")
            self._write({"op": "step", "key": key, "state": state, "note": note or None, "due": due,
                         "who": _b64(who) if who else None})
            return {**self._view(item), "open": self._is_open(item)}

    # ---- reading ----------------------------------------------------------------------------

    def open(self, before=None, state=None, limit=50, skip=0, data=False):
        """Open items, oldest due date first (items without one last)."""
        _check_date(before, "before")
        with self._lock:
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
            return {"items": out, "count": len(found), "more": skip + len(page) < len(found), "states": states}

    def get(self, key):
        """One item with its history: who did what, and when."""
        with self._lock:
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
                history.append(row)
            out = {**self._view(item), "open": self._is_open(item), "what": {"$untrusted": item["what"]},
                   "history": history}
            if item["due"]:
                out["due"] = item["due"]
            if item["data"] is not None:
                out["data"] = _marked(item["data"])
            return out


def verify_followup(path, flow=None):
    """(True, lines) when the file's chain holds and every step fits the flow, else (False, 0)."""
    try:
        return True, Worklist(path, flow)._n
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
                  "that day (YYYY-MM-DD).",
                  "{before?: text<10..10>, state?: text<1..32>, limit?: int<1..100>, skip?: int<0..100000>, data?: bool}",
                  tool(lambda a, _: work.open(a.get("before"), a.get("state"), a.get("limit", 50), a.get("skip", 0),
                                              a.get("data", False))), caller=True)
    host.add_tool(prefix + "get", "One item with its data and its history.", "{key: text<1..64>}",
                  tool(lambda a, _: work.get(a["key"])), caller=True)
