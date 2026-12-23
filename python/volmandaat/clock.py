"""The time clock: hours that the worker and the employer can both prove.

In most time clocks the employer can change a punch and the worker has a screen to look at. Here
the worker's own key signs "I clock in now, after that last registration", the clock signs what it
registered, and both signatures stay together in a form of about 700 bytes that the worker keeps.

    clock = Clock("BE0123456749", "C1-2027", key=device.public, staff={"17": ann.public},
                  managers=[boss.public], path="clock.book")
    add_clock_tools(host, clock)      # clock.*: workers; staff.*: the manager; pay.*: payroll; view.*: inspection

    mine = Mine(ann, clock_key, path="my-hours")        # on the worker's phone
    host.call("clock.punch", mine.punch("in"))          # ... and mine.take(result, receipt) keeps the proof

    verify_series(forms, clock_key)   # anyone, offline: every form, their order, the hours per day
    verify_sheet(sheet, clock_key)    # payroll: minutes per person per day, and no hour of the day

A forgotten punch is put right with a change: the worker signs the hours of that day as they were
(clock.ask), and a manager signs yes or no (staff.decide). What was punched stays in the book, and
so does a request that nobody answered.

What the employer, who holds the clock and its key, can still do: refuse to register; cut off the
end of a series, or leave out a decision the phone never saw. The worker's own copy shows the first
two. A signature allows a few minutes of play: ten back and five on, and there too the copy tells.

Hours belong to the day on which a shift began, in Belgian time. Breaks are not counted as work;
whether they are paid is for the work rules. The clock points out a rest under 11 hours between two
days and more than 6 hours without a pause of 15 minutes (Labour Act of 16 March 1971, articles
38ter and 38quater). It points, a person judges: the act has exceptions.

A key is not a person: whoever holds the phone can punch with it. There is no place, photo or
fingerprint in here, on purpose. This is not a payroll program and gives no legal advice.
Standard library and the receipt code only. Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import calendar
import datetime
import functools
import hashlib
import re
import sys
import threading
import time

from .cbor import CBORError, Tag, decode, encode
from .followup import LineFile
from .guard import GuardError, act_hash, approve, open_approval, verify_receipt
from .invoice import belgian_vat_ok
from .message import MAX_TIME, UNTRUSTED_TAG, VolmandaatError, _to_text, _to_wire, b64d, b64e

PUNCHES = ("in", "break", "back", "out")
MAX_SHIFT = 14 * 3600       # a shift that runs longer was not clocked out: it stays open until it is changed
MAX_STAFF = 150             # people on one clock: the largest sheet still fits one message
MAX_SPANS = 8               # pieces of work in one changed day
MAX_PIECES = 32             # pieces of work, and requests, that a worker can begin in one day
MAX_BACK = 366              # days a change may go back
MAX_WHY = 120               # characters of a reason
MAX_FORM = 2048             # bytes of a signed registration
MAX_SHEET = 60_000          # bytes of a signed sheet
MAX_PAGE = 64               # forms in one answer
MAX_ASKED = 30              # requests in one answer
MAX_FLAGS = 500             # flags in one answer
MAX_DAY = 2400              # minutes: a day of 25 hours can begin two shifts of 14 hours
SIGNED_FOR = 300            # seconds that a signature made by Mine stays usable
SIGN_LIFE = 900             # seconds that a signature may still run at the moment of the registration
CLOCK_SLACK = 300           # seconds the clock may be set back before it wants a person
REST, STRETCH, PAUSE = 11 * 3600, 6 * 3600, 15 * 60
CHAIN_CONTEXT = b"AXL/1 clock"
START = bytes(16)           # what a worker's first registration names as the one before it

_FIRM = re.compile(r"[A-Z]{2}[A-Z0-9]{2,13}")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,15}")
_DAY = re.compile(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}")
_MONTH = re.compile(r"20[0-9]{2}-(0[1-9]|1[0-2])")
_TIME = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]b?")
# no control characters and none that turn or break a line on a screen
_WHY = re.compile("[^\x00-\x1f\x7f-\x9f\u200e\u200f\u2028-\u202e\u2066-\u2069]{1,%d}" % MAX_WHY)
_COMMON = {"kind", "firm", "clock", "id", "nr", "t", "who", "by", "prev", "ok"}
_FIELDS = {"punch": _COMMON | {"what", "last"}, "ask": _COMMON | {"day", "spans", "why", "last"},
           "decide": _COMMON | {"of", "yes", "boss"}}
_ENTRY = {"id", "days", "total", "open", "waiting"}


class ClockError(ValueError):
    """A refused registration, or a form that does not prove itself. The text is made here and
    never quotes a reason someone wrote."""


# ---- Belgian time ---------------------------------------------------------------------------

@functools.lru_cache(maxsize=64)
def _summer(year):
    """Summer time of a year: from the last Sunday of March to that of October, 01:00 UTC."""
    def last_sunday(month):
        d = datetime.date(year, month, 31)
        return calendar.timegm((d - datetime.timedelta(days=(d.weekday() + 1) % 7)).timetuple()) + 3600
    return last_sunday(3), last_sunday(10)


def _utc(t):
    """Epoch second t as a date and time. Not time.gmtime: Windows refuses that after the year 3000."""
    return datetime.datetime(1970, 1, 1) + datetime.timedelta(seconds=t)


def _offset(t):
    first, last = _summer(_utc(t).year)
    return 7200 if first <= t < last else 3600


def day_of(t):
    """The date in Belgium at epoch second t, as "2026-12-21"."""
    return _utc(t + _offset(t)).strftime("%Y-%m-%d")


def clock_of(t):
    """The time of day in Belgium, as "08:55"."""
    return _utc(t + _offset(t)).strftime("%H:%M")


def _date(day):
    try:
        if isinstance(day, str) and _DAY.fullmatch(day):
            return datetime.date.fromisoformat(day)
    except ValueError:
        pass
    raise ClockError("a day is written as 2026-12-21")


def _at(date, hhmm):
    """Epoch seconds of a time of day in Belgium. One hour comes twice in the last night of October:
    "02:30" is the first, "02:30b" the second. The hour that does not exist in March is refused."""
    base = calendar.timegm(date.timetuple()) + int(hhmm[:2]) * 3600 + int(hhmm[3:5]) * 60
    found = [base - offset for offset in (7200, 3600) if _offset(base - offset) == offset]
    if hhmm.endswith("b"):
        if len(found) < 2:
            raise ClockError("only the hour that comes twice in October has a second time, as 02:30b")
        return found[1]
    if not found:
        raise ClockError("this hour does not exist on this day: the clocks go forward")
    return found[0]


def _shown(t):
    """The time of day as _at reads it back."""
    return clock_of(t) + ("b" if _offset(t) != _offset(t - 3600) and clock_of(t) == clock_of(t - 3600) else "")


def _moments(day, spans):
    """[["08:55", "12:30"], ...] of one day as epoch seconds. A time of day that is earlier than the
    one before it is one of the next day."""
    date = _date(day)
    if not (isinstance(spans, list) and len(spans) <= MAX_SPANS and all(
            isinstance(s, list) and len(s) == 2 and all(isinstance(x, str) and _TIME.fullmatch(x) for x in s)
            for s in spans)):
        raise ClockError(f"give at most {MAX_SPANS} pieces of work, each as [\"08:55\", \"12:30\"]")
    out, last, before = [], "", 0
    for start, end in spans:
        if start == end:
            raise ClockError("a piece of work ends later than it starts")
        piece = []
        for x in (start, end):
            twice = x.endswith("b") and x[:2] == last[:2] and not last.endswith("b")       # 02:50, then 02:20b
            if x < last and not twice:
                date += datetime.timedelta(days=1)
            piece.append(_at(date, x))
            if piece[-1] < before:
                raise ClockError("the pieces of work must follow each other")
            last, before = x, piece[-1]
        out.append(piece)
    if out and out[-1][1] - out[0][0] > 86400:
        raise ClockError("the pieces of work must follow each other within 24 hours")
    return out


# ---- the signed form --------------------------------------------------------------------------

def _int(v, low, high):
    return type(v) is int and low <= v <= high


def _is_time(v):
    return isinstance(v, Tag) and v.tag == 1 and _int(v.value, 0, MAX_TIME - 86400)


def _bytes(v, n):
    return isinstance(v, bytes) and len(v) == n


def pack(record, receipt):
    """The signed form: the record (Volmandaat text form) and its receipt as one deterministic item."""
    try:
        return encode([_to_wire(record), receipt])
    except (CBORError, VolmandaatError) as e:
        raise ClockError(f"this record cannot be put in binary form: {type(e).__name__}") from None


def head(form):
    """Sixteen bytes that name a registration together with its signatures."""
    return hashlib.blake2s(CHAIN_CONTEXT + form, digest_size=16).digest()


def call_of(record):
    """The call that makes this record, as (tool, arguments): what its receipt must name.
    record: a checked record in Volmandaat text form."""
    kind = record["kind"]
    if kind == "sheet":
        return ("clock.sheet" if "who" in record else "pay.sheet"), {"month": record["month"]}
    if kind == "punch":
        to, args = "clock.punch", {"what": record["what"], "last": record["last"]}
    elif kind == "ask":
        to, args = "clock.ask", dict(_to_text({"day": record["day"], "spans": record["spans"],
                                               "why": record["why"]["$untrusted"]}), last=record["last"])
    else:
        to, args = "staff.decide", {"id": record["id"], "nr": record["of"], "yes": record["yes"]}
    return to, dict(args, ok=record["ok"])


def _check_place(r):
    if not (isinstance(r["firm"], str) and _FIRM.fullmatch(r["firm"])
            and (not r["firm"].startswith("BE") or belgian_vat_ok(r["firm"]))):
        raise ClockError("the firm's VAT number does not hold")
    if not (isinstance(r["clock"], str) and _NAME.fullmatch(r["clock"])) or not _is_time(r["t"]):
        raise ClockError("the clock's name or the time is malformed")


def _check(r):
    """The shape of a registration. r is in wire form."""
    fields = _FIELDS.get(r.get("kind")) if isinstance(r.get("kind"), str) else None
    if set(r) != fields:
        raise ClockError("this form is not a registration of a time clock")
    _check_place(r)
    if not (_int(r["nr"], 1, 2 ** 31) and _bytes(r["who"], 32) and _bytes(r["by"], 32) and _bytes(r["prev"], 16)
            and isinstance(r["id"], str) and _NAME.fullmatch(r["id"]) and _bytes(r.get("last", START), 16)):
        raise ClockError("the registration is malformed")
    if r["kind"] == "punch":
        good = r["what"] in PUNCHES
    elif r["kind"] == "ask":
        why = r["why"]
        good = isinstance(why, Tag) and why.tag == UNTRUSTED_TAG and isinstance(why.value, str) and _WHY.fullmatch(why.value)
        _moments(r["day"], r["spans"])
    else:
        good = _int(r["of"], 1, 2 ** 31) and type(r["yes"]) is bool and _bytes(r["boss"], 32)
    if not good:
        raise ClockError("the registration is malformed")


def _check_own_word(r, key):
    """The signature of the person inside a registration: the worker's under a punch or a request, a
    manager's under a decision. On exactly this call, for the one who sent it, on this clock and at
    this moment."""
    try:
        ok = open_approval(r["ok"])
    except GuardError as e:
        raise ClockError(f"the person's signature does not hold: {e}") from None
    to, args = call_of(_to_text(r))
    del args["ok"]
    signer = r["boss"] if r["kind"] == "decide" else r["who"]
    if ok["k"] != signer or ok["aud"] != r["by"] or ok["rsc"] != key or ok["act"] != act_hash(to, args):
        raise ClockError("the person signed something else than this")
    if not r["t"].value <= ok["exp"] <= r["t"].value + SIGN_LIFE:
        raise ClockError("the person's signature is not of this moment: sign again, and compare the clock of the "
                         "phone with the time clock")


def _open(form, key, check, limit=MAX_FORM):
    """Decode a signed form, check what it says and then its receipt, which must be the one of
    exactly the call that makes this record. Returns (record in wire form, the receipt's fields)."""
    if not isinstance(form, bytes) or not 0 < len(form) <= limit:
        raise ClockError(f"a signed form is 1 to {limit} bytes")
    try:
        record, receipt = decode(form)
        check(record)
        text = _to_text(record)
        got = verify_receipt(receipt, key, *call_of(text), text)
    except ClockError:
        raise
    except GuardError as e:
        raise ClockError(f"the signature of the clock does not hold: {e}") from None
    except (CBORError, VolmandaatError, KeyError, TypeError, ValueError, AttributeError, RecursionError):
        raise ClockError("this is not a signed form of a time clock") from None
    return record, got


def verify_form(form, key):
    """Check one registration against the clock's public key, offline: both signatures, the call
    they are for, and every byte. Returns {"record": in Volmandaat text form, "head"}."""
    record = _open_form(form, key)
    return {"record": _to_text(record), "head": head(form)}


def _open_form(form, key):
    record, got = _open(form, key, _check)
    if got["for"] != record["by"]:
        raise ClockError("the clock gave this answer to someone else")
    _check_own_word(record, key)
    return record


# ---- what a worker's registrations come to ------------------------------------------------------

def _minutes(spans):
    return (sum(b - a for a, b in spans) + 30) // 60


class _Series:
    """The registrations of one worker, in order. judge() says whether the next one is possible,
    apply() counts it. The clock, the worker's phone and an inspector all run this same code."""

    def __init__(self):
        self.nr, self.head, self.t, self.who, self.place = 0, START, 0, None, None
        self.tail = [(START, None)]     # the worker's last own registration, and each decision after it with its day
        self.begun = {}         # (kind, day) -> pieces of work or requests that began that day
        self.days = {}          # day -> [[from, to], ...] in epoch seconds
        self.run = None         # the shift that was not clocked out: {"day", "began", "since": None on a break}
        self.open, self.changed = set(), set()
        self.asks, self.waiting = {}, {}        # number -> (day, spans, why); day -> number of the request
        self.decided = []       # (day, yes, the manager's key)

    def on(self, t):
        """The shift that runs at t, or None. One that runs longer than MAX_SHIFT was forgotten."""
        return self.run if self.run and t - self.run["began"] <= MAX_SHIFT else None

    def _free(self, day, spans, t):
        on = self.on(t)
        if any(a < d and c < b for other, taken in self.days.items() if other != day for a, b in spans for c, d in taken) \
                or on and any(b > on["began"] for _, b in spans):
            raise ClockError("these hours overlap with the hours of another day")

    def judge(self, r):
        t, kind = r["t"].value, r["kind"]
        if (r["nr"], r["prev"]) != (self.nr + 1, self.head) or t < self.t:
            raise ClockError("a registration is missing, added or out of order")
        if self.nr and (r["who"], (r["firm"], r["clock"], r["id"])) != (self.who, self.place):
            raise ClockError("these registrations are not of one worker on one clock")
        # a request for a day that was decided on meanwhile must know of that decision
        known = [h for h, _ in self.tail]
        if kind == "ask":
            known = known[max((i for i, (_, day) in enumerate(self.tail) if day == r["day"]), default=0):]
        if kind != "decide" and r["last"] not in known:
            raise ClockError("the worker signed after another registration than the last one: ask clock.mine for what "
                             "is new, and sign again")
        on = self.on(t)
        if kind == "punch":
            what = r["what"]
            if what == "in" and on:
                raise ClockError("already clocked in")
            if what != "in" and not on:
                raise ClockError("not clocked in" if not self.run else
                                 "the last shift was not clocked out in time; clock in for a new one, and ask for a "
                                 "change of that day tomorrow")
            if what == "break" and on["since"] is None:
                raise ClockError("already on a break")
            if what == "back" and on["since"] is not None:
                raise ClockError("not on a break")
            if what in ("in", "back") and self.begun.get(("punch", on["day"] if on else day_of(t)), 0) >= MAX_PIECES:
                raise ClockError(f"a day has at most {MAX_PIECES} pieces of work")
        elif kind == "ask":
            if self.begun.get(("ask", day_of(t)), 0) >= MAX_PIECES:
                raise ClockError(f"at most {MAX_PIECES} requests on one day")
            if not r["day"] < day_of(t):
                raise ClockError("a change is for a day that is over; ask for it tomorrow")
            if on and on["day"] == r["day"]:
                raise ClockError("the shift of that day still runs; clock out first")
            if _date(r["day"]) < _date(day_of(t)) - datetime.timedelta(days=MAX_BACK):
                raise ClockError(f"a change goes back at most {MAX_BACK} days")
            spans = _moments(r["day"], r["spans"])
            if spans and spans[-1][1] > t:
                raise ClockError("these hours are not over yet")
            self._free(r["day"], spans, t)
        else:
            day = self.asks.get(r["of"], (None,))[0]
            if self.waiting.get(day) != r["of"]:
                raise ClockError("there is no request with this number that still waits for an answer")
            if r["boss"] == r["who"]:
                raise ClockError("nobody decides on their own hours")
            if r["yes"]:
                self._free(day, _moments(day, self.asks[r["of"]][1]), t)

    def apply(self, r, form):
        t, kind, decided = r["t"].value, r["kind"], None
        if kind == "punch":
            what, run = r["what"], self.run
            if what == "in":
                if run:
                    self.open.add(run["day"])
                self.run = {"day": day_of(t), "began": t, "since": t}
                self.days.setdefault(self.run["day"], [])
            else:
                if run["since"] is not None and what != "back" and t > run["since"]:
                    self.days[run["day"]].append([run["since"], t])
                run["since"] = t if what == "back" else None
                if what == "out":
                    self.run = None
            if what in ("in", "back"):
                day = self.run["day"]
                self.begun["punch", day] = self.begun.get(("punch", day), 0) + 1
        elif kind == "ask":
            self.begun["ask", day_of(t)] = self.begun.get(("ask", day_of(t)), 0) + 1
            self.asks[r["nr"]] = (r["day"], r["spans"], r["why"])
            self.waiting[r["day"]] = r["nr"]
        else:
            day, spans, _ = self.asks[r["of"]]
            del self.waiting[day]
            decided = day
            self.decided.append((day, r["yes"], r["boss"]))
            if r["yes"]:
                self.days[day] = _moments(day, spans)
                self.changed.add(day)
                self.open.discard(day)
                if self.run and self.run["day"] == day:
                    self.run = None
        self.nr, self.head, self.t = r["nr"], head(form), t
        self.tail = (self.tail if kind == "decide" else []) + [(self.head, decided)]
        self.who, self.place = r["who"], (r["firm"], r["clock"], r["id"])

    def open_days(self):
        return self.open | ({self.run["day"]} if self.run else set())

    def entry(self, month, t):
        """The hours of one month as a sheet made at t holds them: only days that are over, and no
        hour of the day. None when there is nothing to say."""
        today = day_of(t)

        def of(days):
            return sorted(int(d[8:]) for d in days if d.startswith(month) and d < today)

        days = [[d, _minutes(self.days[f"{month}-{d:02d}"])] for d in of(self.days)]
        days = [d for d in days if d[1]]
        out = {"days": days, "total": sum(n for _, n in days), "open": of(self.open_days()), "waiting": of(self.waiting)}
        return out if days or out["open"] or out["waiting"] else None

    def flags(self):
        """[(day, "rest"|"pause"|"open")]: what a person should look at."""
        out, end = [(d, "open") for d in self.open_days()], None
        for day in sorted(d for d, s in self.days.items() if s):
            spans = sorted(self.days[day])
            if end is not None and spans[0][0] - end < REST:
                out.append((day, "rest"))
            worked, last = 0, None
            for a, b in spans:
                worked = b - a if last is None or a - last >= PAUSE else worked + b - a
                last = b
                if worked > STRETCH:
                    out.append((day, "pause"))
                    break
            end = spans[-1][1]
        return sorted(out)


def _series(forms, key):
    s = _Series()
    for form in forms:
        record = _open_form(form, key)
        s.judge(record)
        s.apply(record, form)
        yield s


def verify_series(forms, key, who=None):
    """Check all registrations of one worker, from the first, offline.

    Returns {"who", "firm", "clock", "id", "nr", "head", "t", "days": {day: minutes}, "spans": {day:
    [["08:55", "12:30"], ...]}, "open", "waiting", "changed": lists of days, "decided": [(day, yes,
    the manager's key)], "flags": [(day, what)]}. Raises ClockError when one is missing, added,
    changed or impossible. Whether a deciding key is a manager's is for the reader to know."""
    s = _Series()
    for s in _series(forms, key):
        pass
    if who is not None and s.nr and s.who != who:
        raise ClockError("these registrations are of another worker")
    return _told(s)


def _told(s):
    firm, clock, staff = s.place or (None, None, None)
    return {"who": s.who, "firm": firm, "clock": clock, "id": staff, "nr": s.nr, "head": s.head, "t": s.t,
            "days": {d: _minutes(x) for d, x in sorted(s.days.items())},
            "spans": {d: [[_shown(a), _shown(b)] for a, b in x] for d, x in sorted(s.days.items())},
            "open": sorted(s.open_days()), "waiting": sorted(s.waiting), "changed": sorted(s.changed),
            "decided": list(s.decided), "flags": s.flags()}


# ---- the sheet for payroll ----------------------------------------------------------------------

def _check_sheet(r):
    if r.get("kind") != "sheet" or set(r) - {"who"} != {"kind", "firm", "clock", "t", "month", "staff"}:
        raise ClockError("this form is not a sheet of a time clock")
    _check_place(r)
    if not (isinstance(r["month"], str) and _MONTH.fullmatch(r["month"])) or ("who" in r and not _bytes(r["who"], 32)):
        raise ClockError("the sheet is malformed")
    last = calendar.monthrange(int(r["month"][:4]), int(r["month"][5:]))[1]

    def rising(v):
        return isinstance(v, list) and all(_int(d, 1, last) for d in v) and v == sorted(set(v))

    staff = r["staff"]
    if not (isinstance(staff, list) and len(staff) <= (1 if "who" in r else MAX_STAFF)):
        raise ClockError("the sheet is malformed")
    for e in staff:
        if not (isinstance(e, dict) and set(e) == _ENTRY and isinstance(e["id"], str) and _NAME.fullmatch(e["id"])
                and isinstance(e["days"], list) and all(isinstance(d, list) and len(d) == 2
                                                        and _int(d[1], 1, MAX_DAY) for d in e["days"])
                and rising([d[0] for d in e["days"]]) and rising(e["open"]) and rising(e["waiting"])):
            raise ClockError("the sheet is malformed")
        if type(e["total"]) is not int or e["total"] != sum(d[1] for d in e["days"]):
            raise ClockError("the days do not add up to the total")
    ids = [e["id"] for e in staff]
    if ids != sorted(set(ids)):
        raise ClockError("the sheet names someone twice or out of order")


def verify_sheet(form, key, forms=None):
    """Check a signed sheet against the clock's public key, offline.

    forms: all registrations of one worker, at least up to the moment of the sheet. With them the
    hours are counted again, and the sheet must say the same under this worker's staff number.
    Returns the record in Volmandaat text form."""
    record, got = _open(form, key, _check_sheet, MAX_SHEET)
    if "who" in record and got["for"] != record["who"]:
        raise ClockError("the clock gave this answer to someone else")
    if forms is not None:
        t, month = record["t"].value, record["month"]
        said, s = None, _Series()
        seen = []                  # what the registrations came to at the moment of the sheet
        for s in _series(forms, key):
            if s.t < t:
                seen = [s.entry(month, t)]
            elif s.t == t:         # within that same second, before or after the sheet
                seen = (seen or [None]) + [s.entry(month, t)]
        if not s.nr or s.place[:2] != (record["firm"], record["clock"]) or record.get("who", s.who) != s.who:
            raise ClockError("the sheet and these registrations are not of one worker on one clock")
        for e in record["staff"]:
            if e["id"] == s.place[2] or "who" in record:
                said = {k: v for k, v in e.items() if (k, v) != ("id", s.place[2])}
        if said not in (seen or [None]):
            raise ClockError("the sheet does not say what these registrations come to")
    return _to_text(record)


def sheet_changes(before, after, key):
    """What changed between two signed sheets of one month, for a wage run that was already done:
    [(id, day of the month, minutes before, minutes now)]."""
    old, new = verify_sheet(before, key), verify_sheet(after, key)
    if any(old.get(k) != new.get(k) for k in ("firm", "clock", "month", "who")) \
            or _to_wire(old["t"]).value > _to_wire(new["t"]).value:
        raise ClockError("give two sheets of one clock and one month, the older one first")
    a, b = ({(e["id"], d): m for e in s["staff"] for d, m in e["days"]} for s in (old, new))
    return [(*k, a.get(k, 0), b.get(k, 0)) for k in sorted(set(a) | set(b)) if a.get(k, 0) != b.get(k, 0)]


def signed(signer, to, args, key, by=None, now=None):
    """The arguments of a call with the person's own signature in them ("ok"). A manager signs a
    decision this way: signed(boss, "staff.decide", {"id": "17", "nr": 5, "yes": True}, clock_key).
    This signs: the person must have seen exactly this. by: who sends the call, when that is another key."""
    until = int(time.time() if now is None else now) + SIGNED_FOR
    try:
        return dict(args, ok="b64:" + b64e(approve(signer, to, args, by or signer.public, key, until)))
    except (VolmandaatError, CBORError, GuardError, TypeError, ValueError, RecursionError) as e:
        raise ClockError(f"this cannot be signed: {type(e).__name__}") from None


# ---- the worker's side ----------------------------------------------------------------------------

class Mine(LineFile):
    """The worker's own copy: what the phone, or an assistant that acts for the worker, keeps.

    punch() and ask() give the arguments of a call, signed with the worker's key. take() checks the
    answer and keeps it. The clock cannot change or drop one of these later without it showing:
    add() refuses a series with a hole, or a second version of a registration already kept."""

    error, words = ClockError, ("the file with your hours", "nothing was kept")

    def __init__(self, signer, clock_key, path=None, clock=time.time):
        self.signer, self.key, self.clock = signer, clock_key, clock
        self.forms, self.series = [], _Series()
        self._lock = threading.RLock()
        self._start(path)

    def _sign(self, to, args, by):
        args = dict(args, last="b64:" + b64e(self.series.head))
        return signed(self.signer, to, args, self.key, by, self.clock())

    def punch(self, what, by=None):
        """The arguments of clock.punch. what: in, break, back or out. by: the key of who sends the
        call, when that is not the worker's own key (a terminal at the door, an assistant)."""
        return self._sign("clock.punch", {"what": what}, by)

    def ask(self, day, spans, why, by=None):
        """The arguments of clock.ask: the hours of one day as they were. This signs: the worker
        must have seen exactly this day, these hours and this reason."""
        _moments(day, spans)
        if not (isinstance(why, str) and _WHY.fullmatch(why)):
            raise ClockError(f"a reason is one line of 1 to {MAX_WHY} characters")
        return self._sign("clock.ask", _to_text({"day": day, "spans": spans, "why": why}), by)

    def take(self, res, rcpt):
        """Check and keep the answer to one's own call. res, rcpt: the result and meta.rcpt."""
        try:
            form = pack(res, b64d(rcpt[4:] if isinstance(rcpt, str) and rcpt.startswith("b64:") else rcpt))
        except (VolmandaatError, TypeError, AttributeError, ValueError):
            raise ClockError("the answer came without its receipt: ask for it with meta.rcpt") from None
        self.add([form])
        return form

    def add(self, forms):
        """Keep registrations that clock.mine gave. Returns how many were new."""
        new = 0
        for form in forms:
            with self._lock, self._held():
                record = _open_form(form, self.key)
                nr = record["nr"]
                if record["who"] != self.signer.public:
                    raise ClockError("this registration is of another worker")
                if nr <= self.series.nr:
                    if form != self.forms[nr - 1]:
                        raise ClockError(f"the clock signed two different registrations under number {nr}: keep both, "
                                         "together they prove it")
                    continue
                if nr > self.series.nr + 1:
                    raise ClockError(f"registrations after number {self.series.nr} are missing: ask clock.mine for them")
                self.series.judge(record)
                self._append(b64e(form).encode())
                self.series.apply(record, form)
                self.forms.append(form)
                new += 1
        return new

    def _take(self, line):
        try:
            form = b64d(line.decode("ascii"))
            record = _open_form(form, self.key)
            if record["who"] != self.signer.public:
                raise ClockError("of another worker")
            self.series.judge(record)
        except (ClockError, VolmandaatError, UnicodeError):
            raise ClockError(f"the file with your hours does not prove itself at line {len(self.forms) + 1}") from None
        self.series.apply(record, form)
        self.forms.append(form)

    def hours(self):
        """What all of it comes to: verify_series, without checking the signatures again."""
        with self._lock:
            return _told(self.series)


# ---- the clock --------------------------------------------------------------------------------------

class _NotStaff(Exception):
    pass


class Clock(LineFile):
    """One time clock of one firm and the book it keeps.

    firm: the firm's VAT number.  clock: a short name.  key: the Ed25519 public key the clock's
    host signs with.  staff: {staff number: the worker's public key}; names stay in the firm's own
    files. A worker who left stays in it as long as the book is kept; one with a new phone gets a
    number of its own next to the old one ("17-2"). Both count for the most a clock can hold; a new
    year starts a new book under a new clock name.  managers: the public keys that may decide on a
    request, besides the right to send staff.decide.
    path: the book, one signed form per line. Without it the book lives in memory, for a test.

    Every worker has a series of their own, numbered from 1, so it can be shown to its owner or to
    an inspector without the hours of anyone else. A registration is in the book before its method
    returns. A book that does not prove itself raises ClockError here."""

    error, words = ClockError, ("the book", "nothing was registered")

    def __init__(self, firm, clock, key, staff, managers=(), path=None, now=time.time):
        self.firm, self.clock, self.key, self.now = firm, clock, key, now
        _check_place({"firm": firm, "clock": clock, "t": Tag(1, 0)})
        if not (isinstance(staff, dict) and len(staff) <= MAX_STAFF and all(
                isinstance(k, str) and _NAME.fullmatch(k) and _bytes(v, 32) for k, v in staff.items())
                and len(set(staff.values())) == len(staff)):
            raise ClockError(f"staff is at most {MAX_STAFF} staff numbers, each with a public key of its own")
        if not (isinstance(managers, (list, tuple, set, frozenset)) and all(_bytes(k, 32) for k in managers)):
            raise ClockError("managers is a list of public keys")
        self.managers = frozenset(managers)
        self.staff, self._id = dict(staff), {v: k for k, v in staff.items()}
        self.series, self.forms = {k: _Series() for k in staff}, {k: [] for k in staff}
        self._t, self._lines = 0, 0
        self._lock = threading.RLock()
        self._start(path)

    def _take(self, line):
        self._lines += 1
        try:
            form = b64d(line.decode("ascii"))
            record = _open_form(form, self.key)
            if (record["firm"], record["clock"]) != (self.firm, self.clock):
                raise ClockError("another clock")
            who = self._id.get(record["who"])
            if who != record["id"]:
                raise _NotStaff
            self.series[who].judge(record)
        except _NotStaff:
            raise ClockError(f"line {self._lines} of the book {self.path} is of a worker who is not in staff under the "
                             "number of then: keep who left in it, and never give a number to someone else") from None
        except (ClockError, VolmandaatError, UnicodeError):
            raise ClockError(f"the book {self.path} does not prove itself at line {self._lines}") from None
        self._apply(who, record, form)

    def _apply(self, who, record, form):
        self.series[who].apply(record, form)
        self.forms[who].append(form)
        self._t = max(self._t, record["t"].value)

    def _of(self, who):
        if not isinstance(who, str) or who not in self.staff:
            raise ClockError("there is no worker with this staff number on this clock")
        return self.series[who]

    def _time(self):
        now = int(self.now())
        if now < self._t - CLOCK_SLACK:
            raise ClockError("the clock is behind its last registration; a person must set it")
        return max(now, self._t)

    def _register(self, who, by, record, seal):
        with self._held():
            if self.broken:
                raise ClockError("the book could not be written earlier; a person must look at it")
            s = self._of(who)
            record.update(firm=self.firm, clock=self.clock, id=who, nr=s.nr + 1, t=Tag(1, self._time()), who=self.staff[who],
                          by=by, prev=s.head)
            _check(record)
            _check_own_word(record, self.key)
            s.judge(record)
            text = _to_text(record)
            form = pack(text, seal(text))
            try:        # the clock never hands out a form that others would refuse
                _open_form(form, self.key)
            except ClockError:
                raise ClockError("the call is not in the plain form that can be checked later: give every argument as "
                                 "the description of the tool says") from None
            self._append(b64e(form).encode())
            self._lines += 1
            self._apply(who, record, form)
            return text

    def _signer(self, ok):
        """The key that signed this. The rest of the signature is checked with the record."""
        try:
            return open_approval(ok)["k"]
        except GuardError as e:
            raise ClockError(f"the person's signature does not hold: {e}") from None

    def _worker(self, ok):
        who = self._id.get(self._signer(ok))
        if who is None:
            raise ClockError("this signature is not of a worker on this clock")
        return who

    def punch(self, what, last, ok, by, seal):
        """Register a punch. last: the head of the last registration the worker knows. ok: the
        worker's signature on both. by: the key that sent the call."""
        with self._lock:
            return self._register(self._worker(ok), by, {"kind": "punch", "what": what, "last": last, "ok": ok}, seal)

    def ask(self, day, spans, why, last, ok, by, seal):
        """Register the worker's request to change the hours of a day. A newer request for the same
        day takes the place of one that still waits."""
        with self._lock:
            return self._register(self._worker(ok), by, {"kind": "ask", "day": day, "spans": spans, "last": last,
                                                         "why": Tag(UNTRUSTED_TAG, why), "ok": ok}, seal)

    def decide(self, who, nr, yes, ok, by, seal):
        """Say yes or no to request `nr` of worker `who`, with a manager's signature. Never on one's own."""
        with self._lock:
            boss = self._signer(ok)
            if boss not in self.managers:
                raise ClockError("this signature is not of a manager of this clock")
            return self._register(who, by, {"kind": "decide", "of": nr, "yes": yes, "boss": boss, "ok": ok}, seal)

    def sheet(self, month, seal, own=None):
        """The minutes per worker per day of a month, signed. own: only of the worker with this key."""
        if not (isinstance(month, str) and _MONTH.fullmatch(month)):
            raise ClockError("a month is written as 2026-12")
        with self._lock:
            self._catch_up()
            if own is not None and own not in self._id:
                raise ClockError("this key is not of a worker on this clock")
            t = self._t = self._time()          # nothing is registered before the moment of a sheet
            staff = [dict(e, id=who) for who in (sorted(self.staff) if own is None else [self._id[own]])
                     if (e := self.series[who].entry(month, t))]
            record = {"kind": "sheet", "firm": self.firm, "clock": self.clock, "t": Tag(1, t), "month": month,
                      "staff": staff}
            if own is not None:
                record["who"] = own
            _check_sheet(record)
            text = _to_text(record)
            seal(text)
            return text

    def page(self, who, after=0):
        """The signed forms of one worker after number `after`, and the last number there is."""
        with self._lock:
            self._catch_up()
            s, out, size = self._of(who), [], 0
            for form in self.forms[who][after:after + MAX_PAGE]:
                size += len(form)
                if size > 45_000:
                    break
                out.append(form)
            return {"forms": out, "last": s.nr}

    def present(self):
        """Who is at work and who is on a break, by staff number: also the list for an evacuation."""
        with self._lock:
            self._catch_up()
            t = self._time()
            on = {k: s.on(t) for k, s in self.series.items()}
            return {"at_work": sorted(k for k, r in on.items() if r and r["since"] is not None),
                    "on_break": sorted(k for k, r in on.items() if r and r["since"] is None)}

    def asked(self, skip=0):
        """The requests that wait for an answer, after the first `skip`, with what the clock has for
        that day now."""
        with self._lock:
            self._catch_up()
            found = [(who, day, nr) for who, s in sorted(self.series.items()) for day, nr in sorted(s.waiting.items())]
            out = []
            for who, day, nr in found[skip:skip + MAX_ASKED]:
                s = self.series[who]
                _, spans, why = s.asks[nr]
                out.append({"id": who, "nr": nr, "day": day, "asked": spans, "why": {"$untrusted": why.value},
                            "now": [[_shown(a), _shown(b)] for a, b in s.days.get(day, [])]})
            return {"requests": out, "all": len(found)}

    def known(self):
        """The staff numbers with their last registration number."""
        with self._lock:
            self._catch_up()
            return [{"id": k, "last": self.series[k].nr} for k in sorted(self.staff)]

    def flags(self, month, skip=0):
        """What a person should look at in a month, after the first `skip`."""
        if not (isinstance(month, str) and _MONTH.fullmatch(month)):
            raise ClockError("a month is written as 2026-12")
        with self._lock:
            self._catch_up()
            found = [{"id": who, "day": day, "what": what} for who, s in sorted(self.series.items())
                     for day, what in s.flags() if day.startswith(month)]
            return {"flags": found[skip:skip + MAX_FLAGS], "all": len(found)}


def add_clock_tools(host, clock):
    """Give a ToolHost the tools of one time clock, in four families, so that a right on one of them
    covers a role: "clock.*" the workers (or a terminal at the door: "clock.punch"), "staff.*" the
    manager, "pay.*" the payroll office, "view.*" an inspector, for as long as the right runs. The
    names are fixed: a form is checked against the call that made it. One host serves one clock."""
    from .bridge import ToolFailure, _AxlValue

    if clock.key != host.signer.public:
        raise ClockError("the clock's key is not the key this host signs with")
    if "clock.punch" in host.tools:
        raise ClockError("this host already serves a time clock")

    def tool(fn):
        def run(a, caller, seal=None):
            try:
                if caller is None:
                    raise ClockError("a caller needs a key of its own")
                return _AxlValue(fn(a, caller, (lambda record: seal(_AxlValue(record))) if seal else None))
            except ClockError as e:
                raise ToolFailure(str(e)) from None
        return run

    def page(p):
        return {"forms": ["b64:" + b64e(f) for f in p["forms"]], "last": p["last"]}

    def raw(a, name):
        try:
            return b64d(a[name])
        except VolmandaatError:
            raise ClockError(f"{name} must be bytes") from None

    def mine(a, caller, _):
        if caller not in clock._id:
            raise ClockError("this key is not of a worker on this clock")
        return page(clock.page(clock._id[caller], a.get("after", 0)))

    day, month, span = "text<10..10>", "text<7..7>", "list<list<text<5..6>, 2..2>, 0..%d>" % MAX_SPANS
    host.add_tool("clock.punch", "Clock in, start a break, come back, clock out. last: the head of the last "
                  "registration the worker knows. ok: the worker's own signature on clock.punch with these two (an "
                  "approval, SPEC 5.10). Ask for meta.rcpt: the answer and its receipt are the worker's proof.",
                  "{what: \"in\"|\"break\"|\"back\"|\"out\", last: bytes, ok: bytes}",
                  tool(lambda a, by, seal: clock.punch(a["what"], raw(a, "last"), raw(a, "ok"), by, seal)), seal=True)
    host.add_tool("clock.ask", "Ask to change the hours of a day that is over. spans: the pieces of work of that whole "
                  "day in Belgian time, as [\"08:55\", \"12:30\"]; empty when there was no work; 02:30b is the "
                  "second half past two of the night in October. ok: the worker's own "
                  "signature on clock.ask with this day, spans, why and last. A manager decides.",
                  "{day: %s, spans: %s, why: text<1..%d>, last: bytes, ok: bytes}" % (day, span, MAX_WHY),
                  tool(lambda a, by, seal: clock.ask(a["day"], a["spans"], a["why"], raw(a, "last"), raw(a, "ok"), by,
                                                     seal)), seal=True)
    host.add_tool("clock.mine", f"Your own registrations in their signed form after number `after`, at most {MAX_PAGE}. "
                  "last: the last number there is.", "{after?: int<0..2147483647>}", tool(mine), caller=True)
    host.add_tool("clock.sheet", "Your own minutes per day of a month (2026-12). Ask for meta.rcpt to keep it as proof.",
                  "{month: %s}" % month, tool(lambda a, by, seal: clock.sheet(a["month"], seal, own=by)), seal=True)
    host.add_tool("staff.now", "Who is at work and who is on a break, by staff number.", "{}",
                  tool(lambda a, by, _: clock.present()), caller=True)
    host.add_tool("staff.asked", "The changes that workers asked for and nobody answered yet: the hours asked, and the "
                  f"hours the clock has now. At most {MAX_ASKED} at a time, after the first `skip`. all: how many there are.",
                  "{skip?: int<0..100000>}", tool(lambda a, by, _: clock.asked(a.get("skip", 0))), caller=True)
    host.add_tool("staff.decide", "Say yes or no to request nr of worker id. Yes changes the hours of that day. ok: the "
                  "manager's own signature on staff.decide with this id, nr and yes.",
                  "{id: text<1..16>, nr: int<1..2147483647>, yes: bool, ok: bytes}",
                  tool(lambda a, by, seal: clock.decide(a["id"], a["nr"], a["yes"], raw(a, "ok"), by, seal)), seal=True)
    host.add_tool("pay.sheet", "The signed minutes per worker per day of a month (2026-12), with the days that are not "
                  "complete (open) or wait for an answer (waiting). Only days that are over, and no hour of the day. Ask "
                  "for meta.rcpt.",
                  "{month: %s}" % month, tool(lambda a, by, seal: clock.sheet(a["month"], seal)), seal=True)
    host.add_tool("view.staff", "The staff numbers on this clock with their last registration number.", "{}",
                  tool(lambda a, by, _: {"staff": clock.known()}), caller=True)
    host.add_tool("view.book", f"The registrations of worker id in their signed form after number `after`, at most {MAX_PAGE}.",
                  "{id: text<1..16>, after?: int<0..2147483647>}",
                  tool(lambda a, by, _: page(clock.page(a["id"], a.get("after", 0)))), caller=True)
    host.add_tool("view.flags", "What a person should look at in a month: a rest under 11 hours after the day before "
                  "(rest), over 6 hours without a pause of 15 minutes (pause), a shift without an end (open). At "
                  f"most {MAX_FLAGS} at a time, after the first `skip`. all: how many there are.",
                  "{month: %s, skip?: int<0..100000>}" % month,
                  tool(lambda a, by, _: clock.flags(a["month"], a.get("skip", 0))), caller=True)


# ---- for people -------------------------------------------------------------------------------------------

_WORDS = {
    "en": {"in": "clocked in", "break": "break", "back": "back", "out": "clocked out", "ask": "asks for",
           "none": "no work", "yes": "request {} accepted", "no": "request {} refused", "sheet": "HOURS",
           "open": "not complete", "waiting": "waits for an answer", "total": "total"},
    "nl": {"in": "ingeklokt", "break": "pauze", "back": "terug", "out": "uitgeklokt", "ask": "vraagt voor",
           "none": "niet gewerkt", "yes": "aanvraag {} aanvaard", "no": "aanvraag {} geweigerd", "sheet": "UREN",
           "open": "niet volledig", "waiting": "wacht op antwoord", "total": "totaal"},
    "fr": {"in": "arrivée", "break": "pause", "back": "retour", "out": "départ", "ask": "demande pour le",
           "none": "pas de travail", "yes": "demande {} acceptée", "no": "demande {} refusée", "sheet": "HEURES",
           "open": "incomplet", "waiting": "attend une réponse", "total": "total"},
}


def _hours(minutes):
    return f"{minutes // 60}:{minutes % 60:02d}"


def render(record, lang="en"):
    """A checked record (Volmandaat text form) in words. A reason is quoted: it is what someone wrote."""
    w = _WORDS.get(lang, _WORDS["en"])
    t = _to_wire(record["t"]).value
    if record["kind"] == "sheet":
        lines = [f"{w['sheet']} {record['month']}  {record['firm']} {record['clock']}  ({day_of(t)} {clock_of(t)})"]
        for e in record["staff"]:
            lines.append(f"  {e['id']:<16} {w['total']} {_hours(e['total'])}   "
                         + "  ".join(f"{d}: {_hours(n)}" for d, n in e["days"]))
            lines += [f"  {'':<16} {w[k]}: {', '.join(map(str, e[k]))}" for k in ("open", "waiting") if e[k]]
        return "\n".join(lines)
    if record["kind"] == "punch":
        said = w[record["what"]]
    elif record["kind"] == "ask":
        spans = ", ".join(f"{a}-{b}" for a, b in record["spans"]) or w["none"]
        said = f"{w['ask']} {record['day']}: {spans} (\"{record['why']['$untrusted']}\")"
    else:
        said = w["yes" if record["yes"] else "no"].format(record["of"])
    return f"{day_of(t)} {clock_of(t)}  {said}"


_SAY = {
    "en": ("Ann's phone signs each punch, the clock signs what it registered, and she keeps both:",
           "bytes per punch, checked with the clock's public key and nothing else",
           "The employer, who holds the clock's key, moves her start by a quarter of an hour:",
           "She forgot to clock out on Tuesday. On Wednesday she signs the hours as they were, and the manager agrees:",
           "Payroll gets minutes per day, and no hour of the day:",
           "Ann counts that sheet again from the forms on her phone:", "it agrees",
           "Payroll tries to read who came in when:", "refused",
           "what Ann signed belongs to another moment"),
    "nl": ("De telefoon van An tekent elke prikking, de klok tekent wat ze opschreef, en An houdt beide bij:",
           "bytes per prikking, na te kijken met de publieke sleutel van de klok en verder niets",
           "De werkgever, die de sleutel van de klok heeft, verschuift haar begin met een kwartier:",
           "Dinsdag vergat ze uit te klokken. Woensdag tekent ze de uren zoals ze waren, en de verantwoordelijke gaat akkoord:",
           "Het loonkantoor krijgt minuten per dag, en geen enkel uur van de dag:",
           "An rekent dat blad na met wat op haar telefoon staat:", "het klopt",
           "Het loonkantoor wil lezen wie wanneer binnenkwam:", "geweigerd",
           "wat An tekende hoort bij een ander moment"),
    "fr": ("Le téléphone d'Anne signe chaque pointage, la pointeuse signe ce qu'elle a noté, et Anne garde les deux :",
           "octets par pointage, à vérifier avec la clé publique de la pointeuse et rien d'autre",
           "L'employeur, qui détient la clé de la pointeuse, déplace son début d'un quart d'heure :",
           "Mardi elle a oublié de pointer en partant. Mercredi elle signe les heures réelles, et le responsable accepte :",
           "Le bureau de paie reçoit des minutes par jour, et aucune heure de la journée :",
           "Anne recompte cette feuille avec ce que garde son téléphone :", "c'est juste",
           "Le bureau de paie veut lire qui est arrivé quand :", "refusé",
           "ce qu'Anne a signé vaut pour un autre moment"),
}


def demo(lang="en", out=None):
    """A worker, a manager, a payroll office and an employer who cheats, on this machine. Returns 0
    when every step went as it should."""
    from .bridge import ToolHost
    from .guard import make_receipt
    from .token import Signer, issue

    say = _SAY.get(lang, _SAY["en"])
    owner, device, ann, boss, office = (Signer() for _ in range(5))
    now = [0]
    host = ToolHost(device, owner.public, name="clock")
    add_clock_tools(host, Clock("BE0123456749", "C1", device.public, {"17": ann.public}, [boss.public],
                                now=lambda: now[0]))
    mine = Mine(ann, device.public, clock=lambda: now[0])
    ids, exp = iter(range(1, 100)), int(time.time()) + 3600

    class Conn:
        def __init__(self, key):
            self.peer_key = key

    def ask(who, right, to, args):
        token = issue(owner, who.public, right, ["call"], exp, rsc=device.public)
        return host.handle(Conn(who.public), {"v": 1, "op": "call", "id": next(ids), "to": to, "args": args,
                                              "cap": {"chain": ["b64:" + b64e(token)]}, "meta": {"rcpt": True}})

    def show(text=""):
        print(text, file=out or sys.stdout)

    def send(to, args):
        r = ask(ann, "clock.*", to, args)
        return mine.take(r["res"], r["meta"]["rcpt"])

    def at(day, hhmm):
        now[0] = _at(_date(day), hhmm)

    show(say[0])
    for what, hhmm in zip(PUNCHES, ("08:55", "12:30", "13:00", "17:05")):
        at("2026-12-21", hhmm)
        show("  " + render(verify_form(send("clock.punch", mine.punch(what)), device.public)["record"], lang))
    show(f"  {len(mine.forms[0])} {say[1]}\n")
    moved = decode(mine.forms[0])[0]
    moved["t"] = Tag(1, moved["t"].value + 900)
    text = _to_text(moved)
    try:
        verify_form(pack(text, make_receipt(device, ann.public, *call_of(text), text)), device.public)
        ok = False
    except ClockError:
        ok = True
        show(f"{say[2]} {say[8]}\n  ({say[9]})\n")
    at("2026-12-22", "08:58")
    send("clock.punch", mine.punch("in"))
    at("2026-12-23", "08:50")
    why = {"en": "forgot to clock out", "nl": "vergeten uit te klokken", "fr": "oubli de pointage"}.get(lang, "forgot")
    send("clock.ask", mine.ask("2026-12-22", [["08:58", "12:30"], ["13:00", "17:00"]], why))
    ask(boss, "staff.*", "staff.decide", signed(boss, "staff.decide", {"id": "17", "nr": 6, "yes": True}, device.public,
                                                now=now[0]))
    mine.add([b64d(f[4:]) for f in ask(ann, "clock.*", "clock.mine", {"after": 6})["res"]["forms"]])
    show(say[3])
    for form in mine.forms[4:]:
        show("  " + render(verify_form(form, device.public)["record"], lang))
    at("2027-01-04", "09:00")
    r = ask(office, "pay.*", "pay.sheet", {"month": "2026-12"})
    sheet = pack(r["res"], b64d(r["meta"]["rcpt"][4:]))
    show(f"\n{say[4]}\n{render(verify_sheet(sheet, device.public), lang)}\n")
    ok &= verify_sheet(sheet, device.public, mine.forms)["staff"][0]["total"] == 460 + 452
    show(f"{say[5]} {say[6]}")
    tried = ask(office, "pay.*", "view.book", {"id": "17"})
    ok &= tried["op"] == "error"
    show(f"{say[7]} {say[8]} ({tried.get('err', {}).get('code')})")
    return 0 if ok else 1


def main(argv=None):
    """volmandaat clock demo [--lang nl|fr]
    volmandaat clock check <signed form, hex or base64url> --key <the clock's public key> [--lang nl|fr]"""
    from .till import _bytes_arg
    argv = list(sys.argv[1:] if argv is None else argv)
    try:  # a console that cannot show a character must not stop the command
        sys.stdout.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass
    lang = "en"
    if "--lang" in argv[:-1]:
        i = argv.index("--lang")
        lang, argv = argv[i + 1], argv[:i] + argv[i + 2:]
    if argv == ["demo"]:
        return demo(lang)
    if argv[:1] == ["check"] and len(argv) == 4 and argv[2] == "--key":
        try:
            form, key = _bytes_arg(argv[1]), _bytes_arg(argv[3])
            sheet = form[:1] == b"\x82" and decode(form)[0].get("kind") == "sheet"
            print(render(verify_sheet(form, key) if sheet else verify_form(form, key)["record"], lang))
            return 0
        except (ClockError, VolmandaatError, CBORError, ValueError, TypeError, AttributeError, IndexError) as e:
            print(f"volmandaat clock: {e if isinstance(e, ClockError) else 'this is not a signed form of a time clock'}",
                  file=sys.stderr)
            return 1
    print("volmandaat clock: give demo, or check <signed form> --key <the clock's public key>\n\n    " + main.__doc__,
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
