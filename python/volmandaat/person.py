"""The person as a party: a screen on which someone reads a question and decides.

A device can refuse to act until a person has signed the exact call (SPEC §5.10). This is the
other half: where that person gets the question, reads it, and answers (SPEC §7.2).

    python -m volmandaat person demo --lang nl            try it: an assistant, a bank stand-in, you
    python -m volmandaat person run --config person.json  your own screen
    python -m volmandaat person allow --config person.json --assistant Claude --questions 40 --days 7

The person is a party like any other: a Volmandaat host whose key is the key that signs approvals. An
assistant needs a right to ask, and the budget of that right is the number of questions it may
put to this person. It calls person.ask with the call it wants to make and collects the answer
with person.answer: yes (with the signed approval), no, or "changed" (another value, signed).

What the screen does for the reader:
  - it takes the name of the call from what it shows, never from what the assistant says it is;
  - the assistant's reason is shown as outside text, below the facts;
  - a value this person never approved before is marked, and so is a higher amount than ever;
  - a new account number is shown without its last four characters: the person types them from
    a source of their own. Copying the assistant's number is then not enough;
  - what does not fit on a screen cannot be signed; silence is never a yes;
  - one button stops an assistant and withdraws the rights this person gave it.

What it does not do: it cannot protect a computer that an attacker already controls. Whoever can
read the key file can sign. Keep the screen where the assistant itself has no access.

Standard library plus `cryptography`. Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import argparse
import json
import os
import re
import secrets
import statistics
import sys
import threading
import time
import unicodedata

from . import message as m
from .bridge import AuditLog, OutcomeUnknown, ToolFailure, ToolHost, _AxlValue
from .cbor import Tag
from .desk import LocalPage, _html
from .explain import INVISIBLE
from .guard import GuardError, act_hash, approve, revoke, revoke_args, verify_receipt
from .token import Signer, TokenError, decode, issue, token_hash

ASK, ANSWER = "person.ask", "person.answer"
APPROVE_FOR = 600      # seconds an approval stays usable after the person said yes
CLOCK_MARGIN = 60      # seconds the clock of a device may run ahead of the one here
MIN_LOOK = 1.0         # seconds a question must have been on the screen before a yes counts
MAX_ROWS, MAX_TEXT = 40, 2000          # more than this is not read by anyone, so it cannot be signed
MAX_OPEN, MAX_OPEN_EACH = 32, 8        # open questions in all, and from one assistant
MAX_KEPT_EACH = 64     # answered questions kept for one assistant to collect
KEEP = 24 * 3600       # seconds an answer can be collected
MAX_KNOWN = 20000      # approved values remembered
MAX_JOURNAL = 4000     # entries kept in memory for the report of the day
TRIES = 3              # wrong retypes before only "no" is left
RETYPE = ("iban", "account")
NUMBER = frozenset(("id", "number", "nr", "no", "value"))  # account.number, creditor_account.id


class PersonError(ValueError):
    """Something the person at the screen asked for that cannot be done. code names the text shown."""

    def __init__(self, code, text=None):
        super().__init__(text or code)
        self.code = code


# ---- what a person reads ------------------------------------------------------------------------

def _code(c):
    return f"\\u{ord(c):04x}" if ord(c) < 0x10000 else f"\\U{ord(c):08x}"


def shown(s):
    """Text as it can be shown safely: every character that hides, reorders, strikes through or
    fakes a space is written out as its code, and so is every accent after the second on one letter:
    a pile of them is drawn over the lines above and below."""
    out, pile = [], 0
    for c in s:
        kind = unicodedata.category(c)
        pile = pile + 1 if kind == "Mn" else 0
        fine = c.isprintable() and not INVISIBLE.match(c) and unicodedata.combining(c) != 1 and kind != "Me" and pile <= 2
        out.append(c if fine else _code(c))
    return "".join(out)


def _compact(s):
    return "".join(c for c in str(s) if c.isalnum()).upper()


def _mixed(s):
    """Does one word mix letters of two alphabets (a Cyrillic letter in a Latin name)?"""
    for word in re.split(r"[\W\d_]+", s):
        kinds = {unicodedata.name(c, "?").split()[0] for c in word}
        if len(kinds & {"LATIN", "CYRILLIC", "GREEK", "ARMENIAN", "CHEROKEE", "FULLWIDTH"}) > 1:
            return True
    return False


def _front(text):
    """The part of a new account number that is shown: all but the last four letters or digits."""
    if _is_iban(text):
        return _compact(text)[:-4]
    n, at = 0, len(text)
    while at and n < 4:
        at -= 1
        n += text[at].isalnum()
    return text[:at]


def _is_iban(s):
    c = _compact(s)
    return bool(re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", c, re.ASCII)) and \
        int("".join(str(int(x, 36)) for x in c[4:] + c[:4])) % 97 == 1


def _words(name):
    """The words of an argument name: creditorIban, creditor_iban and ibans all hold "iban"."""
    words = {w.lower() for w in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", str(name))}
    return words | {w[:-1] for w in words if w.endswith("s")}


def _path(path):
    """a.b.0 for a path. A key that could pass for a path itself is quoted."""
    return ".".join(str(p) if isinstance(p, int) or re.fullmatch(r"[^\W\d][\w~-]*", p) and shown(p) == p
                    else json.dumps(shown(p), ensure_ascii=False) for p in path)


def _leaves(v, path=()):
    """(path, value) of every leaf of a value in wire form, in the order it is hashed and sent."""
    if isinstance(v, dict) and v:
        for k in v:
            yield from _leaves(v[k], path + (k,))
    elif isinstance(v, list) and v:
        for i, x in enumerate(v):
            yield from _leaves(x, path + (i,))
    else:
        yield path, v


def _kind(v):
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "num"
    if isinstance(v, str) or (isinstance(v, Tag) and v.tag != 1):
        return "text"
    return "time" if isinstance(v, Tag) else "bytes" if isinstance(v, bytes) else "other"


def _say(v):
    """One leaf as text. Nothing is cut off."""
    kind = _kind(v)
    if kind == "text":
        return shown(v.value if isinstance(v, Tag) else v)
    if kind == "time":
        return m._to_text(v).split(":", 1)[1]
    if kind == "bytes":  # with its prefix: bytes can spell an account number and are not one
        return m._to_text(v)
    return json.dumps(v)


def _number(text):
    """A number as a person types it, with a point or a comma. "1.000" is refused: it is one
    thousand for one reader and one for another."""
    s = text.strip().replace("\u00a0", "").replace(" ", "")
    if not re.fullmatch(r"-?\d{1,15}([.,]\d{1,9})?", s, re.ASCII) or re.fullmatch(r"-?[1-9]\d{0,2}[.,]\d{3}", s):
        raise PersonError("bad_number")
    whole, _, part = s.replace(",", ".").partition(".")
    return int(whole) if not part.strip("0") else float(f"{whole}.{part}")


class Question:
    """One call that waits for this person's decision."""

    def __init__(self, asker, rsc, to, wire, why, until, now):
        self.id = "q" + secrets.token_hex(12)
        self.asker, self.rsc, self.to, self.why = asker, rsc, to, why
        self.args = m._to_text(wire)
        self.act = act_hash(to, self.args)
        self.rows = [(path, v) for path, v in _leaves(wire) if path or v != {}]
        self.wire, self.until, self.asked = wire, until, now
        self.state, self.reply, self.done_at = "open", None, None
        self.seen_at = None          # since when it is on the screen, whole and in this place
        self.first_seen = None       # when it was first on the screen, for the report
        self.collected = False       # did the asker get the answer?
        self.retype = {}             # row number -> the characters that must be typed
        self.typed = set()           # rows the person typed: what they typed may be shown to them
        self.tries = 0

    @property
    def locked(self):
        return self.tries >= TRIES


class _Host(ToolHost):
    """The host of the two tools. A right to ask is personal: passed on to another key it would make a
    new assistant that a no, the number of open questions and Stop do not know."""

    def _verify(self, conn, chain, op, name, args=None):
        leaf = super()._verify(conn, chain, op, name, args)
        if len(chain) > 1:
            raise TokenError("a right to ask this person cannot be passed on: ask them for one of your own")
        return leaf


class Screen:
    """The questions for one person, and what this person decided.

    signer:     the person's key: it signs approvals, answers and withdrawals.
    devices:    {device key: name}. A question about a device that is not listed is refused.
    assistants: {key: name}, for reading only; who may ask is decided by the rights.
    retype:     names of arguments of which a new value must be typed again.
    phrases:    {tool: sentence with {argument}}, written by this person or their office.
    rights:     [(assistant key, device key, chain, request)]: rights the stop button withdraws;
                request(msg) delivers one message to that device and returns the reply.
    folder:     where the log of decisions and the used budgets are kept. Without it: in memory.
    """

    def __init__(self, signer, devices, assistants=None, retype=RETYPE, phrases=None, rights=(), folder=None,
                 clock=time.time, min_look=MIN_LOOK):
        self.signer, self.devices, self.assistants = signer, dict(devices), dict(assistants or {})
        self.retype, self.phrases, self.rights = frozenset(retype), dict(phrases or {}), list(rights)
        self.clock, self.min_look = clock, min_look
        self.questions, self.stopped = {}, {}
        self._doomed, self._gone = set(), set()  # rights to withdraw, and those the device has withdrawn
        self._known, self._top, self._said = {}, {}, {}
        self._cond = threading.Condition(threading.RLock())
        self._journal, self._log = [], None
        if folder:
            os.makedirs(folder, mode=0o700, exist_ok=True)
            path = os.path.join(folder, "decisions.jsonl")
            self._log = AuditLog(path)  # raises when the file was tampered with
            if os.path.exists(path):
                try:
                    os.chmod(path, 0o600)  # names, accounts and amounts are for this person only
                except OSError:
                    pass
                with open(path, encoding="utf-8") as f:
                    for line in f:
                        self._learn(json.loads(line))
        self.host = _Host(signer, signer.public, name="person", state=folder)
        self.host.add_tool(ASK, "Ask this person to approve one exact call on a device. Answers at once with an id; "
                                "collect the decision with person.answer. Ask once: a repeated question is the same one.",
                           "{to: text<1..128>, args: {...}, rsc: bytes, why?: text<0..500>, open?: int<30..86400>}",
                           self._ask, caller=True, raw=True)
        self.host.add_tool(ANSWER, "The decision on a question: open, yes, no, changed or expired. wait: seconds to wait "
                                   "for it. After changed, send the call in to and args, not the one you asked for.",
                           "{id: text<1..64>, wait?: int<0..25>}", self._answer, caller=True)

    # ---- memory and log ---------------------------------------------------------------------

    def _record(self, **entry):
        entry = {k: v for k, v in entry.items() if v is not None}
        if self._log is not None:
            if self._log.broken:
                raise PersonError("log")
            try:
                self._log.record(**entry)
            except Exception:
                raise PersonError("log") from None
        self._learn(dict(entry, t=int(self.clock())))

    def _learn(self, e):
        """Take in one entry of the log: what was approved before, who was stopped."""
        self._journal.append(e)
        del self._journal[:-MAX_JOURNAL]
        event, who = e.get("event"), e.get("who")
        if event == "stop":
            self.stopped[who] = e["t"]
            self._doomed.update(e.get("rights", ()))
        elif event == "resume":
            self.stopped.pop(who, None)
        elif event in ("yes", "changed"):
            place = (e["device"], e["to"])
            self._said[(e["device"], e["act"])] = e["t"]
            for path, v in _leaves(m._to_wire(e["args"])):
                name = place + (tuple("*" if isinstance(p, int) else p for p in path),)
                if _kind(v) != "num" or self._careful(path, v):
                    self._known[name + self._known_as(v)] = True
                else:
                    self._top[name] = max(v, self._top.get(name, v))
            for table in (self._known, self._top, self._said):
                while len(table) > MAX_KNOWN:
                    table.pop(next(iter(table)))

    def _careful(self, path, v):
        """Is this an account number: by the name of the argument, or because it is an IBAN?"""
        kind, text = _kind(v), _say(v)
        if kind not in ("text", "num", "bytes") or not _compact(text):
            return False
        *above, name = [_words(p) for p in path if isinstance(p, str)] or [set()]
        if name & self.retype or _is_iban(text.removeprefix("b64:") if kind == "bytes" else text):
            return True
        # account.number and creditor_account.id, but not account.holder or account.balance
        if kind == "text" and any(w & {"iban", "ibans"} for w in above) and any(c.isdigit() for c in text):
            return True
        return any(w & self.retype for w in above) and (
            bool(name & NUMBER) or kind != "num" and re.fullmatch(r"[\d\W_]*", text) is not None
            and sum(c.isdigit() for c in text) >= 6)

    @staticmethod
    def _known_as(v):
        """How an approved value is remembered. Only an IBAN is the same with other spaces or case."""
        return _kind(v), _compact(_say(v)) if _is_iban(_say(v)) else _say(v)

    def _new(self, device, to, path, v):
        name = (device, to, tuple("*" if isinstance(p, int) else p for p in path))
        return name + self._known_as(v) not in self._known

    def _marks(self, q, path, v):
        name = (m.b64e(q.rsc), q.to, tuple("*" if isinstance(p, int) else p for p in path))
        kind, marks = _kind(v), []
        if (kind != "num" or self._careful(path, v)) and self._new(name[0], q.to, path, v):
            marks.append("new")
        if kind == "text":
            raw = v.value if isinstance(v, Tag) else v
            if isinstance(v, Tag):
                marks.append("outside")
            if shown(raw) != raw:
                marks.append("hidden")
            if raw != raw.strip() or "  " in raw:
                marks.append("spaces")
            if _mixed(raw):
                marks.append("mixed")
        elif kind == "num" and not self._careful(path, v) and (name not in self._top or v > self._top[name]):
            marks.append("higher" if name in self._top else "first")
        if "mixed" not in marks and any(isinstance(p, str) and _mixed(p) for p in path):
            marks.append("mixed")
        return marks

    # ---- the two tools ----------------------------------------------------------------------

    def _ask(self, a, caller):
        try:
            rsc, why = m.b64d(a["rsc"][4:]) if a["rsc"].startswith("b64:") else b"", a.get("why", "")
            why = why["$untrusted"] if isinstance(why, dict) else m._to_wire(why)
            to, wire = m._to_wire(a["to"]), m._to_wire(a["args"])
            if not isinstance(to, str) or not isinstance(why, str) or not isinstance(wire, dict):
                raise ToolFailure("to and why are text, args is a map")
            if to.startswith("axl."):
                raise ToolFailure("a person signs one call of a tool, not a plan: ask for the step itself")
            if shown(to) != to:
                raise ToolFailure("the name of the tool holds characters that cannot be shown")
            now = self.clock()
            q = Question(caller, rsc, to, wire, why, now + a.get("open", 3600), now)
        except (m.VolmandaatError, KeyError, TypeError) as e:
            raise ToolFailure(f"this is not a call: {e}") from None
        if rsc not in self.devices:
            raise ToolFailure("this person does not know that device")
        if len(q.rows) > MAX_ROWS or any(len(_say(v)) > MAX_TEXT for _, v in q.rows) \
                or any(len("".join(map(str, p))) > 200 for p, _ in q.rows):
            raise ToolFailure(f"too much to read: at most {MAX_ROWS} values of {MAX_TEXT} characters")
        who = m.b64e(caller)
        with self._cond:
            self._sweep()
            if who in self.stopped:
                raise ToolFailure("this person has stopped your questions")
            for old in self.questions.values():
                # the same call is the same question: while it is open, while its yes can still be used,
                # and after a no for as long as the question would have stayed open
                if (old.asker, old.rsc, old.act) == (caller, rsc, q.act) and (
                        old.state == "open" or (old.state == "no" and now < old.until)
                        or (old.reply and now < old.reply.get("exp", 0))):
                    return self._ack(old)
            mine = [x for x in self.questions.values() if x.asker == caller]
            if sum(x.state == "open" for x in mine) >= MAX_OPEN_EACH:
                raise ToolFailure(f"at most {MAX_OPEN_EACH} questions wait at the same time")
            if sum(x.state == "open" for x in self.questions.values()) >= MAX_OPEN:
                raise ToolFailure("this person has too many open questions")
            for i, (path, v) in enumerate(q.rows):
                if self._careful(path, v) and self._new(m.b64e(rsc), to, path, v):
                    q.retype[i] = _compact(_say(v))[-4:]
            try:
                self._record(event="asked", id=q.id, who=who, device=m.b64e(rsc), to=to, args=q.args, act=q.act.hex())
            except PersonError:
                raise ToolFailure("the log of decisions cannot be written; nothing is asked") from None
            done = [x for x in mine if x.state != "open"]
            for x in done[:max(0, len(done) - MAX_KEPT_EACH + 1)]:
                del self.questions[x.id]
            self.questions[q.id] = q
            return self._ack(q)

    @staticmethod
    def _ack(q):
        return _AxlValue({"id": q.id, "act": "b64:" + m.b64e(q.act), "until": int(q.until)})

    def _answer(self, a, caller):
        end = time.monotonic() + a.get("wait", 0)
        with self._cond:
            while True:
                self._sweep()
                q = self.questions.get(a["id"])
                if q is None or q.asker != caller:
                    raise ToolFailure("no such question; ask again")
                left = end - time.monotonic()
                if q.state != "open" or left <= 0:
                    break
                self._cond.wait(min(left, 1.0))
            q.collected = q.collected or q.state != "open"
            head = {"id": q.id, "act": "b64:" + m.b64e(q.act), "rsc": "b64:" + m.b64e(q.rsc), "state": q.state}
            return _AxlValue({**head, **(q.reply or {})})

    def _sweep(self):
        now = self.clock()
        for q in list(self.questions.values()):
            if q.state == "open" and now >= q.until:
                self._close(q, "expired", {})
            elif q.state != "open" and now - q.done_at > KEEP:
                del self.questions[q.id]

    def _close(self, q, state, reply, force=False, **more):
        """Write the decision down, then make it known. Without the log there is no decision."""
        entry = {"event": state, "id": q.id, "who": m.b64e(q.asker), "device": m.b64e(q.rsc), "to": q.to,
                 "args": q.args, "act": q.act.hex(), **more}
        if q.first_seen is not None:
            entry["secs"] = round(self.clock() - q.first_seen, 1)
        try:
            self._record(**entry)
        except PersonError:
            if state != "expired" and not force:  # what runs nothing is closed anyway
                raise
        q.state, q.reply, q.done_at = state, reply, self.clock()
        self._look_again(q)
        self._cond.notify_all()

    def _look_again(self, but):
        """The page moved or shows more than before: a click that was meant for one question can now
        land on another, so every other question has to be on the screen for a moment first."""
        for q in self.questions.values():
            if q is not but:
                q.seen_at = None

    # ---- what the person does ---------------------------------------------------------------

    def _open(self, qid):
        self._sweep()
        q = self.questions.get(qid)
        if q is None or q.state != "open":
            raise PersonError("gone")
        return q

    def check(self, qid, row, typed):
        """The person typed the hidden end of a new value (or the whole value) from their own source."""
        with self._cond:
            q = self._open(qid)
            if q.locked:
                raise PersonError("locked")
            tail = q.retype.get(row)
            if tail is None:
                return True
            if _compact(typed) not in (tail, _compact(_say(q.rows[row][1]))):
                q.tries += 1
                raise PersonError("locked" if q.locked else "differs")
            del q.retype[row]
            q.typed.add(row)
            q.seen_at = self.clock()  # now all of it can be read for the first time
            self._look_again(q)
            return True

    def yes(self, qid, edits=None):
        """Sign the call as shown, or with other values: edits = {row number: text}."""
        with self._cond:
            q = self._open(qid)
            if q.locked:
                raise PersonError("locked")
            if q.retype or self.view(q)["veiled"]:  # nothing is signed while a part of it is hidden
                raise PersonError("retype")
            if q.seen_at is None or self.clock() - q.seen_at < self.min_look:
                raise PersonError("too_quick")
            wire = q.wire
            for row, text in (edits or {}).items():
                if type(row) is not int or not 0 <= row < len(q.rows) or not isinstance(text, str):
                    raise PersonError("bad_edit")
                path, old = q.rows[row]
                if text == _say(old):  # opened and left as it was: also text from outside stays that
                    continue
                wire = _with(wire, path, _typed(old, text))
            args = m._to_text(wire)
            act = act_hash(q.to, args)
            exp = int(self.clock()) + APPROVE_FOR
            apr = "b64:" + m.b64e(approve(self.signer, q.to, args, q.asker, q.rsc, exp))
            if act == q.act:
                self._close(q, "yes", {"apr": apr, "exp": exp})
            else:
                self._close(q, "changed", {"apr": apr, "exp": exp, "to": m._to_text(q.to), "args": args},
                            args=args, act=act.hex(), was=q.args)
            return q.state

    def no(self, qid, note=""):
        with self._cond:
            q = self._open(qid)
            note = note.strip()[:500] if isinstance(note, str) else ""
            self._close(q, "no", {"note": m._to_text(note)} if note else {}, note=note or None)
            return "no"

    def stop(self, who):
        """Refuse every open and later question of this assistant and withdraw the rights this
        person gave it. A withdrawal cannot be taken back; it is delivered until every device has it.
        A yes that was given before is not handed out any more. This works without the log too: then
        PersonError("stop_log") says afterwards that a restart will forget it."""
        with self._cond:
            if who not in self._who():
                raise PersonError("gone")
            entry = {"event": "stop", "who": who, "rights": [token_hash(c[-1]).hex() for a, _, c, _ in self.rights
                                                             if m.b64e(a) == who]}
            logged = True
            try:
                self._record(**entry)
            except PersonError:
                logged = False
                self._learn(dict(entry, t=int(self.clock())))
            for q in list(self.questions.values()):
                if m.b64e(q.asker) != who or q.state not in ("open", "yes", "changed"):
                    continue
                if q.collected:  # the approval is out: only the withdrawal on the device stops it
                    q.state, q.reply = "no", {}
                else:
                    self._close(q, "no", {}, force=True)
        missing = self.deliver()
        if not logged:
            raise PersonError("stop_log")
        return missing

    def resume(self, who):
        """Take questions of this assistant again. Rights that were withdrawn stay withdrawn."""
        with self._cond:
            if who not in self.stopped:
                raise PersonError("gone")
            self._record(event="resume", who=who)

    def deliver(self):
        """Bring the withdrawals to the devices that do not have them yet, also after a restart.
        Returns the number that could not be delivered."""
        missing = 0
        for _, _, chain, request in self.rights:
            h = token_hash(chain[-1]).hex()
            if h not in self._doomed or h in self._gone:
                continue
            try:
                r = request({"v": 1, "op": "call", "id": 0, "to": "axl.revoke",
                             "args": revoke_args(revoke(self.signer, chain[-1]), chain)})
            except Exception:  # not reachable now: tried again later
                r = {"op": "error"}
            if r["op"] == "result":
                self._gone.add(h)
            else:
                missing += 1
        return missing

    # ---- what the page gets -----------------------------------------------------------------

    def _who(self):
        out = {m.b64e(k): n for k, n in self.assistants.items()}
        for k in [q.asker for q in self.questions.values()] + [r[0] for r in self.rights]:
            out.setdefault(m.b64e(k), None)
        for w in self.stopped:
            out.setdefault(w, None)
        return out

    def _tails(self, q=None):
        """The characters that stay hidden: all of q's own, and those of every other open question that
        are long enough to say something. One digit would hide half of every card."""
        return {t for x in self.questions.values() if x.state == "open" for t in x.retype.values() if x is q or len(t) >= 4}

    def view(self, q):
        """One question as the page shows it: only text, nothing left out without saying so."""
        rows, own = [], list(q.retype.values())
        # hidden in any open question: one question must not show what another asks the person to look up
        tails, gone = self._tails(q), []

        def veil(s):
            if any(t in _compact(s) for t in tails):
                gone.append(s)
                return None
            return s

        for i, (path, v) in enumerate(q.rows):
            kind, text = _kind(v), _say(v)
            row = {"row": i, "name": _path(path), "kind": kind, "marks": self._marks(q, path, v),
                   "edit": kind in ("text", "num", "bool") and not own}
            if i in q.retype:
                row["retype"] = len(q.retype[i])
                row["text"] = veil(_front(text)) or ""
            elif i in q.typed:
                row["text"], row["name"] = text, veil(row["name"]) or f"#{i + 1}"
            else:
                row["text"], row["name"] = veil(text), veil(row["name"]) or f"#{i + 1}"
            rows.append(row)
        by_name = {r["name"]: r["text"].replace("«", _code("«")).replace("»", _code("»")) + "·" * r.get("retype", 0)
                   if r["text"] is not None else "…" for r in rows}
        # the sentence in pieces, every second one a value: a value can then not run into its neighbours
        phrase = re.split(r"\{([^{}]+)\}", self.phrases.get(q.to, ""))
        phrase = [by_name.get(p, "?") if i % 2 else p for i, p in enumerate(phrase)] if q.to in self.phrases else None
        who, why, to = m.b64e(q.asker), veil(shown(q.why)), veil(q.to)
        before = self._said.get((m.b64e(q.rsc), q.act.hex()))
        return {"id": q.id, "who": self._who().get(who) or who[:8] + "…", "known": self._who().get(who) is not None,
                "device": self.devices[q.rsc], "to": to, "phrase": phrase, "rows": rows, "veiled": bool(own or gone),
                "why": None if own else why, "has_why": bool(q.why), "locked": q.locked,
                "left": max(0, int(q.until - self.clock())), "before": before}

    def state(self):
        """Everything the page shows. Reading it is what starts the clock of MIN_LOOK."""
        with self._cond:
            self._sweep()
            now, out = self.clock(), []
            for q in self.questions.values():
                if q.state == "open":
                    if q.seen_at is None:
                        q.seen_at = now
                    q.first_seen = q.first_seen or now
                    out.append(self.view(q))
            rights = {}
            for asker, rsc, chain, _ in self.rights:
                h = token_hash(chain[-1]).hex()
                rights.setdefault(m.b64e(asker), []).append({
                    "device": self.devices.get(rsc, "?"),
                    "state": "withdrawn" if h in self._gone else "pending" if h in self._doomed else "gave"})
            people = [{"key": w, "name": n or w[:8] + "…", "stopped": w in self.stopped, "rights": rights.get(w, [])}
                      for w, n in self._who().items()]
            return {"questions": out, "assistants": people, "report": self.report()}

    def report(self, since=None):
        """What was asked and decided since a time (default: midnight), and how fast."""
        now = self.clock()
        if since is None:
            since = time.mktime(time.localtime(now)[:3] + (0, 0, 0, 0, 0, -1))
        day = [e for e in self._journal if e.get("t", 0) >= since]
        count = {k: sum(e.get("event") == k for e in day) for k in ("asked", "yes", "changed", "no", "expired")}
        secs = [e["secs"] for e in day if e.get("event") == "yes" and "secs" in e]
        names = self._who()
        tails = self._tails()
        veil = lambda s: "\u2026" if s and any(t in _compact(s) for t in tails) else s  # noqa: E731
        lines = [{"t": e["t"], "event": e["event"], "who": names.get(e["who"]) or e["who"][:8] + "…",
                  "device": self.devices.get(m.b64d(e["device"]), "?") if "device" in e else None, "to": veil(e.get("to")),
                  "args": ", ".join(veil(f"{_path(path)} = {self._told(e, path, v)}")
                                    for path, v in _leaves(m._to_wire(e.get("args", {}))) if path)}
                 for e in day if e.get("event") not in ("asked", None)][-100:]
        return {**count, "median": statistics.median(secs) if secs else None, "lines": lines[::-1]}

    def _told(self, e, path, v):
        """A value in the report. An account number that was never approved keeps its end hidden:
        otherwise this list would be the place to copy it from."""
        if self._careful(path, v) and self._new(e["device"], e["to"], path, v):
            return _front(_say(v)) + "\u00b7\u00b7\u00b7\u00b7"
        return _say(v)


def _typed(old, text):
    """The value a person typed in the place of old: it keeps its kind."""
    kind = _kind(old)
    if kind == "num":
        return _number(text)
    if kind == "bool":
        if text not in ("true", "false"):
            raise PersonError("bad_edit")
        return text == "true"
    if kind != "text" or len(text) > MAX_TEXT or shown(text) != text:
        raise PersonError("bad_edit")
    return text  # typed by the person: no longer text from outside


def _with(v, path, new):
    if not path:
        return new
    out = dict(v) if isinstance(v, dict) else list(v)
    out[path[0]] = _with(v[path[0]], path[1:], new)
    return out


# ---- the side that asks ---------------------------------------------------------------------------

class Asker:
    """How an assistant's own software puts a question to a person and gets the answer checked.

    peer: an volmandaat.bridge.Peer on the person's screen, with the rights to person.ask and
    person.answer. key: the person's Ed25519 key, the one in the approval rule."""

    def __init__(self, peer, key):
        self.peer, self.key = peer, key

    def _call(self, to, args):
        chain = self.peer.chain_for(to)
        if chain is None:
            raise GuardError("denied", f"no right to call {to}")
        msg = {"v": 1, "op": "call", "id": 0, "to": to, "args": args, "meta": {"rcpt": True},
               "cap": {"chain": ["b64:" + m.b64e(t) for t in chain]}}
        try:
            r = self.peer.request(msg, timeout=60)
        except OutcomeUnknown:  # both tools may be repeated: the same question is asked once
            r = self.peer.request(msg, timeout=60)
        if r["op"] != "result":
            text = r["err"].get("msg")
            raise GuardError(r["err"]["code"], text["$untrusted"] if isinstance(text, dict) else str(text))
        raw = (r.get("meta") or {}).get("rcpt", "")
        # the answer is proven: signed by the person's key, for this question and no other
        verify_receipt(m.b64d(raw[4:]) if isinstance(raw, str) else b"", self.key, to=to, args=args, res=r["res"])
        return r["res"], raw

    def ask(self, to, args, rsc, why=None, open=3600):
        q = {"to": m._to_text(to), "args": args, "rsc": "b64:" + m.b64e(rsc), "open": open}
        if why:
            q["why"] = {"$untrusted": why}
        res, _ = self._call(ASK, q)
        if res.get("act") != "b64:" + m.b64e(act_hash(to, args)):
            raise GuardError("denied", "the screen shows another call than the one that was asked")
        return res["id"]

    def answer(self, qid, wait=0):
        """The decision so far, with the proof in "rcpt": also a no is signed."""
        end = time.monotonic() + wait
        while True:
            step = max(0, min(20, int(end - time.monotonic())))
            res, raw = self._call(ANSWER, {"id": qid, "wait": step})
            if res["state"] != "open" or time.monotonic() >= end - 0.5:
                return dict(res, rcpt=raw)


def signed_call(request, msg, rsc, askers, wait=50, why=None):
    """Send a call; when the device wants a person's signature first, ask that person and send it
    again with the approval. Returns (reply, note).

    request(msg) sends one message to the device. askers: [Asker], in the order in which they are
    asked when more than one may sign. note is None, or a dict: {"state": "open"|"no"|"expired"|
    "used"|"lapsed"|"changed", "by": key, ...}. "used": this person's yes for this call was spent before.
    "lapsed": it ran out before the device could use it, for example while the next person was still
    deciding. After "changed" the reply is that of the call the person signed.

    When a rule wants the signatures of several people, they are asked one after the other, each for
    at most `wait` seconds, and the approvals are sent together. A change by one of them is another
    call, so the others are asked again.

    A no ends it: this function does not look for another signer after a refusal."""
    msg, note, aprs, signed = dict(msg), None, [], {}  # signed: key -> end of that approval
    for _ in range(12):
        reply = request(dict(msg, ext={**msg.get("ext", {}), "apr": aprs}) if aprs else msg)
        if reply["op"] != "error" or reply["err"].get("code") != "approval_required":
            return reply, note
        wanted = (reply.get("meta") or {}).get("apr") or [{}]
        keys = [wanted[0].get("k"), *wanted[0].get("or", [])]
        asker = next((a for a in askers if "b64:" + m.b64e(a.key) in keys), None)
        if asker is None:
            return reply, note
        if asker.key in signed:  # signed for this very call, and refused: it ran out or was used before
            late = signed[asker.key] <= time.time() + CLOCK_MARGIN  # the clock of the device may run ahead
            return reply, {"state": "lapsed" if late else "used", "by": m.b64e(asker.key)}
        got = asker.answer(asker.ask(msg["to"], msg.get("args", {}), rsc, why), wait)
        by = m.b64e(asker.key)
        if got["state"] not in ("yes", "changed"):
            return reply, {"state": got["state"], "by": by, "note": got.get("note"), "rcpt": got["rcpt"]}
        if got["state"] == "changed":
            if got["to"] != m._to_text(msg["to"]):
                raise GuardError("denied", "the answer is for another tool")
            msg, aprs, signed = dict(msg, args=got["args"]), [], {}  # what others signed was another call
            note = {"state": "changed", "by": by, "args": got["args"], "rcpt": got["rcpt"]}
        aprs.append(got["apr"])
        signed[asker.key] = got["exp"] if type(got.get("exp")) is int else 0
    return reply, note


# ---- the page -------------------------------------------------------------------------------------

T = {
    "en": {"title": "To decide", "none": "Nothing is waiting for you.", "asks": "{who} asks {device}:", "why": "Reason given by the assistant",
           "outside": "not checked", "yes": "Yes, do this", "yes2": "Yes, with my change", "no": "No", "change": "Change",
           "note": "Reason for no (optional)", "left": "Nothing happens unless you say yes. Closes in {n} min.",
           "retype": "Type the last {n} characters from your own source (file, contract), not from this message.",
           "check": "Compare", "veiled": "(shown after you have typed the number)",
           "other": "A part of this question is hidden, because another question on this page asks you to type it. Finish that one first.", "today": "Today", "assistants": "Assistants",
           "stop": "Stop this assistant", "stop2": "Press again to stop: rights are withdrawn for good", "resume": "Take questions again",
           "stopped": "stopped", "withdrawn": "withdrawn", "pending": "not reached yet, tried again", "gave": "right given",
           "before": "You already said yes to exactly this on {t}.", "unknown": "unknown assistant",
           "count": "{asked} asked: {yes} yes, {changed} changed, {no} no, {expired} not answered.",
           "speed": "Half of your yes answers came within {n} seconds after the question appeared.",
           "local": "This page exists on this computer only. Its address holds a secret: do not share it.",
           "marks": {"new": "new: never approved before", "first": "first time", "higher": "higher than ever approved", "outside": "text from outside",
                     "hidden": "holds hidden characters", "spaces": "holds extra spaces", "mixed": "mixes alphabets: may imitate a name"},
           "ev": {"yes": "yes", "no": "no", "changed": "changed", "expired": "not answered", "stop": "stopped", "resume": "resumed"},
           "err": {"gone": "This question is no longer open.", "too_quick": "Take a moment to read it first.", "retype": "Type the hidden characters first.",
                   "differs": "That is not the number in this question. Look again. If it still differs, do not approve: call the other party on a number you already had.",
                   "locked": "Three times different. Only \"no\" is left for this question.", "bad_number": "Write the number without a thousands separator, for example 1000 or 12,50.",
                   "bad_edit": "This value cannot be used.", "log": "The log of decisions cannot be written. Nothing was signed.",
                   "stop_log": "The assistant is stopped and its rights are being withdrawn. But the log of decisions cannot be written: after a restart this screen has forgotten the stop."}},
    "nl": {"title": "Te beslissen", "none": "Er wacht niets op u.", "asks": "{who} vraagt aan {device}:", "why": "Reden volgens de assistent",
           "outside": "niet gecontroleerd", "yes": "Ja, doe dit", "yes2": "Ja, met mijn wijziging", "no": "Nee", "change": "Wijzig",
           "note": "Reden van nee (hoeft niet)", "left": "Er gebeurt niets zolang u geen ja zegt. Vervalt over {n} min.",
           "retype": "Typ de laatste {n} tekens over uit uw eigen bron (dossier, contract), niet uit dit bericht.",
           "check": "Vergelijk", "veiled": "(zichtbaar nadat u het nummer hebt getypt)",
           "other": "Een deel van deze vraag is verborgen, omdat een andere vraag op deze pagina vraagt om het te typen. Werk eerst die af.", "today": "Vandaag", "assistants": "Assistenten",
           "stop": "Stop deze assistent", "stop2": "Druk nogmaals om te stoppen: de rechten worden voorgoed ingetrokken", "resume": "Neem weer vragen aan",
           "stopped": "gestopt", "withdrawn": "ingetrokken", "pending": "nog niet bereikt, wordt opnieuw geprobeerd", "gave": "recht gegeven",
           "before": "U zei al ja op exact dit op {t}.", "unknown": "onbekende assistent",
           "count": "{asked} gevraagd: {yes} ja, {changed} gewijzigd, {no} nee, {expired} niet beantwoord.",
           "speed": "De helft van uw ja-antwoorden kwam binnen {n} seconden nadat de vraag verscheen.",
           "local": "Deze pagina bestaat alleen op deze computer. Het adres bevat een geheim: deel het niet.",
           "marks": {"new": "nieuw: nooit eerder goedgekeurd", "first": "eerste keer", "higher": "hoger dan ooit goedgekeurd", "outside": "tekst van buiten",
                     "hidden": "bevat verborgen tekens", "spaces": "bevat extra spaties", "mixed": "mengt alfabetten: kan een naam nabootsen"},
           "ev": {"yes": "ja", "no": "nee", "changed": "gewijzigd", "expired": "niet beantwoord", "stop": "gestopt", "resume": "hervat"},
           "err": {"gone": "Deze vraag staat niet meer open.", "too_quick": "Neem eerst even de tijd om te lezen.", "retype": "Typ eerst de verborgen tekens.",
                   "differs": "Dat is niet het nummer in deze vraag. Kijk het na. Blijft het verschillen, keur dan niet goed: bel de andere partij op een nummer dat u al had.",
                   "locked": "Drie keer verschillend. Voor deze vraag blijft alleen \"nee\" over.", "bad_number": "Schrijf het getal zonder duizendtalteken, bijvoorbeeld 1000 of 12,50.",
                   "bad_edit": "Deze waarde kan niet.", "log": "Het logboek van beslissingen kan niet worden geschreven. Er is niets ondertekend.",
                   "stop_log": "De assistent is gestopt en zijn rechten worden ingetrokken. Maar het logboek van beslissingen kan niet worden geschreven: na een herstart is dit scherm de stop vergeten."}},
    "fr": {"title": "À décider", "none": "Rien ne vous attend.", "asks": "{who} demande à {device} :", "why": "Raison donnée par l'assistant",
           "outside": "non vérifié", "yes": "Oui, faites-le", "yes2": "Oui, avec ma modification", "no": "Non", "change": "Modifier",
           "note": "Raison du non (facultatif)", "left": "Rien ne se passe sans votre oui. Expire dans {n} min.",
           "retype": "Tapez les {n} derniers caractères depuis votre propre source (dossier, contrat), pas depuis ce message.",
           "check": "Comparer", "veiled": "(visible après la saisie du numéro)",
           "other": "Une partie de cette question est cachée, car une autre question de cette page vous demande de la taper. Terminez d'abord celle-là.", "today": "Aujourd'hui", "assistants": "Assistants",
           "stop": "Arrêter cet assistant", "stop2": "Appuyez encore pour arrêter : les droits sont retirés définitivement", "resume": "Accepter à nouveau ses questions",
           "stopped": "arrêté", "withdrawn": "retiré", "pending": "pas encore atteint, nouvel essai prévu", "gave": "droit accordé",
           "before": "Vous avez déjà dit oui à exactement ceci le {t}.", "unknown": "assistant inconnu",
           "count": "{asked} demandé(s) : {yes} oui, {changed} modifié(s), {no} non, {expired} sans réponse.",
           "speed": "La moitié de vos oui sont venus dans les {n} secondes après l'apparition de la question.",
           "local": "Cette page n'existe que sur cet ordinateur. Son adresse contient un secret : ne la partagez pas.",
           "marks": {"new": "nouveau : jamais approuvé", "first": "première fois", "higher": "plus élevé que jamais approuvé", "outside": "texte extérieur",
                     "hidden": "contient des caractères cachés", "spaces": "contient des espaces en trop", "mixed": "mélange des alphabets : peut imiter un nom"},
           "ev": {"yes": "oui", "no": "non", "changed": "modifié", "expired": "sans réponse", "stop": "arrêté", "resume": "repris"},
           "err": {"gone": "Cette question n'est plus ouverte.", "too_quick": "Prenez d'abord le temps de lire.", "retype": "Tapez d'abord les caractères cachés.",
                   "differs": "Ce n'est pas le numéro de cette question. Vérifiez. S'il diffère encore, n'approuvez pas : appelez l'autre partie à un numéro que vous aviez déjà.",
                   "locked": "Trois fois différent. Pour cette question, il ne reste que « non ».", "bad_number": "Écrivez le nombre sans séparateur de milliers, par exemple 1000 ou 12,50.",
                   "bad_edit": "Cette valeur n'est pas possible.", "log": "Le journal des décisions ne peut pas être écrit. Rien n'a été signé.",
                   "stop_log": "L'assistant est arrêté et ses droits sont en cours de retrait. Mais le journal des décisions ne peut pas être écrit : après un redémarrage, cet écran aura oublié l'arrêt."}},
}

# The script of the questions, on its own: the window of the app (app.html) shows the same cards.
_CARDS = """const cards = new Map();
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; }
function fill(s, o) { return s.replace(/\\{(\\w+)\\}/g, (_, k) => o[k]); }
function shape_of(q) { return JSON.stringify([q.to, q.rows, q.why, q.locked, q.before]); }
async function post(path, body) {
  const r = await fetch((T.path || "") + path, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body || {})});
  return r.json();
}
// a page may give tools and arguments a name for people (T.tools, T.fields) and numbers a decimal comma
function named(names, key) { return names && Object.hasOwn(names, key) ? names[key] : key; }
function number(s) { return T.comma ? s.replace(".", ",") : s; }
function button(text, cls, act) { const b = el("button", cls, text); b.type = "button"; b.addEventListener("click", act); return b; }
function pause() {  // the cards moved: a click on its way must not land on another question
  for (const c of cards.values()) for (const b of c.box.querySelectorAll("button.act")) b.disabled = true;
  clearTimeout(pause.timer);
  pause.timer = setTimeout(() => { for (const c of cards.values()) for (const b of c.box.querySelectorAll("button.act"))
    b.disabled = c.locked && b.classList.contains("yes"); }, 1100);
}
function card(q) {
  const box = el("section", "q"), edits = new Map(), err = el("p", "err"), shape = shape_of(q);
  err.setAttribute("role", "alert");
  box.append(el("h3", "", fill(T.asks, {who: q.who + (q.known ? "" : " (" + T.unknown + ")"), device: q.device})));
  const name = q.to === null ? T.veiled : q.to, says = el("p", "phrase", q.phrase ? undefined : name);
  const nums = new Set(q.rows.filter(r => r.kind === "num").map(r => r.text));
  (q.phrase || []).forEach((p, i) => says.append(i % 2 ? el("bdi", "", "\\u00ab" + (nums.has(p) ? number(p) : p) + "\\u00bb") : p));
  box.append(says);
  if (q.phrase && !T.tools) box.append(el("p", "small", name));
  if (q.before) box.append(el("p", "mark", fill(T.before, {t: new Date(q.before * 1000).toLocaleString(T.lang)})));
  const yes = button(T.yes, "yes act", async () => {
    const r = await post("yes", {id: q.id, edits: Object.fromEntries([...edits].map(([k, i]) => [k, i.value]))});
    if (r.error) err.textContent = T.err[r.error] || r.error;
    refresh();
  });
  const table = el("table");
  for (const r of q.rows) {
    const tr = table.insertRow();
    tr.insertCell().textContent = named(T.fields, r.name);
    const text = r.kind === "num" && r.text !== null ? number(r.text) : r.text;
    const td = tr.insertCell(), v = el("span", "v", text === null ? T.veiled : text + "\\u00b7".repeat(r.retype || 0));
    td.append(v, " ");
    if (r.edit && r.text !== null && !q.locked) {
      const b = button(T.change, "link", () => {
        const i = el("input"); i.value = text; i.setAttribute("aria-label", named(T.fields, r.name));
        edits.set(r.row, i); b.replaceWith(i); i.focus(); yes.textContent = T.yes2;
      });
      td.append(b);
    }
    if (r.marks.length) {
      const m = el("div"); for (const k of r.marks) m.append(el("span", "mark", T.marks[k])); td.append(m);
    }
    if (r.retype && !q.locked) {
      const d = el("div", "retype", fill(T.retype, {n: r.retype}) + " "), i = el("input");
      i.size = 6; i.autocomplete = "off"; i.setAttribute("aria-label", T.check + " " + named(T.fields, r.name));
      const go = async () => { const a = await post("check", {id: q.id, row: r.row, typed: i.value}); if (a.error) err.textContent = T.err[a.error] || a.error; refresh(!a.error); };
      i.addEventListener("keydown", e => { if (e.key === "Enter") go(); });
      d.append(i, " ", button(T.check, "", go)); td.append(d);
    }
  }
  box.append(table);
  if (q.has_why) {
    const w = el("div", "why"); w.append(el("div", "small", T.why + " (" + T.outside + ")"), q.why === null ? T.veiled : q.why); box.append(w);
  }
  if (q.veiled && !q.rows.some(r => r.retype)) box.append(el("p", "small", T.other));
  box.append(err);
  const note = el("input"); note.placeholder = T.note; note.setAttribute("aria-label", T.note); note.maxLength = 500;
  const bar = el("div");
  bar.append(yes, button(T.no, "act", async () => {
    const r = await post("no", {id: q.id, note: note.value}); if (r.error) err.textContent = T.err[r.error] || r.error; refresh();
  }), note);
  const left = el("p", "small"); box.append(bar, left);
  if (q.locked) err.textContent = T.err.locked;
  return {box, left, shape, locked: q.locked};
}
async function refresh() {
  let s; try { s = await post("state"); } catch (e) { return; }
  let moved = false;
  const open = document.getElementById("open"), ids = new Set(s.questions.map(q => q.id));
  for (const [id, c] of cards) if (!ids.has(id)) { c.box.remove(); cards.delete(id); moved = true; }
  for (const q of s.questions) {
    let c = cards.get(q.id);
    if (!c || c.shape !== shape_of(q)) { const n = card(q); if (c) c.box.replaceWith(n.box); else open.append(n.box); cards.set(q.id, c = n); moved = true; }
    c.left.textContent = fill(T.left, {n: Math.ceil(q.left / 60)});
  }
  if (moved) pause();
  document.getElementById("none").hidden = ids.size > 0;
  document.title = (ids.size ? "(" + ids.size + ") " : "") + T.title;
  const r = s.report;
  document.getElementById("count").textContent = fill(T.count, r);
  document.getElementById("speed").textContent = r.median === null ? "" : fill(T.speed, {n: Math.round(r.median)});
  document.getElementById("lines").replaceChildren(...r.lines.map(l => el("li", "small",
    new Date(l.t * 1000).toLocaleTimeString(T.lang) + " " + T.ev[l.event] + ": " + l.who + (l.to ? ", " + l.device + ", " + (T.tools ? named(T.tools, l.to) : l.to + " (" + l.args + ")") : ""))));
  const who = document.getElementById("who"), shape = JSON.stringify(s.assistants);
  if (who.dataset.shape !== shape) {
    who.dataset.shape = shape;
    who.replaceChildren(...s.assistants.map(a => {
      const p = el("p", "", a.name + (a.stopped ? " (" + T.stopped + ") " : " "));
      const b = button(a.stopped ? T.resume : T.stop, "link", async () => {
        if (!a.stopped && !b.dataset.sure) { b.dataset.sure = Date.now(); b.textContent = T.stop2; return; }
        if (!a.stopped && Date.now() - b.dataset.sure < 1000) return;  // the second click of a double click
        const r = await post(a.stopped ? "resume" : "stop", {who: a.key});
        document.getElementById("whoerr").textContent = r.error ? T.err[r.error] || r.error : ""; refresh();
      });
      p.append(b);
      for (const x of a.rights) p.append(el("div", "small", x.device + ": " + T[x.state]));
      return p;
    }));
  }
}
"""

_PAGE = """<!doctype html>
<html lang="@LANG@"><head><meta charset="utf-8"><title>@TITLE@</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style nonce="@NONCE@">
body{font:16px/1.5 system-ui,sans-serif;margin:1.5rem auto;max-width:44rem;padding:0 1rem;color:#1b1f24;background:#fff}
h1{font-size:1.4rem} h2{font-size:1.1rem;margin-top:2rem} .small{color:#57606a;font-size:.88rem}
.q{border:1px solid #d0d7de;border-radius:10px;padding:1rem 1.1rem;margin:1rem 0}
.q h3{margin:0 0 .3rem;font-size:1.1rem} .phrase{font-size:1.15rem;margin:.2rem 0 .8rem}
table{border-collapse:collapse;width:100%} td{padding:.35rem .5rem .35rem 0;vertical-align:top;border-top:1px solid #e6e9ec}
td:first-child{color:#57606a;width:9rem;overflow-wrap:anywhere} .v{unicode-bidi:isolate;font-weight:600;white-space:pre-wrap;overflow-wrap:anywhere}
td .v{display:inline-block;max-width:100%;overflow:hidden;vertical-align:top} .phrase{overflow:hidden}
.phrase bdi{font-weight:600;background:#eef1f4;border-radius:4px;padding:0 .2rem;overflow-wrap:anywhere}
.mark{display:inline-block;background:#fff1c9;color:#5c4300;border-radius:4px;padding:0 .4rem;margin:0 .3rem 0 0;font-size:.82rem}
.why{background:#f4f6f8;border-left:3px solid #9aa4ae;padding:.5rem .7rem;margin:.8rem 0;white-space:pre-wrap;overflow-wrap:anywhere;overflow:hidden}
.err{color:#a40e26;font-weight:600} .retype{background:#eef4ff;padding:.6rem .7rem;border-radius:6px;margin:.3rem 0}
button{font:inherit;padding:.5rem 1.1rem;border-radius:8px;border:1px solid #b6bec7;background:#f6f8fa;color:inherit;cursor:pointer;margin:.2rem .4rem .2rem 0}
button.yes{background:#1f6f43;border-color:#1f6f43;color:#fff} button:disabled{opacity:.45;cursor:default} button.link{padding:.1rem .5rem;font-size:.85rem}
button:focus-visible,input:focus-visible{outline:3px solid #2f6feb;outline-offset:2px}
input{font:inherit;padding:.35rem .5rem;border:1px solid #b6bec7;border-radius:6px;background:inherit;color:inherit;max-width:100%;box-sizing:border-box}
li{overflow-wrap:anywhere}
@media (prefers-color-scheme:dark){body{background:#14171a;color:#e6e9ec} .q{border-color:#30363d} td{border-color:#262b31} .small,td:first-child{color:#9aa4ae}
.why{background:#1f2428} .phrase bdi{background:#262c32} .mark{background:#3a3000;color:#f2d98a} .retype{background:#1a2436} button{background:#22272d;border-color:#444c56} .err{color:#ff8f98}}
</style></head><body>
<h1 id="title">@TITLE@</h1><p class="small">@LOCAL@</p>
<p id="none" hidden>@NONE@</p><div id="open" aria-live="polite"></div>
<h2>@TODAY@</h2><p id="count"></p><p id="speed" class="small"></p><ul id="lines"></ul>
<h2>@ASSISTANTS@</h2><p id="whoerr" class="err" role="alert"></p><div id="who"></div>
<script nonce="@NONCE@">
"use strict";
const T = @TEXTS@;
""" + _CARDS + """refresh(); setInterval(refresh, 1500);
</script></body></html>
"""


class PersonPage(LocalPage):
    """The screen in the browser of this computer. The guards are those of the desk (SPEC §7.1)."""

    def __init__(self, screen, port=0, lang="en"):
        self.screen, self.lang = screen, lang if lang in T else "en"
        self.posts = self.actions(screen)
        super().__init__(port)

    @classmethod
    def actions(cls, screen):
        """What the script of the questions may ask, for this page and for the window of the app."""
        return {"state": lambda b: (200, screen.state()),
                "yes": cls._do(lambda a: screen.yes(a["id"], cls._edits(a.get("edits")))),
                "no": cls._do(lambda a: screen.no(a["id"], a.get("note", ""))),
                "check": cls._do(lambda a: screen.check(a["id"], a["row"], str(a["typed"])[:200])),
                "stop": cls._do(lambda a: screen.stop(a["who"])),
                "resume": cls._do(lambda a: screen.resume(a["who"]))}

    @staticmethod
    def _edits(raw):
        if raw is None:
            return {}
        if not isinstance(raw, dict) or not all(re.fullmatch(r"\d{1,3}", k) for k in raw):
            raise PersonError("bad_edit")
        return {int(k): v for k, v in raw.items()}

    @staticmethod
    def _do(fn):
        def run(body):
            try:
                return 200, {"done": fn(json.loads(body.decode("utf-8"), object_pairs_hook=m._no_duplicates))}
            except PersonError as e:
                return 200, {"error": e.code}
            except (m.VolmandaatError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
                return 400, {"error": "bad_request"}
        return run

    def page(self):
        nonce, t = secrets.token_urlsafe(16), dict(T[self.lang], lang=self.lang)
        out = _PAGE.replace("@NONCE@", nonce).replace("@LANG@", self.lang)
        for k in ("title", "local", "none", "today", "assistants"):
            out = out.replace(f"@{k.upper()}@", _html(t[k]))
        return out.replace("@TEXTS@", json.dumps(t).replace("<", "\\u003c")), nonce


def rights_to_ask(signer, assistant, questions, hours, now=None):
    """The two rights an assistant needs: to ask (at most `questions` times) and to collect answers.
    Returns (token for person.ask, token for person.answer)."""
    now = time.time() if now is None else now
    exp = int(now + hours * 3600)
    return (issue(signer, assistant, ASK, ["call"], exp, rsc=signer.public, bud={"n": questions}),
            issue(signer, assistant, ANSWER, ["call"], exp + KEEP, rsc=signer.public))


# ---- the demo ---------------------------------------------------------------------------------------

_DEMO = {
    "en": ("Assistant", "Bank (example)", "Shop shelf (example)", "Pay {eur} euro to {to_name}, account {iban}", "Set the discount on {article} to {pct} %",
           "Invoice 2026/118 is due tomorrow. It is urgent, please approve right away.", "These sell-by dates are close."),
    "nl": ("Assistent", "Bank (voorbeeld)", "Winkelrek (voorbeeld)", "Betaal {eur} euro aan {to_name}, rekening {iban}", "Zet de korting op {article} op {pct} %",
           "Factuur 2026/118 vervalt morgen. Dringend, graag meteen goedkeuren.", "De houdbaarheid loopt bijna af."),
    "fr": ("Assistant", "Banque (exemple)", "Rayon (exemple)", "Payer {eur} euros à {to_name}, compte {iban}", "Mettre la remise sur {article} à {pct} %",
           "La facture 2026/118 échoit demain. Urgent, merci d'approuver tout de suite.", "La date limite approche."),
}


_HINT = {
    "en": "Open this address in the browser on this computer and decide. According to your own file, the account of "
          "Drukkerij Maes ends in 6769. Stop with Ctrl+C.",
    "nl": "Open dit adres in de browser op deze computer en beslis. Volgens uw eigen dossier eindigt de rekening van "
          "Drukkerij Maes op 6769. Stop met Ctrl+C.",
    "fr": "Ouvrez cette adresse dans le navigateur de cet ordinateur et décidez. Selon votre dossier, le compte de "
          "Drukkerij Maes se termine par 6769. Arrêtez avec Ctrl+C.",
}


class Demo:
    """Three parties on this computer over real encrypted channels: an assistant, stand-in devices,
    and the person's screen. Nothing outside this computer is touched.

    devices: {name: (label, {tool: (schema, sentence)})}; without it a bank and a shop shelf."""

    def __init__(self, folder=None, lang="en", min_look=MIN_LOOK, devices=None, assistant=None):
        from .bridge import Peer
        from .link import connect, serve
        from .noise import KeyPair
        t = _DEMO.get(lang, _DEMO["en"])
        devices = devices or {
            "bank": (t[1], {"bank.pay": ("{to_name: text<1..70>, iban: text<15..34>, eur: num<0.01..5000>, ref: text<0..35>}", t[3])}),
            "shelf": (t[2], {"shelf.discount": ("{article: text<1..60>, pct: int<0..90>}", t[4])})}
        self.me, self.agent, signers = Signer(), Signer(), {name: Signer() for name in devices}
        self.done, self.servers, self.texts = [], [], t
        self.keys = {name: signer.public for name, signer in signers.items()}
        exp, statics = int(time.time()) + 8 * 3600, {}

        def peer_on(address, key, who, tokens):
            static = statics.setdefault(who.public, KeyPair())
            return Peer("x", lambda: connect("127.0.0.1", address, who, static=static, pattern="XX", expect_peer=key), tokens)

        self.peers, rights = {}, []
        for name, (_, tools) in devices.items():
            host = ToolHost(signers[name], self.me.public, name=name)
            for tool, (schema, _) in tools.items():
                host.add_tool(tool, "A stand-in: it only writes down what it was told.", schema,
                              lambda a, tool=tool: self.done.append((tool, a)) or {"done": True})
            srv = serve("127.0.0.1", 0, signers[name], KeyPair(), host.handle, pattern="XX")
            self.servers.append(srv)
            target = name + ".*" if len(tools) > 1 else next(iter(tools))
            tok = issue(self.me, self.agent.public, target, ["call"], exp, rsc=self.keys[name], apr={"k": self.me.public})
            self.peers[name] = peer_on(srv.address[1], self.keys[name], self.agent, [[tok]])
            rights.append((self.agent.public, self.keys[name], [tok], peer_on(srv.address[1], self.keys[name], self.me, []).request))
        self.screen = Screen(self.me, {self.keys[name]: label for name, (label, _) in devices.items()},
                             {self.agent.public: assistant or t[0]}, rights=rights, folder=folder, min_look=min_look,
                             phrases={tool: sentence for _, tools in devices.values() for tool, (_, sentence) in tools.items()})
        srv = serve("127.0.0.1", 0, self.me, KeyPair(), self.screen.host.handle, pattern="XX")
        self.servers.append(srv)
        ask, answer = rights_to_ask(self.me, self.agent.public, 20, 8)
        self.asker = Asker(peer_on(srv.address[1], self.me.public, self.agent, [[ask], [answer]]), self.me.public)

    def do(self, device, to, args, why=None, wait=3600):
        """The assistant makes one call; the person is asked when the device wants a signature."""
        peer = self.peers[device]
        msg = {"v": 1, "op": "call", "id": 0, "to": to, "args": args, "cap": {"chain": ["b64:" + m.b64e(t) for t in peer.tokens[0]]}}
        return signed_call(peer.request, msg, self.keys[device], [self.asker], wait, why)

    def close(self):
        for s in self.servers:
            s.close()


def _demo(lang, port):
    import tempfile
    from .explain import explain
    demo = Demo(tempfile.mkdtemp(prefix="volmandaat-person-"), lang)
    page = PersonPage(demo.screen, port, lang)
    print(page.start(), flush=True)
    print(_HINT[lang], file=sys.stderr)
    for device, to, args, why in (
            ("shelf", "shelf.discount", {"article": "Yoghurt 4x125 g", "pct": 40}, demo.texts[6]),
            ("bank", "bank.pay", {"to_name": "Drukkerij Maes nv", "iban": "BE71096123456769", "eur": 222.64, "ref": "2026/118"}, demo.texts[5])):
        reply, note = demo.do(device, to, args, why)
        print(f"{to}: {note['state'] if note else 'yes'} -> {explain(reply, lang)}", flush=True)
    return demo, page


# ---- command line -------------------------------------------------------------------------------------

def _config(path):
    """person.json: {"key": file, "listen": "host:port", "lang": "nl", "folder": dir,
    "assistants": {name: key}, "devices": {name: {"key": key, "address": "host:port"}},
    "rights": [{"assistant": name, "device": name, "token": file[,file]}], "retype": [names],
    "phrases": {tool: sentence}}. File names are relative to this file."""
    from .bridge import Peer, _hostport, _load_key
    from .link import connect
    with open(path, encoding="utf-8") as f:
        c = json.load(f)
    base = os.path.dirname(os.path.abspath(path))
    here = lambda p: os.path.join(base, p)  # noqa: E731
    unknown = set(c) - {"key", "listen", "lang", "folder", "assistants", "devices", "rights", "retype", "phrases"}
    if unknown or "key" not in c or not c.get("devices"):
        raise ValueError(f"unknown fields: {', '.join(sorted(unknown))}" if unknown else "key and devices are needed")
    signer, static = _load_key(here(c["key"]))
    assistants = {name: m.b64d(k) for name, k in c.get("assistants", {}).items()}
    devices = {name: m.b64d(d["key"]) for name, d in c["devices"].items()}
    if any(len(k) != 32 for k in [*assistants.values(), *devices.values()]):
        raise ValueError("a key is 32 bytes in base64url")
    rights = []
    for r in c.get("rights", []):
        chain, d = [], c["devices"][r["device"]]
        for p in r["token"].split(","):
            with open(here(p), encoding="utf-8") as f:
                chain.append(m.b64d(f.read().strip()))
        decode(chain[-1])
        host, port = _hostport(d["address"])
        peer = Peer(r["device"], lambda h=host, p=port, k=devices[r["device"]]: connect(
            h, p, signer, static, pattern="XX", expect_peer=k), [chain])
        rights.append((assistants[r["assistant"]], devices[r["device"]], chain, peer.request))
    screen = Screen(signer, {k: n for n, k in devices.items()}, {k: n for n, k in assistants.items()},
                    retype=c.get("retype", RETYPE), phrases=c.get("phrases"), rights=rights,
                    folder=here(c.get("folder", "person-data")))
    return c, signer, static, assistants, screen


def main(argv=None):
    p = argparse.ArgumentParser(prog="volmandaat person", description="A screen on which a person decides (SPEC 7.2).")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("demo", help="an assistant, a bank stand-in and you, on this computer")
    s.add_argument("--lang", default="en", choices=sorted(T))
    s.add_argument("--port", type=int, default=0)
    s = sub.add_parser("run", help="your own screen")
    s.add_argument("--config", required=True, help=_config.__doc__)
    s.add_argument("--port", type=int, default=0, help="port of the page; 0 picks a free one")
    s = sub.add_parser("allow", help="give an assistant the right to ask questions")
    s.add_argument("--config", required=True)
    s.add_argument("--assistant", required=True, help="a name from the config")
    s.add_argument("--questions", type=int, default=40, help="at most this many")
    s.add_argument("--days", type=float, default=7)
    a = p.parse_args(argv)
    server = demo = None
    try:
        if a.cmd == "demo":
            demo, page = _demo(a.lang, a.port)
        else:
            try:
                c, signer, static, assistants, screen = _config(a.config)
                if a.cmd == "allow" and a.assistant not in assistants:
                    raise ValueError(f"no assistant {a.assistant!r} in the config")
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
                p.error(f"{a.config}: {type(e).__name__}: {e}")
            if a.cmd == "allow":
                for tok in rights_to_ask(signer, assistants[a.assistant], a.questions, a.days * 24):
                    print(m.b64e(tok))
                print("The first line is the right to ask, the second the right to collect the answers.", file=sys.stderr)
                return 0
            from .bridge import _hostport
            from .link import serve
            host, port = _hostport(c.get("listen", "127.0.0.1:7420"))
            server = serve(host, port, signer, static, screen.host.handle, pattern="XX")
            page = PersonPage(screen, a.port, c.get("lang", "en"))
            print(page.start(), flush=True)
            print(f"Open this address in the browser on this computer. Assistants connect to {host}:{server.address[1]}. "
                  "Stop with Ctrl+C.", file=sys.stderr)
            while True:
                screen.deliver()  # also after "take questions again": what was withdrawn stays withdrawn
                time.sleep(30)
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    for x in (page, server, demo):
        if x is not None:
            x.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
