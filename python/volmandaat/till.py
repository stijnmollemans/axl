"""The till: a ticket and a daily report that prove themselves.

A shop's ticket is what the customer's guarantee, an employee's expense claim and the shop's
own books lean on, and a picture of one is easy to make up. Here the till signs every sale,
refund and daily report with the receipt Volmandaat already has (SPEC §5.12). The signed form is a few
hundred bytes: it fits a code on the till's screen, and anyone who knows the till's key checks
it without a network, an account or the till's maker.

    till = Till("BE0123456749", "K1", key=device.public, path="till.book")
    add_till_tools(host, till)        # till.sell, till.refund, till.close; book.ticket, book.report, book.day

    form = pack(result, receipt)      # what the customer takes along
    verify_ticket(form, till_key)     # offline: the signer, every byte, the sums, the VAT rows
    verify_day(report, forms, key)    # the bookkeeper: nothing missing, nothing added, sums agree

    add_claim_tools(office, {till_key: "BE0123456749"}, work)    # exp.claim: no ticket twice

Money is whole cents with VAT included. A line is [reference, quantity, amount, rate]; a
discount is a line with a negative amount. Each registration names the one before it together
with that one's signature, so a ticket in a customer's hands pins the book it came from.

A receipt names the call as well as the answer, and a check redoes both: the record must be the
answer to exactly the sale it describes. A receipt the same key gave for another call, such as
a plan that returns a map shaped like a ticket, is no ticket. The book itself does not notice
that its last lines were cut off; a ticket a customer holds or a report the bookkeeper holds does.

This is not a registered cash system (GKS) and gives no tax advice; what a signature is worth
as evidence depends on the law that applies (SPEC §5.12). Standard library and the receipt
code only. Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import hashlib
import os
import re
import sys
import threading
import time

from .cbor import CBORError, Tag, decode, encode
from .followup import LineFile
from .guard import GuardError, verify_receipt
from .invoice import belgian_vat_ok
from .message import UNTRUSTED_TAG, VolmandaatError, _to_text, _to_wire, b64d, b64e

RATES = (0, 6, 12, 21)      # Belgian VAT rates, in percent
MAX_LINES = 64              # lines of one registration
MAX_AMOUNT = 10 ** 8 - 1    # cents of one line
MAX_QTY = 10 ** 6
MAX_FORM = 4096             # bytes of a signed form
MAX_DAY = 64                # signed forms in one answer of book.day
CLOCK_SLACK = 300           # seconds a clock may be set back before the till wants a person
MAX_NR = 99_999_999         # a number has at most eight positions; then a new book starts
CHAIN_CONTEXT = b"AXL/1 till"
START = bytes(16)           # what the first registration of a book names as the one before it
EXPENSE_FLOW = {"claimed": ("approved", "refused"), "approved": ("repaid",), "repaid": (), "refused": ()}

_REF = re.compile(r"[^\x00-\x1f\x7f]{1,32}")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,15}")
_SHOP = re.compile(r"[A-Z]{2}[A-Z0-9]{2,13}")
_TICKET = {"kind", "shop", "till", "nr", "t", "lines", "total", "prev"}
_REPORT = {"kind", "shop", "till", "nr", "t", "from", "to", "count", "gross", "less", "net", "rates", "head"}


class TillError(ValueError):
    """A refused registration or a form that does not prove itself. The text is made here and
    never quotes a reference."""


def _int(v, low, high):
    return type(v) is int and low <= v <= high


def _vat(incl, rate):
    """The VAT inside an amount that includes it, rounded half up (away from zero)."""
    part = (2 * abs(incl) * rate + (100 + rate)) // (2 * (100 + rate))
    return part if incl >= 0 else -part


def rows(lines):
    """One booking row per VAT rate: the amount with VAT, the base and the VAT, in cents."""
    per = {}
    for _, _, amount, rate in lines:
        per[rate] = per.get(rate, 0) + amount
    return [{"rate": r, "incl": per[r], "base": per[r] - _vat(per[r], r), "vat": _vat(per[r], r)} for r in sorted(per)]


def sig8(receipt):
    """The last eight characters of the signature, as a till prints them."""
    return decode(receipt)["sig"][-4:].hex().upper()


def pack(record, receipt):
    """The signed form: the record (Volmandaat text form) and its receipt as one deterministic item."""
    try:
        form = encode([_to_wire(record), receipt])
    except (CBORError, VolmandaatError) as e:
        raise TillError(f"this record cannot be put in binary form: {type(e).__name__}") from None
    if len(form) > MAX_FORM:
        raise TillError(f"a signed form is at most {MAX_FORM} bytes")
    return form


def call_of(record):
    """The call that makes this record, as (tool, arguments): what its receipt must name.
    record: a checked record in Volmandaat text form."""
    if record["kind"] == "report":
        return "till.close", {}
    sign = -1 if record["kind"] == "refund" else 1
    lines = [{"ref": ref["$untrusted"], "qty": qty, "amount": sign * amount, "rate": rate}
             for ref, qty, amount, rate in record["lines"]]
    args = _to_text({"lines": lines})         # a reference that looks like bytes or a time gets its escape
    return ("till.refund", dict(args, nr=record["of"])) if sign < 0 else ("till.sell", args)


def head(form):
    """Sixteen bytes that name a registration together with its signature."""
    return hashlib.blake2s(CHAIN_CONTEXT + form, digest_size=16).digest()


def _open(form, key, check):
    """Decode a signed form, check what it says (check: _check_ticket or _check_report) and then
    its signature. Returns (record in wire form, receipt, the receipt's fields).

    The receipt must be the one of exactly the call that makes this record (call_of): a receipt
    the same key gave for anything else, such as a plan that returns a map shaped like a ticket,
    is not a ticket."""
    if not isinstance(form, bytes) or not 0 < len(form) <= MAX_FORM:
        raise TillError(f"a signed form is 1 to {MAX_FORM} bytes")
    try:
        record, receipt = decode(form)   # strict: a value has one encoding, so a ticket has one signed form
        if not isinstance(record, dict):
            raise ValueError
        check(record)
        text = _to_text(record)
        got = verify_receipt(receipt, key, *call_of(text), text)
    except TillError:
        raise
    except GuardError as e:
        raise TillError(f"the signature does not hold: {e}") from None
    except (CBORError, VolmandaatError, TypeError, ValueError, RecursionError):
        raise TillError("this is not a signed form of a till") from None
    return record, receipt, got


def _time(v):
    return isinstance(v, Tag) and v.tag == 1 and _int(v.value, 0, 2 ** 40)


def _check_common(r, fields):
    if set(r) != fields:
        raise TillError("the record does not hold exactly the fields of its kind")
    if not (isinstance(r["shop"], str) and _SHOP.fullmatch(r["shop"])
            and (not r["shop"].startswith("BE") or belgian_vat_ok(r["shop"]))):
        raise TillError("the shop's VAT number does not hold")
    if not (isinstance(r["till"], str) and _NAME.fullmatch(r["till"])):
        raise TillError("the till's name is malformed")
    if not _int(r["nr"], 1, MAX_NR) or not _time(r["t"]):
        raise TillError("the number or the time is malformed")


def _check_ticket(r):
    """The meaning of a sale or a refund: shape, limits and sums. r is in wire form."""
    kind = r.get("kind")
    if kind not in ("sale", "refund"):
        raise TillError("this form is not a sale or a refund")
    _check_common(r, _TICKET | ({"of"} if kind == "refund" else set()))
    if not (isinstance(r["prev"], bytes) and len(r["prev"]) == 16):
        raise TillError("the link to the registration before is malformed")
    lines = r["lines"]
    if not (isinstance(lines, list) and 1 <= len(lines) <= MAX_LINES):
        raise TillError(f"a registration has 1 to {MAX_LINES} lines")
    for line in lines:
        if not (isinstance(line, list) and len(line) == 4):
            raise TillError("a line is reference, quantity, amount, rate")
        ref, qty, amount, rate = line
        if not (isinstance(ref, Tag) and ref.tag == UNTRUSTED_TAG and isinstance(ref.value, str)
                and _REF.fullmatch(ref.value)):
            raise TillError("a reference is 1 to 32 characters, marked as outside data")
        if type(qty) not in (int, float) or not 0 < qty <= MAX_QTY:
            raise TillError("a quantity is a number above zero")
        if not _int(amount, -MAX_AMOUNT, MAX_AMOUNT) or amount == 0 or rate not in RATES or type(rate) is not int:
            raise TillError(f"an amount is whole cents and not zero; a rate is one of {', '.join(map(str, RATES))}")
    total = sum(line[2] for line in lines)
    if type(r["total"]) is not int or r["total"] != total:
        raise TillError("the lines do not add up to the total")
    if kind == "sale" and total < 0:
        raise TillError("a sale cannot end below zero")
    if kind == "refund" and (not _int(r["of"], 1, r["nr"] - 1) or any(line[2] > 0 for line in lines)):
        raise TillError("a refund names an earlier sale and holds amounts below zero only")


def _check_report(r):
    if r.get("kind") != "report":
        raise TillError("this form is not a daily report")
    some = r.get("count") != 0
    _check_common(r, _REPORT | ({"first", "last", "sig8"} if some else set()))
    if not (_time(r["from"]) and _time(r["to"]) and r["from"].value <= r["to"].value <= r["t"].value):
        raise TillError("the period of the report is malformed")
    if not (isinstance(r["head"], bytes) and len(r["head"]) == 16 and _int(r["count"], 0, MAX_NR)):
        raise TillError("the report is malformed")
    if some and not (_int(r["first"], 1, MAX_NR) and r["last"] == r["first"] + r["count"] - 1
                     and isinstance(r["sig8"], str) and re.fullmatch(r"[0-9A-F]{8}", r["sig8"])):
        raise TillError("the report does not name its registrations")
    money, rates = (r["gross"], r["less"], r["net"]), r["rates"]
    if any(type(v) is not int for v in money) or r["gross"] < 0 or r["less"] < 0 or r["gross"] - r["less"] != r["net"]:
        raise TillError("the sums of the report do not agree")
    if not (isinstance(rates, dict) and all(k in map(str, RATES) and type(v) is int for k, v in rates.items())
            and sum(rates.values()) == r["net"]):
        raise TillError("the VAT rates of the report do not add up to its net takings")


def _plain_lines(lines):
    return [[ref.value, qty, amount, rate] for ref, qty, amount, rate in lines]


def verify_ticket(form, key):
    """Check the signed form of a sale or a refund against the till's public key, offline.

    Returns {"record": the record in Volmandaat text form, "sig8", "signed": epoch seconds of signing,
    "rows": one booking row per VAT rate, "head": what the next registration names}. Raises
    TillError when the signer is another, a byte was changed or the sums do not hold."""
    record, receipt, got = _open(form, key, _check_ticket)
    return {"record": _to_text(record), "sig8": sig8(receipt), "signed": got["t"],
            "rows": rows(_plain_lines(record["lines"])), "head": head(form)}


def verify_report(form, key):
    """Check the signed form of a daily report. Returns {"record", "sig8", "signed", "rows"}."""
    record, receipt, got = _open(form, key, _check_report)
    lines = [["", 1, v, int(k)] for k, v in record["rates"].items()]
    return {"record": _to_text(record), "sig8": sig8(receipt), "signed": got["t"], "rows": rows(lines)}


def _totals(tickets):
    """(gross, less, per rate) over registrations in wire form, as a daily report counts them."""
    gross = less = 0
    per = {}
    for r in tickets:
        for _, _, amount, rate in r["lines"]:
            per[str(rate)] = per.get(str(rate), 0) + amount
            if amount > 0:
                gross += amount
            else:
                less -= amount
    return gross, less, per


def verify_day(report, forms, key, before=None):
    """The bookkeeper's check of one day: the report, and the registrations it names.

    Every form is checked like a ticket; they must be the numbers the report names, in order and
    without a gap, each naming the one before it, the last one being the report's head; their
    sums must be the report's. before: the head of the report of the day before, when known.
    Returns verify_report's answer with "tickets": the count."""
    out = verify_report(report, key)
    r = _to_wire(out["record"])
    if len(forms) != r["count"]:
        raise TillError("the report names another number of registrations")
    link, tickets = before, []
    for i, form in enumerate(forms):
        record = _open(form, key, _check_ticket)[0]
        if (record["shop"], record["till"], record["nr"]) != (r["shop"], r["till"], r["first"] + i):
            raise TillError("a registration is missing, added or out of order")
        if link is not None and record["prev"] != link:
            raise TillError("a registration does not name the one before it")
        # a till up to 1.0.0rc1 followed a clock that was set right by a moment
        if not r["from"].value - CLOCK_SLACK <= record["t"].value <= r["to"].value + CLOCK_SLACK:
            raise TillError("a registration lies outside the period of the report")
        link = head(form)
        tickets.append(record)
    if link is not None and link != r["head"]:
        raise TillError("the report does not end at the last registration")
    gross, less, per = _totals(tickets)
    if (gross, less, per) != (r["gross"], r["less"], r["rates"]):
        raise TillError("the registrations do not add up to the report")
    if forms and sig8(decode(forms[-1])[1]) != r["sig8"]:
        raise TillError("the report carries another signature than the last registration")
    return dict(out, tickets=len(forms))


# ---- the book -------------------------------------------------------------------------------

class Till(LineFile):
    """One till of one shop and the book it keeps.

    shop: the shop's VAT number.  till: a short name.  key: the Ed25519 public key the till's
    host signs with; every stored form is checked against it when the book is opened.
    path: the book, one signed form per line. Without it the book lives in memory, which is
    fine for a test only.

    sell, refund and close take `seal`: a function that signs a record and returns the receipt
    (ToolHost hands one to a tool added with seal=True). A registration is in the book before
    its method returns. A book that does not prove itself raises TillError here: the till does
    not start on it. When a line cannot be written, nothing is registered and every later
    registration is refused. Two processes may keep one book (followup.LineFile): each number is
    given once."""

    error, words = TillError, ("the book", "nothing was registered")

    def __init__(self, shop, till, key, path=None, clock=time.time):
        if not (isinstance(shop, str) and _SHOP.fullmatch(shop)) or (shop.startswith("BE") and not belgian_vat_ok(shop)):
            raise TillError("the shop's VAT number does not hold")
        if not (isinstance(till, str) and _NAME.fullmatch(till)):
            raise TillError("a till's name holds letters, digits, dot, dash and underscore, at most 16")
        self.shop, self.till, self.key, self.clock = shop, till, key, clock
        self.forms, self.reports = {}, {}          # number -> signed form
        self.left, self.back = {}, {}              # sale -> what each reference still holds; cents refunded
        self.nr = self.report_nr = self.closed = 0  # last numbers given; last registration in a report
        self.head, self.opened, self._t = START, None, 0
        self._lock = threading.RLock()
        self._start(path)

    def _take(self, line):
        """Check one line of the book and apply it."""
        try:
            form = b64d(line.decode("ascii"))
            report = form[:1] == b"\x82" and decode(form)[0].get("kind") == "report"
            record = _open(form, self.key, _check_report if report else _check_ticket)[0]
            if report:
                tickets = [decode(self.forms[n])[0] for n in range(self.closed + 1, self.nr + 1)]
                if (record["nr"], record["head"], record["count"]) != (self.report_nr + 1, self.head, len(tickets)) \
                        or (tickets and record["first"] != self.closed + 1) \
                        or _totals(tickets) != (record["gross"], record["less"], record["rates"]):
                    raise TillError("out of order")
            else:
                if (record["nr"], record["prev"]) != (self.nr + 1, self.head):
                    raise TillError("out of order")
                if record["kind"] == "refund":
                    self._refundable(record["of"], _plain_lines(record["lines"]), rates=False)
            if (record["shop"], record["till"]) != (self.shop, self.till):
                raise TillError("another till")
        except (TillError, VolmandaatError, CBORError, UnicodeError, AttributeError, IndexError, TypeError):
            number = len(self.forms) + len(self.reports) + 1
            raise TillError(f"the book {self.path} does not prove itself at line {number}") from None
        self._apply(record, form)

    def _apply(self, r, form):
        self._t = max(self._t, r["t"].value)
        if r["kind"] == "report":
            self.reports[r["nr"]] = form
            self.report_nr, self.closed, self.opened = r["nr"], self.nr, None
            return
        self.forms[r["nr"]] = form
        self.nr, self.head = r["nr"], head(form)
        if self.opened is None:
            self.opened = r["t"].value
        if r["kind"] == "sale":
            left = self.left[r["nr"]] = {}
            for ref, _, amount, rate in _plain_lines(r["lines"]):
                left[(ref, rate)] = left.get((ref, rate), 0) + amount
        else:
            left = self.left[r["of"]]
            for ref, _, amount, rate in _plain_lines(r["lines"]):
                left[(ref, rate)] += amount
            self.back[r["of"]] = self.back.get(r["of"], 0) - r["total"]

    def _write(self, record, receipt, check):
        """Put one registration or report in the book, then in memory. What goes in was first
        checked the way a stranger checks it: the till never hands out a form it would refuse."""
        form = pack(_to_text(record), receipt)
        try:
            _open(form, self.key, check)
        except TillError:
            raise TillError("the call is not in the plain form a ticket can be checked against: give every line "
                            "as ref, qty, amount and rate, the reference as plain text") from None
        self._append(b64e(form).encode())
        self._apply(record, form)
        return form

    def _lines(self, lines, sign=1):
        if not isinstance(lines, list) or not 1 <= len(lines) <= MAX_LINES:
            raise TillError(f"a registration has 1 to {MAX_LINES} lines")
        out = []
        for line in lines:
            if not isinstance(line, dict):
                raise TillError("a line is an object with ref, qty, amount and rate")
            ref, qty, amount, rate = line.get("ref"), line.get("qty"), line.get("amount"), line.get("rate")
            if not (isinstance(ref, str) and _REF.fullmatch(ref)):
                raise TillError("a reference is 1 to 32 characters without control characters")
            if type(qty) not in (int, float) or not 0 < qty <= MAX_QTY:
                raise TillError("a quantity is a number above zero")
            if not _int(amount, -MAX_AMOUNT, MAX_AMOUNT) or amount == 0 or (sign < 0 and amount < 0):
                raise TillError("an amount is whole cents with VAT included, and not zero")
            if type(rate) is not int or rate not in RATES:
                raise TillError(f"a rate is one of {', '.join(map(str, RATES))}")
            out.append([Tag(UNTRUSTED_TAG, ref), qty, sign * amount, rate])
        return out

    def _now(self, closing=False):
        """The time of the next registration: never before the last one, whose day it may close. A
        report may always be made: it is how a book ends whose clock was once ahead."""
        now = int(self.clock())
        if not closing and now < self._t - CLOCK_SLACK:
            raise TillError("the clock of the till is behind its last registration; set the clock first, or when "
                            "it was ahead before: close this book and start one under another till name")
        return max(now, self._t)

    def _refundable(self, of, lines, rates=True):
        """Refuse a refund of something that is not there (any more). lines: plain, amounts below
        zero. rates: also hold each VAT rate to what was paid at it, discounts taken off; a book
        from before that rule is still read."""
        left = self.left.get(of)
        if left is None:
            raise TillError("there is no sale with this number in the book")
        asked = {}
        for ref, _, amount, rate in lines:
            asked[(ref, rate)] = asked.get((ref, rate), 0) - amount
        if any(left.get(k, 0) < v for k, v in asked.items()):
            raise TillError("this takes back more of a reference than the sale still holds")
        if self.back.get(of, 0) + sum(asked.values()) > decode(self.forms[of])[0]["total"]:
            raise TillError("this takes back more than was paid")
        for rate in {rate for _, rate in asked} if rates else ():
            if sum(v for (_, r), v in asked.items() if r == rate) > sum(v for (_, r), v in left.items() if r == rate):
                raise TillError("this takes back more than was paid at this VAT rate")

    def _register(self, record, seal):
        if self.broken:
            raise TillError("the book could not be written earlier; a person must look at it")
        if self.nr >= MAX_NR:
            raise TillError("the book is full")
        record.update(shop=self.shop, till=self.till, nr=self.nr + 1, t=Tag(1, self._now()), prev=self.head)
        record["total"] = sum(line[2] for line in record["lines"])
        _check_ticket(record)
        if len(encode(record)) > MAX_FORM - 256:   # checked before anything is signed
            raise TillError("this registration is too large for one signed form; register it in parts")
        text = _to_text(record)
        self._write(record, seal(text), _check_ticket)
        return text

    def sell(self, lines, seal):
        """Register a sale. lines: [{"ref", "qty", "amount", "rate"}], the amount being the line's
        total in cents with VAT; a negative amount is a discount. Returns the record in Volmandaat text form."""
        with self._lock:
            lines = self._lines(lines)
            with self._held():
                return self._register({"kind": "sale", "lines": lines}, seal)

    def refund(self, nr, lines, seal):
        """Take back (part of) sale `nr`. lines as in sell, with amounts above zero."""
        with self._lock:
            taken = self._lines(lines, sign=-1)
            with self._held():
                self._refundable(nr, _plain_lines(taken))
                return self._register({"kind": "refund", "of": nr, "lines": taken}, seal)

    def close(self, seal):
        """Make the daily report over every registration since the report before it."""
        with self._lock, self._held():
            if self.broken:
                raise TillError("the book could not be written earlier; a person must look at it")
            now = self._now(closing=True)
            tickets = [decode(self.forms[n])[0] for n in range(self.closed + 1, self.nr + 1)]
            gross, less, per = _totals(tickets)
            record = {"kind": "report", "shop": self.shop, "till": self.till, "nr": self.report_nr + 1,
                      "t": Tag(1, now), "from": Tag(1, min(self.opened if tickets else now, now)), "to": Tag(1, now),
                      "count": len(tickets), "gross": gross, "less": less, "net": gross - less, "rates": per,
                      "head": self.head}
            if tickets:
                record.update(first=self.closed + 1, last=self.nr, sig8=sig8(decode(self.forms[self.nr])[1]))
            _check_report(record)
            text = _to_text(record)
            self._write(record, seal(text), _check_report)
            return text

    def ticket(self, nr):
        """A stored registration in its signed form, and what was refunded on it since."""
        with self._lock:
            self._catch_up()
            form = self.forms.get(nr)
            if form is None:
                raise TillError("there is no registration with this number in the book")
            return {"form": form, "refunded": self.back.get(nr, 0)}

    def report(self, nr=None):
        with self._lock:
            self._catch_up()
            form = self.reports.get(self.report_nr if nr is None else nr)
            if form is None:
                raise TillError("there is no report with this number in the book")
            return form

    def day(self, first, last):
        with self._lock:
            self._catch_up()
            if not (_int(first, 1, self.nr) and _int(last, first, self.nr)) or last - first >= MAX_DAY:
                raise TillError(f"give the first and the last number of at most {MAX_DAY} registrations in the book")
            return [self.forms[n] for n in range(first, last + 1)]


_LINE = "{ref: text<1..32>, qty: num<0..1000000>, amount: int<-99999999..99999999>, rate: 0|6|12|21}"


def add_till_tools(host, till):
    """Give a ToolHost the tools of one till: till.sell, till.refund and till.close register, and
    book.ticket, book.report and book.day read. Each is a tool of its own, so a right can cover
    selling without refunding (SPEC §5.2), a refund can ask for a second signature (§5.10), and
    a bookkeeper's right on "book.*" reads and nothing else. The names are fixed: a ticket is
    checked against the call that made it. One host serves one till."""
    from .bridge import ToolFailure, _AxlValue

    if till.key != host.signer.public:
        raise TillError("the till's key is not the key this host signs with")
    if "till.sell" in host.tools:
        raise TillError("this host already serves a till")
    prefix, read = "till.", "book."

    def tool(fn):
        def run(a, _caller=None, seal=None):
            try:
                return _AxlValue(fn(a, (lambda record: seal(_AxlValue(record))) if seal else None))
            except TillError as e:
                raise ToolFailure(str(e)) from None
        return run

    def forms(found):
        return ["b64:" + b64e(f) for f in found]

    host.add_tool(prefix + "sell", "Register a sale. A line's amount is its total in whole cents with VAT; a "
                  "discount is a line with a negative amount. Ask for meta.rcpt: the answer and its receipt are "
                  "the ticket.",
                  "{lines: list<" + _LINE + ", 1..64>}", tool(lambda a, seal: till.sell(a["lines"], seal)), seal=True)
    host.add_tool(prefix + "refund", "Take back lines of an earlier sale, by its number. Amounts above zero.",
                  "{nr: int<1..99999999>, lines: list<" + _LINE + ", 1..64>}",
                  tool(lambda a, seal: till.refund(a["nr"], a["lines"], seal)), seal=True)
    host.add_tool(prefix + "close", "Close the day: the signed report over every registration since the last one.",
                  "{}", tool(lambda a, seal: till.close(seal)), seal=True)
    def report(a, _):
        form = till.report(a.get("nr"))
        r = decode(form)[0]
        return {"form": "b64:" + b64e(form), **{k: r[k] for k in ("nr", "count", "first", "last") if k in r}}

    host.add_tool(read + "ticket", "A registration in its signed form, and the cents refunded on it since.",
                  "{nr: int<1..99999999>}",
                  tool(lambda a, _: (lambda t: {"form": "b64:" + b64e(t["form"]), "refunded": t["refunded"]})(
                      till.ticket(a["nr"]))))
    host.add_tool(read + "report", "A daily report in its signed form, with its number and the numbers of the "
                  "registrations it covers. Without nr: the last one.", "{nr?: int<1..99999999>}", tool(report))
    host.add_tool(read + "day", f"The signed forms of the registrations first to last, at most {MAX_DAY}.",
                  "{first: int<1..99999999>, last: int<1..99999999>}",
                  tool(lambda a, _: {"forms": forms(till.day(a["first"], a["last"]))}))


# ---- claims: the office that repays or books a ticket --------------------------------------

def add_claim_tools(host, tills, work, prefix="exp."):
    """Give a ToolHost the tool that takes a ticket in.

    tills: {till's public key: the shop's VAT number}: the tills this office trusts, and for
           which shop each one may sign.
    work:  a followup.Worklist with EXPENSE_FLOW. A ticket is kept under shop, till and number,
           so the same ticket handed in again, by anyone, in any session, changes nothing."""
    from .bridge import ToolFailure, _AxlValue

    def claim(a, caller=None):
        try:
            form = b64d(a["ticket"])
            if not 0 < len(form) <= MAX_FORM:
                raise TillError(f"a signed form is 1 to {MAX_FORM} bytes")
            item = decode(form)
            by = decode(item[1]).get("by") if isinstance(item, list) and len(item) == 2 else None
            if not isinstance(by, bytes) or by not in tills:
                raise TillError("this ticket was not signed by a till this office knows")
            got = verify_ticket(form, by)
        except TillError as e:
            raise ToolFailure(str(e)) from None
        except (CBORError, VolmandaatError, TypeError, ValueError, AttributeError, IndexError, RecursionError):
            raise ToolFailure("this is not a signed form of a till") from None
        record = got["record"]
        if record["shop"] != tills[by]:
            raise ToolFailure("this till signed for another shop than the one it belongs to")
        if record["kind"] != "sale":
            raise ToolFailure("a refund is not a claim")
        key = f"{record['shop']}/{record['till']}/{record['nr']}"
        data = {"total": record["total"], "sig8": got["sig8"], "t": record["t"][2:], "rows": got["rows"]}
        try:
            if a.get("note"):
                data["note"] = a["note"]
            seen = work.add(key, f"ticket {record['nr']} of {record['shop']}", data, who=caller)
        except ValueError as e:
            raise ToolFailure(str(e)) from None
        out = {"key": key, "new": seen["new"], "state": seen["state"], "total": record["total"], "t": record["t"],
               "sig8": got["sig8"], "rows": got["rows"], "lines": record["lines"]}
        if not seen["new"]:
            first = work.get(key)["history"][0]
            out["first"] = {k: first[k] for k in ("t", "who") if k in first}
            if set(seen["differs"]) - {"note"}:
                out["clash"] = True   # two different tickets carry one number: the till is not to be trusted
        return _AxlValue(out)

    host.add_tool(prefix + "claim", "Hand in a signed till ticket. It is checked against the tills this office "
                  "knows and kept under shop, till and number. new is false when it was handed in before: first "
                  "says when and by whom. rows: one booking row per VAT rate, in cents.",
                  "{ticket: bytes, note?: text<0..200>}", claim, caller=True)


# ---- for people -------------------------------------------------------------------------------

_WORDS = {
    "en": {"sale": "TICKET", "refund": "REFUND", "report": "DAILY REPORT", "of": "of ticket", "total": "TOTAL",
           "vat": "VAT", "base": "base", "sig": "signature", "count": "registrations", "gross": "lines",
           "less": "discounts and refunds", "net": "net takings"},
    "nl": {"sale": "KASTICKET", "refund": "TERUGBETALING", "report": "DAGRAPPORT", "of": "van ticket",
           "total": "TOTAAL", "vat": "btw", "base": "maatstaf", "sig": "handtekening", "count": "registraties",
           "gross": "artikelen", "less": "kortingen en terugbetalingen", "net": "netto-omzet"},
    "fr": {"sale": "TICKET DE CAISSE", "refund": "REMBOURSEMENT", "report": "RAPPORT JOURNALIER", "of": "du ticket",
           "total": "TOTAL", "vat": "TVA", "base": "base", "sig": "signature", "count": "enregistrements",
           "gross": "articles", "less": "remises et remboursements", "net": "chiffre net"},
}


def _euro(cents):
    return f"{'-' if cents < 0 else ''}{abs(cents) // 100},{abs(cents) % 100:02d}"


def render(checked, lang="en"):
    """A checked ticket or report as a person reads it on paper. References are the shop's own
    text: this is for a screen or a printer, not for a model."""
    w, r = _WORDS.get(lang, _WORDS["en"]), checked["record"]
    out = [f"{w[r['kind']]} {r['nr']:04d}   {r['shop']}   {r['till']}", r["t"][2:].replace("T", " ").rstrip("Z") + " UTC"]
    if r["kind"] == "report":
        out += [f"{w['count']}: {r['count']}" + (f" ({r['first']:04d}-{r['last']:04d})" if r["count"] else ""),
                f"{w['gross']:<32}{_euro(r['gross']):>10}", f"{w['less']:<32}{_euro(-r['less']):>10}",
                f"{w['net']:<32}{_euro(r['net']):>10}"]
    else:
        if r["kind"] == "refund":
            out.append(f"{w['of']} {r['of']:04d}")
        for ref, qty, amount, rate in r["lines"]:
            text = "".join(c if c.isprintable() else "?" for c in ref["$untrusted"])
            out.append(f"{qty:>5} x {text[:20]:<20} {rate:>2}% {_euro(amount):>10}")
        out.append(f"{w['total']:<32}{_euro(r['total']):>10}")
    for row in checked["rows"]:
        out.append(f"  {w['vat']} {row['rate']:>2}%  {w['base']} {_euro(row['base']):>10}  {w['vat']} {_euro(row['vat']):>9}")
    out.append(f"{w['sig']}: ...{checked['sig8']}")
    return "\n".join(out)


def _bytes_arg(text):
    text = "".join(text.split())
    try:
        return bytes.fromhex(text)
    except ValueError:
        return b64d(text[4:] if text.startswith("b64:") else text)


_SAY = {
    "en": ("The till signs a sale. This is what the customer takes along:",
           "bytes: it fits a code on the till's screen. Checked with the shop's key only:",
           "One digit changed (12,95 becomes 72,95):", "A ticket a model made up, signed with another key:",
           "The expense desk takes the real ticket in:", "The same ticket handed in again:",
           "The till closes the day. The bookkeeper's assistant may read and nothing else:",
           "It tries to register a sale itself:", "refused", "accepted", "first handed in at",
           "the registrations add up to the report, none is missing", "not counted again"),
    "nl": ("De kassa tekent een verkoop. Dit neemt de klant mee:",
           "bytes: het past in een code op het scherm van de kassa. Nagekeken met alleen de sleutel van de winkel:",
           "Eén cijfer veranderd (12,95 wordt 72,95):", "Een ticket dat een model verzon, getekend met een andere sleutel:",
           "De onkostendienst neemt het echte ticket aan:", "Hetzelfde ticket opnieuw ingediend:",
           "De kassa sluit de dag af. De assistent van de boekhouder mag lezen en niets anders:",
           "Hij probeert zelf een verkoop te registreren:", "geweigerd", "aanvaard", "eerst ingediend op",
           "de registraties tellen op tot het rapport, er ontbreekt er geen", "telt niet opnieuw"),
    "fr": ("La caisse signe une vente. Voici ce que le client emporte :",
           "octets : cela tient dans un code sur l'écran de la caisse. Vérifié avec la seule clé du magasin :",
           "Un chiffre changé (12,95 devient 72,95) :", "Un ticket inventé par un modèle, signé avec une autre clé :",
           "Le service des notes de frais reçoit le vrai ticket :", "Le même ticket remis une seconde fois :",
           "La caisse clôture la journée. L'assistant du comptable peut lire et rien d'autre :",
           "Il essaie d'enregistrer lui-même une vente :", "refusé", "accepté", "remis d'abord le",
           "les enregistrements correspondent au rapport, il n'en manque aucun", "pas compté une seconde fois"),
}
DEMO_LINES = [{"ref": "Boormachine 18 V", "qty": 1, "amount": 8995, "rate": 21},
              {"ref": "Schroeven 4x40", "qty": 2, "amount": 1295, "rate": 21},
              {"ref": "Vakblad", "qty": 1, "amount": 695, "rate": 6}]


def demo(lang="en", out=None):
    """A shop, a customer, an expense desk and a bookkeeper on this machine. Returns 0 when every
    step went as it should."""
    from .bridge import ToolHost
    from .followup import Worklist
    from .token import Signer, issue

    say = _SAY.get(lang, _SAY["en"])
    owner, device, cashier, books, office_owner, office_dev, employee, forger = (Signer() for _ in range(8))
    exp = int(time.time()) + 3600
    shop = ToolHost(device, owner.public, name="till")
    add_till_tools(shop, Till("BE0123456749", "K1", device.public))
    office = ToolHost(office_dev, office_owner.public, name="office")
    add_claim_tools(office, {device.public: "BE0123456749"}, Worklist(flow=EXPENSE_FLOW))
    fake_shop = ToolHost(forger, forger.public, name="fake")
    add_till_tools(fake_shop, Till("BE0123456749", "K1", forger.public))

    class Conn:
        def __init__(self, key):
            self.peer_key = key

    ids = iter(range(1, 100))

    def ask(host, who, token, to, args, **meta):
        msg = {"v": 1, "op": "call", "id": next(ids), "to": to, "args": args, "cap": {"chain": ["b64:" + b64e(token)]}}
        if meta:
            msg["meta"] = meta
        return host.handle(Conn(who.public), msg)

    def show(text=""):
        print(text, file=out or sys.stdout)

    def signed(reply):
        return pack(reply["res"], b64d(reply["meta"]["rcpt"][4:]))

    sell = issue(owner, cashier.public, "till.*", ["call"], exp, rsc=device.public)
    read = issue(owner, books.public, "book.*", ["call"], exp, rsc=device.public)
    hand = issue(office_owner, employee.public, "exp.claim", ["call"], exp, rsc=office_dev.public)

    form = signed(ask(shop, cashier, sell, "till.sell", {"lines": DEMO_LINES}, rcpt=True))
    show(say[0] + "\n\n" + render(verify_ticket(form, device.public), lang) + "\n")
    show(f"{len(form)} {say[1]} {say[9]}\n")
    bent = decode(form)
    bent[0]["lines"][1][2], bent[0]["total"] = 7295, bent[0]["total"] + 6000
    try:
        verify_ticket(encode(bent), device.public)
        ok = False
    except TillError as e:
        ok = True
        show(f"{say[2]} {say[8]} ({e})")
    fake = signed(ask(fake_shop, forger, issue(forger, forger.public, "till.*", ["call"], exp), "till.sell",
                      {"lines": [{"ref": "Diner", "qty": 1, "amount": 18500, "rate": 12}]}, rcpt=True))
    made_up = ask(office, employee, hand, "exp.claim", {"ticket": "b64:" + b64e(fake)})
    ok &= made_up["op"] == "error"
    show(f"{say[3]} {say[8]} ({made_up.get('err', {}).get('msg')})\n")
    first = ask(office, employee, hand, "exp.claim", {"ticket": "b64:" + b64e(form)})
    again = ask(office, employee, hand, "exp.claim", {"ticket": "b64:" + b64e(form)})
    ok &= first["op"] == "result" and first["res"]["new"] and again["op"] == "result" and not again["res"]["new"]
    show(f"{say[4]} {say[9]}; " + "; ".join(f"{r['rate']}%: {_euro(r['base'])} + {_euro(r['vat'])}"
                                             for r in first["res"]["rows"]))
    show(f"{say[5]} {say[12]} ({say[10]} {again['res']['first']['t'][2:]})\n")
    ask(shop, cashier, sell, "till.close", {})
    plan = {"steps": [{"to": "book.report", "args": {}, "as": "r"},
                      {"to": "book.day", "args": {"first": "@r.first", "last": "@r.last"}, "as": "d"}],
            "return": {"report": "@r.form", "forms": "@d.forms"}}
    day = ask(shop, books, read, "axl.plan", plan)["res"]             # the whole day in one message
    whole = verify_day(b64d(day["report"][4:]), [b64d(f[4:]) for f in day["forms"]], device.public)
    show(say[6] + "\n\n" + render(whole, lang) + f"\n-> {say[11]}\n")
    tried = ask(shop, books, read, "till.sell", {"lines": DEMO_LINES})
    ok &= tried["op"] == "error" and whole["tickets"] == 1
    show(f"{say[7]} {say[8]} ({tried.get('err', {}).get('code')})")
    return 0 if ok else 1


def main(argv=None):
    """volmandaat ticket demo [--lang nl|fr]
    volmandaat ticket check <signed form, hex or base64url> --key <the till's public key> [--lang nl|fr]"""
    argv = list(sys.argv[1:] if argv is None else argv)
    try:  # a console that cannot show a character must not stop the command
        sys.stdout.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass
    lang = "en"
    if "--lang" in argv[:-1]:
        i = argv.index("--lang")
        lang, argv = argv[i + 1], argv[:i] + argv[i + 2:]
    if argv[:1] == ["demo"] and len(argv) == 1:
        return demo(lang)
    if argv[:1] == ["check"] and len(argv) == 4 and argv[2] == "--key":
        try:
            form, key = _bytes_arg(argv[1]), _bytes_arg(argv[3])
            kind = decode(form)[0].get("kind") if form[:1] == b"\x82" else None
            print(render((verify_report if kind == "report" else verify_ticket)(form, key), lang))
            return 0
        except (TillError, VolmandaatError, CBORError, ValueError, TypeError, AttributeError, IndexError) as e:
            print(f"volmandaat ticket: {e if isinstance(e, TillError) else 'this is not a signed form of a till'}", file=sys.stderr)
            return 1
    print("volmandaat ticket: give demo, or check <signed form> --key <the till's public key>\n\n    "
          + main.__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
