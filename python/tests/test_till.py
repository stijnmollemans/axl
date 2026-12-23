"""The till (intent 0007): a ticket and a daily report that prove themselves."""
import os
import subprocess
import sys
import time

import pytest

from _office import Caller, _Conn
from volmandaat import message as m
from volmandaat.cbor import Tag, decode, encode
from volmandaat.followup import Worklist
from volmandaat.bridge import ToolHost
from volmandaat.guard import approve, make_receipt, verify_receipt
from volmandaat.message import UNTRUSTED_TAG
from volmandaat.till import (DEMO_LINES, EXPENSE_FLOW, MAX_DAY, MAX_FORM, START, Till, TillError, add_claim_tools,
                      add_till_tools, call_of, demo, head, main, pack, render, rows, sig8, verify_day, verify_report,
                      verify_ticket)
from volmandaat.token import Signer, issue

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOP = "BE0123456749"
BREAD = {"ref": "Brood wit groot", "qty": 1, "amount": 285, "rate": 6}
DRILL = {"ref": "Boormachine 18 V", "qty": 1, "amount": 8995, "rate": 21}
SCREWS = {"ref": "Schroeven 4x40", "qty": 2, "amount": 1295, "rate": 21}
OFF = {"ref": "Korting klantenkaart", "qty": 1, "amount": -500, "rate": 21}


def sealer(signer, caller=None):
    """What ToolHost hands a sealed tool: the receipt (SPEC 5.12) of the call that makes this record."""
    return lambda record: make_receipt(signer, caller or signer.public, *call_of(record), record)


def resign(till, record):
    """Sign a record (wire form) as this till's key would, whatever is in it."""
    text = m._to_text(record)
    try:
        return encode([record, till.seal(text)])
    except (KeyError, TypeError, ValueError, AttributeError):       # too broken to say which call made it
        return encode([record, make_receipt(till.device, till.device.public, "till.sell", {}, text)])


class Clock:
    def __init__(self, now=1797850000):     # 2026-12-21
        self.now = now

    def __call__(self):
        self.now += 60
        return self.now


@pytest.fixture
def shop(tmp_path):
    """A till with a book on disk, used without a host."""
    device = Signer()
    till = Till(SHOP, "K1", device.public, str(tmp_path / "till.book"), clock=Clock())
    till.device, till.seal = device, sealer(device)
    return till


def form_of(till, record):
    return till.ticket(record["nr"])["form"]


# ---- the signed form ------------------------------------------------------------------------

def test_a_ticket_is_checked_with_the_tills_key_and_nothing_else(shop):
    record = shop.sell([DRILL, SCREWS, BREAD], shop.seal)
    form = form_of(shop, record)
    got = verify_ticket(form, shop.device.public)
    assert got["record"] == record and record["total"] == 8995 + 1295 + 285 and record["nr"] == 1
    assert got["rows"] == [{"rate": 6, "incl": 285, "base": 269, "vat": 16},
                           {"rate": 21, "incl": 10290, "base": 8504, "vat": 1786}]
    assert got["sig8"] == sig8(decode(form)[1]) and len(got["sig8"]) == 8 and got["head"] == head(form)
    # the receipt inside is an ordinary receipt of SPEC 5.12: anyone's verify_receipt accepts it
    verify_receipt(decode(form)[1], shop.device.public, res=record)
    # every text the shop chose is outside data, also in the signed bytes
    assert record["lines"][0][0] == {"$untrusted": "Boormachine 18 V"}
    assert decode(form)[0]["lines"][0][0] == Tag(UNTRUSTED_TAG, "Boormachine 18 V")


def test_sizes_quoted_in_the_guides(shop):
    """docs/till.md, kassa.md, caisse.md: a ticket of three lines is 403 bytes, of one line 361."""
    three = form_of(shop, shop.sell(DEMO_LINES, shop.seal))
    one = form_of(shop, shop.sell([BREAD], shop.seal))
    assert (len(three), len(one)) == (403, 361)
    report = shop.close(shop.seal)
    assert len(shop.report()) == 416 and report["count"] == 2 and len(decode(three)[1]) == 246   # the receipt
    # the largest sale in plain letters fits; one that does not is refused before anything is signed
    long = {"ref": "x" * 32, "qty": 1.5, "amount": 99999999, "rate": 21}
    assert len(form_of(shop, shop.sell([long] * 64, shop.seal))) == 3351 < MAX_FORM
    signed = []
    with pytest.raises(TillError, match="too large for one signed form"):
        shop.sell([dict(long, ref="\u20ac" * 32)] * 64, lambda record: signed.append(record))
    assert shop.nr == 3 and not signed


def test_numbers_quoted_from_the_scenario():
    """The guides, the site and the changelog: 41 registrations of a day in one message of 15,679 bytes."""
    sys.path.insert(0, os.path.join(ROOT, "examples"))
    import scenarios
    assert scenarios.till_ticket()["numbers"] == {
        "ticket_bytes": 403, "accounts_needed": 0, "registrations": 41, "bookkeeper_messages": 1, "day_bytes": 15679,
        "report_bytes": 420, "claims_refused": 3, "net_takings_eur": 452.95}


def test_one_changed_byte_anywhere_is_noticed(shop):
    form = form_of(shop, shop.sell([DRILL, BREAD], shop.seal))
    for i in range(len(form)):
        bent = bytearray(form)
        bent[i] ^= 1
        with pytest.raises(TillError):
            verify_ticket(bytes(bent), shop.device.public)
    for cut in (form[:-1], form + b"\x00", b"", b"\x82\xa0\x40", encode([1, 2]), encode({"a": 1}), b"\xff" * 50,
                b"\x98\x02" + form[1:]):                              # the same items, written the long way
        with pytest.raises(TillError):
            verify_ticket(cut, shop.device.public)
    with pytest.raises(TillError, match="at most 4096|1 to 4096"):
        verify_ticket(form + bytes(MAX_FORM), shop.device.public)
    with pytest.raises(TillError):
        verify_ticket(form.hex(), shop.device.public)                # text is not bytes


def test_a_ticket_of_another_signer_is_refused(shop):
    form = form_of(shop, shop.sell([DRILL], shop.seal))
    with pytest.raises(TillError, match="signature does not hold"):
        verify_ticket(form, Signer().public)
    # a model can draw a ticket; it cannot sign one. Here the forger even copies the record.
    forger = Signer()
    record = m._to_text(decode(form)[0])
    fake = pack(record, sealer(forger)(record))
    with pytest.raises(TillError, match="signature does not hold"):
        verify_ticket(fake, shop.device.public)
    assert verify_ticket(fake, forger.public)["record"] == record     # only under the forger's own key


def signed_by_a_broken_till(till, change):
    """A record the till's key did sign, with something in it that a correct till never writes."""
    record = decode(form_of(till, till.sell([DRILL, BREAD], till.seal)))[0]
    record.update(change)
    return resign(till, record)


@pytest.mark.parametrize("change, words", [
    ({"total": 1}, "do not add up"), ({"shop": "BE0123456789"}, "VAT number"), ({"shop": "be 0123"}, "VAT number"),
    ({"till": "K 1"}, "name"), ({"nr": 0}, "number"), ({"t": 5}, "time"), ({"prev": b"short"}, "link"),
    ({"lines": [], "total": 0}, "1 to 64"), ({"lines": [[Tag(UNTRUSTED_TAG, "x"), 1, 5, 21]] * 65, "total": 325}, "1 to 64"),
    ({"lines": [["plain text", 1, 5, 21]], "total": 5}, "outside data"),
    ({"kind": "refund", "nr": 2, "of": 2, "lines": [[Tag(UNTRUSTED_TAG, "x"), 1, -5, 21]], "total": -5}, "names an earlier sale"),
    ({"kind": "refund", "nr": 2, "of": 1, "lines": [[Tag(UNTRUSTED_TAG, "x"), 1, 5, 21]], "total": 5}, "names an earlier sale"),
    ({"lines": [[Tag(UNTRUSTED_TAG, "x"), 1, 5, 20]], "total": 5}, "rate"),
    ({"lines": [[Tag(UNTRUSTED_TAG, "x"), 1, 0, 21]], "total": 0}, "not zero"),
    ({"lines": [[Tag(UNTRUSTED_TAG, "x"), 0, 5, 21]], "total": 5}, "quantity"),
    ({"lines": [[Tag(UNTRUSTED_TAG, "x\n"), 1, 5, 21]], "total": 5}, "reference"),
    ({"lines": [[Tag(UNTRUSTED_TAG, "x"), 1, 5.0, 21]], "total": 5}, "whole cents"),
    ({"lines": [[Tag(UNTRUSTED_TAG, "x"), 1, -5, 21]], "total": -5}, "below zero"),
    ({"kind": "gift"}, "not a sale"), ({"extra": 1}, "exactly the fields"), ({"kind": "refund"}, "exactly the fields"),
])
def test_a_signed_ticket_must_still_make_sense(shop, change, words):
    with pytest.raises(TillError, match=words):
        verify_ticket(signed_by_a_broken_till(shop, change), shop.device.public)


def test_vat_per_rate_is_rounded_half_up_once():
    assert rows([["a", 1, 105, 6], ["b", 1, 1, 6], ["c", 1, 121, 21], ["d", 1, 999, 0], ["e", 1, 112, 12]]) == [
        {"rate": 0, "incl": 999, "base": 999, "vat": 0}, {"rate": 6, "incl": 106, "base": 100, "vat": 6},
        {"rate": 12, "incl": 112, "base": 100, "vat": 12}, {"rate": 21, "incl": 121, "base": 100, "vat": 21}]
    assert rows([["a", 1, 53, 6]]) == [{"rate": 6, "incl": 53, "base": 50, "vat": 3}]            # 3.0 exactly
    assert rows([["a", 1, 9, 6]]) == [{"rate": 6, "incl": 9, "base": 8, "vat": 1}]               # 0.509 goes up
    assert rows([["a", 1, -121, 21]]) == [{"rate": 21, "incl": -121, "base": -100, "vat": -21}]  # a refund mirrors
    assert rows([["a", 1, 265, 6]])[0]["vat"] == 15 and rows([["a", 1, -265, 6]])[0]["vat"] == -15


# ---- the book -------------------------------------------------------------------------------

def test_numbers_run_without_a_gap_and_each_registration_names_the_one_before(shop):
    a = shop.sell([BREAD], shop.seal)
    b = shop.sell([DRILL, OFF], shop.seal)
    c = shop.refund(2, [dict(DRILL, amount=8495)], shop.seal)
    assert [r["nr"] for r in (a, b, c)] == [1, 2, 3] and b["total"] == 8495 and c["total"] == -8495
    assert a["prev"] == "b64:" + m.b64e(START)
    assert b["prev"] == "b64:" + m.b64e(head(form_of(shop, a))) and c["prev"] == "b64:" + m.b64e(head(form_of(shop, b)))
    assert c["kind"] == "refund" and c["of"] == 2 and shop.ticket(2)["refunded"] == 8495
    with pytest.raises(TillError, match="no registration"):
        shop.ticket(4)


@pytest.mark.parametrize("lines, words", [
    ([], "1 to 64"), ([BREAD] * 65, "1 to 64"), ("x", "1 to 64"), (["x"], "object"),
    ([dict(BREAD, ref="")], "without control"), ([dict(BREAD, ref="a\x00b")], "without control"),
    ([dict(BREAD, ref="x" * 33)], "without control"), ([dict(BREAD, ref=5)], "without control"), ([dict(BREAD, amount=0)], "not zero"), ([dict(BREAD, amount=2.5)], "whole cents"),
    ([dict(BREAD, amount=10 ** 8)], "whole cents"), ([dict(BREAD, amount=True)], "whole cents"),
    ([dict(BREAD, rate=20)], "rate"), ([dict(BREAD, rate=6.0)], "rate"), ([dict(BREAD, qty=0)], "quantity"),
    ([{"ref": "Brood", "amount": 285, "rate": 6}], "quantity"),
    ([dict(BREAD, qty=float("inf"))], "quantity"), ([dict(BREAD, qty="2")], "quantity"),
    ([BREAD, dict(OFF, amount=-286)], "below zero"),
])
def test_a_sale_that_makes_no_sense_is_not_registered(shop, lines, words):
    with pytest.raises(TillError, match=words):
        shop.sell(lines, shop.seal)
    assert shop.nr == 0 and not os.path.exists(shop.path)


def test_a_refund_takes_back_only_what_a_sale_still_holds(shop):
    shop.sell([DRILL, SCREWS, OFF], shop.seal)                       # 1: 89,95 + 12,95 - 5,00 = 97,90
    shop.sell([BREAD], shop.seal)                                     # 2
    for nr, lines, words in ((9, [SCREWS], "no sale"), (2, [SCREWS], "more of a reference"),
                             (1, [dict(SCREWS, amount=1296)], "more of a reference"),
                             (1, [dict(SCREWS, rate=6)], "more of a reference"),
                             (1, [dict(SCREWS, amount=-5)], "whole cents")):
        with pytest.raises(TillError, match=words):
            shop.refund(nr, lines, shop.seal)
    shop.refund(1, [dict(SCREWS, amount=1000)], shop.seal)            # 3
    with pytest.raises(TillError, match="more of a reference"):
        shop.refund(1, [dict(SCREWS, amount=296)], shop.seal)
    shop.refund(1, [dict(SCREWS, amount=295)], shop.seal)             # 4: the rest of the screws
    with pytest.raises(TillError, match="more than was paid"):       # the discount was never paid
        shop.refund(1, [DRILL], shop.seal)
    shop.refund(1, [dict(DRILL, amount=8495)], shop.seal)             # 5
    with pytest.raises(TillError, match="no sale"):                  # a refund cannot be refunded
        shop.refund(3, [dict(SCREWS, amount=1)], shop.seal)
    assert shop.ticket(1)["refunded"] == 9790 and shop.nr == 5


def test_the_book_is_read_back_and_proves_itself(shop, tmp_path):
    shop.sell([DRILL, SCREWS], shop.seal)
    shop.refund(1, [SCREWS], shop.seal)
    shop.close(shop.seal)
    shop.sell([BREAD], shop.seal)
    shop.close(shop.seal)
    lines = open(shop.path, "rb").read().splitlines()
    assert len(lines) == 5
    again = Till(SHOP, "K1", shop.device.public, shop.path)
    assert (again.nr, again.report_nr, again.closed, again.head) == (3, 2, 3, shop.head)
    assert again.forms == shop.forms and again.reports == shop.reports and again.ticket(1)["refunded"] == 1295
    with pytest.raises(TillError, match="more of a reference"):      # what was refunded stays refunded
        again.refund(1, [SCREWS], sealer(shop.device))
    assert again.sell([BREAD], sealer(shop.device))["nr"] == 4 and again.close(sealer(shop.device))["nr"] == 3

    def book(content, **kw):
        path = str(tmp_path / "copy.book")
        with open(path, "wb") as f:
            f.write(content)
        return Till(kw.get("shop", SHOP), kw.get("till", "K1"), kw.get("key", shop.device.public), path)

    assert book(b"\n".join(lines) + b"\n").nr == 3
    assert book(b"\n".join(lines) + b"\n" + lines[0][:40]).nr == 3     # a last line cut off by a crash
    # a line taken out, put in twice, swapped or changed; a report taken out shows at the next report
    changed = lines[3][:100] + (b"A" if lines[3][100:101] != b"A" else b"B") + lines[3][101:]
    for bad, at in ((lines[1:], 1), (lines[:1] + lines[2:], 2), ([lines[0], lines[0]], 2), ([lines[1], lines[0]], 1),
                    (lines[:2] + lines[3:], 4), (lines[:3] + [changed], 4), ([b"!!"], 1),
                    (lines[:4] + [lines[2]], 5)):
        with pytest.raises(TillError, match=f"does not prove itself at line {at}"):
            book(b"\n".join(bad) + b"\n")
    for kw in ({"key": Signer().public}, {"till": "K2"}, {"shop": "BE0428759497"}):
        with pytest.raises(TillError, match="does not prove itself at line 1"):
            book(b"\n".join(lines) + b"\n", **kw)


def test_a_book_with_a_refund_of_what_is_not_there_does_not_start(shop, monkeypatch):
    shop.sell([SCREWS], shop.seal)
    with monkeypatch.context() as broken:                              # a till whose refund check is gone
        broken.setattr(Till, "_refundable", lambda self, of, lines: None)
        shop.refund(1, [dict(SCREWS, amount=1000)], shop.seal)
        shop.refund(1, [dict(SCREWS, amount=1000)], shop.seal)
    with pytest.raises(TillError, match="does not prove itself at line 3"):
        Till(SHOP, "K1", shop.device.public, shop.path)


def test_nothing_is_registered_when_the_book_cannot_be_written(shop, tmp_path):
    shop.sell([BREAD], shop.seal)
    os.mkdir(tmp_path / "gone")
    shop.path = str(tmp_path / "gone")                                # a folder: opening it for writing fails
    with pytest.raises(TillError, match="could not be written; nothing was registered"):
        shop.sell([BREAD], shop.seal)
    assert shop.nr == 1 and shop.broken
    for attempt in (lambda: shop.sell([BREAD], shop.seal), lambda: shop.close(shop.seal),
                    lambda: shop.refund(1, [BREAD], shop.seal)):
        with pytest.raises(TillError, match="a person must look"):
            attempt()


def test_a_number_has_at_most_eight_positions(shop):
    shop.sell([BREAD], shop.seal)
    shop.nr = 99_999_999
    with pytest.raises(TillError, match="the book is full"):
        shop.sell([BREAD], shop.seal)
    record = decode(shop.forms[1])[0]
    with pytest.raises(TillError, match="number"):
        verify_ticket(resign(shop, dict(record, nr=100_000_000)), shop.device.public)


def test_a_till_wants_a_shop_and_a_name():
    key = Signer().public
    for shop_nr, name in (("BE0123456789", "K1"), ("x", "K1"), (SHOP, ""), (SHOP, "kassa een"), (SHOP, "K" * 17)):
        with pytest.raises(TillError):
            Till(shop_nr, name, key)
    assert Till("NL123456789B01", "kassa-1", key).shop == "NL123456789B01"   # other countries: the shape only


# ---- the daily report -----------------------------------------------------------------------

def test_the_daily_report_holds_what_the_decree_lists(shop):
    shop.sell([DRILL, SCREWS, OFF], shop.seal)
    shop.sell([BREAD, dict(BREAD, ref="Koffie", amount=320, rate=21)], shop.seal)
    shop.refund(1, [SCREWS], shop.seal)
    last = shop.ticket(3)["form"]
    r = shop.close(shop.seal)
    assert {k: r[k] for k in ("kind", "shop", "till", "nr", "first", "last", "count")} == {
        "kind": "report", "shop": SHOP, "till": "K1", "nr": 1, "first": 1, "last": 3, "count": 3}
    assert (r["gross"], r["less"], r["net"]) == (8995 + 1295 + 285 + 320, 500 + 1295, 9100)
    assert r["rates"] == {"6": 285, "21": 8995 - 500 + 320} and sum(r["rates"].values()) == r["net"]
    assert r["sig8"] == sig8(decode(last)[1]) and r["head"] == "b64:" + m.b64e(head(last))
    assert r["from"] < r["to"] == r["t"]                               # the period: first registration to closing
    got = verify_report(shop.report(), shop.device.public)
    assert got["record"] == r and got["rows"] == [{"rate": 6, "incl": 285, "base": 269, "vat": 16},
                                                  {"rate": 21, "incl": 8815, "base": 7285, "vat": 1530}]
    # the next day starts where this one stopped; a day without a sale still gets its report
    empty = shop.close(shop.seal)
    assert (empty["nr"], empty["count"], empty["net"], empty["rates"]) == (2, 0, 0, {}) and "first" not in empty
    assert empty["head"] == r["head"] and verify_day(shop.report(), [], shop.device.public)["tickets"] == 0
    shop.sell([BREAD], shop.seal)
    third = shop.close(shop.seal)
    assert (third["nr"], third["first"], third["last"]) == (3, 4, 4) and shop.report(1) == shop.reports[1]
    with pytest.raises(TillError, match="no report"):
        shop.report(9)
    with pytest.raises(TillError, match="not a sale or a refund"):
        verify_ticket(shop.report(), shop.device.public)
    with pytest.raises(TillError, match="not a daily report"):
        verify_report(shop.ticket(1)["form"], shop.device.public)


def test_the_bookkeeper_sees_a_missing_an_added_or_a_changed_registration(shop):
    shop.sell([DRILL], shop.seal)
    shop.close(shop.seal)
    yesterday = verify_report(shop.report(), shop.device.public)["record"]
    for lines in ([BREAD], [SCREWS, OFF], [BREAD, DRILL]):
        shop.sell(lines, shop.seal)
    shop.refund(3, [dict(SCREWS, amount=795)], shop.seal)
    shop.close(shop.seal)
    report, forms, key = shop.report(), shop.day(2, 5), shop.device.public
    before = m.b64d(yesterday["head"][4:])
    assert verify_day(report, forms, key, before)["tickets"] == 4 and verify_day(report, forms, key)["tickets"] == 4
    for bad, words in ((forms[:-1], "another number"), (forms + [shop.ticket(1)["form"]], "another number"),
                       ([forms[0], forms[2], forms[1], forms[3]], "missing, added or out of order"),
                       ([shop.ticket(1)["form"]] + forms[1:], "missing, added or out of order"),
                       (forms[:3] + [shop.report(1)], "not a sale or a refund")):
        with pytest.raises(TillError, match=words):
            verify_day(report, bad, key, before)
    with pytest.raises(TillError, match="does not name the one before"):
        verify_day(report, forms, key, bytes(16))                      # yesterday ended elsewhere
    with pytest.raises(TillError, match="signature does not hold"):
        verify_day(report, forms, Signer().public)
    # a second book with the same numbers and other content: its forms verify, the chain does not
    other = Till(SHOP, "K1", key, clock=Clock())
    other.sell([DRILL], shop.seal)
    other.close(shop.seal)
    for lines in ([BREAD], [SCREWS], [BREAD, DRILL]):                  # the discount of ticket 3 left out
        other.sell(lines, shop.seal)
    swapped = [forms[0], other.ticket(3)["form"], forms[2], forms[3]]
    with pytest.raises(TillError, match="does not name the one before|do not add up to the report"):
        verify_day(report, swapped, key, before)


def test_a_report_the_till_signed_must_still_add_up(shop):
    shop.sell([DRILL], shop.seal)
    shop.close(shop.seal)
    good, forms, key = decode(shop.report())[0], shop.day(1, 1), shop.device.public
    # sums that agree with each other and not with the registrations; another end; another signature
    for change, words in (({"gross": 9995, "net": 9995, "rates": {"21": 9995}}, "do not add up to the report"),
                          ({"gross": 9995, "less": 1000}, "do not add up to the report"),
                          ({"head": bytes(16)}, "does not end at the last registration"),
                          ({"sig8": "00000000"}, "another signature than the last registration")):
        bad = dict(good, **change)
        with pytest.raises(TillError, match=words):
            verify_day(resign(shop, bad), forms, key)
    assert verify_day(shop.report(), forms, key)["tickets"] == 1
    for change, words in (({"net": 1}, "sums"), ({"rates": {"21": 1}}, "rates"), ({"rates": {"7": 8995}}, "rates"),
                          ({"last": 5}, "does not name"), ({"sig8": "zz"}, "does not name"), ({"head": b"x"}, "malformed"),
                          ({"from": Tag(1, good["t"].value + 5)}, "period"), ({"count": 0}, "exactly the fields"),
                          ({"gross": -1, "net": -1}, "sums")):
        bad = dict(good, **change)
        with pytest.raises(TillError, match=words):
            verify_report(resign(shop, bad), shop.device.public)


# ---- the tools, and who may do what ---------------------------------------------------------

@pytest.fixture
def counter(tmp_path):
    """A shop's till as a door: the owner, a cashier, a manager, the bookkeeper's assistant."""
    owner, device, manager = Signer(), Signer(), Signer()
    host = ToolHost(device, owner.public, name="till", state=str(tmp_path / "state"))
    till = Till(SHOP, "K1", device.public, str(tmp_path / "till.book"))
    add_till_tools(host, till)

    class Counter:
        pass

    c = Counter()
    c.host, c.till, c.owner, c.device, c.manager, c.exp = host, till, owner, device, manager, int(time.time()) + 3600
    c.cashier = Caller(host, owner, "till.sell")
    c.books = Caller(host, owner, "book.report")
    return c


def grant(c, caller, to, **kw):
    token = issue(c.owner, caller.agent.public, to, ["call"], c.exp, rsc=c.device.public, **kw)
    caller.cap = {"chain": ["b64:" + m.b64e(token)]}
    return caller


def test_the_ticket_is_the_answer_and_its_receipt(counter):
    r = counter.cashier.call("till.sell", {"lines": [DRILL, BREAD]}, meta={"rcpt": True})
    form = pack(r["res"], m.b64d(r["meta"]["rcpt"][4:]))
    assert form == counter.till.forms[1]                               # the book holds the very receipt
    got = verify_ticket(form, counter.device.public)
    assert got["record"]["total"] == 9280 and abs(got["signed"] - time.time()) < 5
    verify_receipt(decode(form)[1], counter.device.public, "till.sell", {"lines": [DRILL, BREAD]}, r["res"],
                   counter.cashier.agent.public)                       # and names the call and the cashier
    # not asked for: registered and signed all the same; a retry with the same key registers nothing
    quiet = counter.cashier.call("till.sell", {"lines": [BREAD]})
    assert "meta" not in quiet and counter.till.nr == 2
    a = counter.cashier.call("till.sell", {"lines": [SCREWS]}, meta={"idem": "sale-3", "rcpt": True})
    b = counter.cashier.call("till.sell", {"lines": [SCREWS]}, meta={"idem": "sale-3", "rcpt": True})
    assert a["res"] == b["res"] and a["meta"]["rcpt"] == b["meta"]["rcpt"] and counter.till.nr == 3
    assert counter.cashier.call("till.sell", {"lines": [SCREWS]}, meta={"dry": True})["res"]["dry"] and counter.till.nr == 3
    # what the tool refuses comes back as tool_error and registers nothing
    for args in ({"lines": [dict(BREAD, ref="a\tb")]}, {"lines": [BREAD, dict(OFF, amount=-900)]}):
        assert counter.cashier.err("till.sell", args)["code"] == "tool_error"
    assert counter.cashier.err("till.sell", {"lines": []})["code"] == "invalid_args" and counter.till.nr == 3
    # a reference that looks like a time or like bytes is text all the same, and the ticket still checks
    odd = counter.cashier.call("till.sell", {"lines": [dict(BREAD, ref="~t:2026-12-21T10:00:00Z"), dict(BREAD, ref="~b64:AAAA")]},
                               meta={"rcpt": True})
    assert odd["res"]["lines"][0][0] == {"$untrusted": "t:2026-12-21T10:00:00Z"}
    assert verify_ticket(pack(odd["res"], m.b64d(odd["meta"]["rcpt"][4:])), counter.device.public)["record"]["nr"] == 4
    # a call that is not in the plain form a ticket is checked against registers nothing
    marked = counter.cashier.err("till.sell", {"lines": [dict(BREAD, ref={"$untrusted": "Brood"})]})
    assert marked["code"] == "tool_error" and "plain form" in marked["msg"] and counter.till.nr == 4


def test_each_right_covers_one_thing(counter):
    counter.cashier.res("till.sell", {"lines": [DRILL, SCREWS]})
    assert counter.cashier.err("till.refund", {"nr": 1, "lines": [SCREWS]})["code"] == "denied"
    assert counter.cashier.err("book.report", {})["code"] == "denied"
    assert counter.books.err("till.sell", {"lines": [BREAD]})["code"] == "denied"
    assert counter.books.err("till.close", {})["code"] == "denied" and counter.till.nr == 1
    # a refund asks for the manager's signature on exactly this refund (SPEC 5.10)
    desk = grant(counter, Caller(counter.host, counter.owner), "till.refund", apr={"k": counter.manager.public})
    args = {"nr": 1, "lines": [SCREWS]}
    assert desk.err("till.refund", args)["code"] == "approval_required" and counter.till.nr == 1

    def with_approval(what):
        ok = approve(counter.manager, "till.refund", what, desk.agent.public, counter.device.public, time.time() + 300)
        msg = {"v": 1, "op": "call", "id": 77, "to": "till.refund", "args": args, "cap": desk.cap,
               "ext": {"apr": ["b64:" + m.b64e(ok)]}, "meta": {"rcpt": True}}
        return counter.host.handle(_Conn(desk.agent.public), m.from_binary(m.to_binary(msg)))

    assert with_approval({"nr": 1, "lines": [DRILL]})["err"]["code"] == "approval_required"   # signed for another refund
    done = with_approval(args)
    assert done["res"]["kind"] == "refund" and done["res"]["total"] == -1295
    assert with_approval(args)["op"] == "error" and counter.till.nr == 2   # and there is nothing left to take back
    # the bookkeeper reads the report and, with a second right, the day
    closer = grant(counter, Caller(counter.host, counter.owner), "till.close")
    closed = closer.call("till.close", {}, meta={"rcpt": True})
    report = m.b64d(counter.books.res("book.report", {})["form"][4:])
    assert report == pack(closed["res"], m.b64d(closed["meta"]["rcpt"][4:])) == counter.till.report(1)
    assert counter.books.err("book.day", {"first": 1, "last": 2})["code"] == "denied"   # a right for the report only
    reader = grant(counter, Caller(counter.host, counter.owner), "book.*")
    assert reader.err("till.sell", {"lines": [BREAD]})["code"] == "denied"   # reading is all "book.*" gives
    plan = {"steps": [{"to": "book.report", "args": {}, "as": "r"},
                      {"to": "book.day", "args": {"first": "@r.first", "last": "@r.last"}, "as": "d"}],
            "return": {"report": "@r.form", "forms": "@d.forms"}}
    day = reader.res("axl.plan", plan)                                  # the whole day in one message
    forms = [m.b64d(f[4:]) for f in day["forms"]]
    assert day["report"] == "b64:" + m.b64e(report) and verify_day(report, forms, counter.device.public, START)["tickets"] == 2
    assert reader.res("book.ticket", {"nr": 1}) == {"form": "b64:" + m.b64e(forms[0]), "refunded": 1295}
    assert reader.res("book.report", {"nr": 1}) == {"form": "b64:" + m.b64e(report), "nr": 1, "count": 2, "first": 1, "last": 2}
    for to, args in (("book.ticket", {"nr": 9}), ("book.report", {"nr": 9}), ("book.day", {"first": 2, "last": 1}),
                     ("book.day", {"first": 1, "last": 3})):
        assert reader.err(to, args)["code"] == "tool_error"


def test_a_receipt_of_the_same_key_for_another_call_is_no_ticket(counter):
    """A plan can return any map. Its receipt names the plan, not a sale, so it is no ticket."""
    real = counter.cashier.call("till.sell", {"lines": [DRILL]}, meta={"rcpt": True})
    wanted = dict(real["res"], nr=2, total=18995, lines=[[{"$untrusted": "Boormachine 18 V"}, 1, 18995, 21]])
    reader = grant(counter, Caller(counter.host, counter.owner), "book.*")       # may read, and so may send a plan
    plan = {"steps": [{"to": "book.report", "args": {"nr": 1}}], "return": wanted}
    closer = grant(counter, Caller(counter.host, counter.owner), "till.close")
    closer.res("till.close")
    made = reader.call("axl.plan", plan, meta={"rcpt": True})
    assert made["res"] == wanted                                         # the till's key signed this answer
    receipt = m.b64d(made["meta"]["rcpt"][4:])
    verify_receipt(receipt, counter.device.public, res=wanted)           # as an answer to a plan it is genuine
    with pytest.raises(TillError, match="receipt is for another call"):
        verify_ticket(pack(wanted, receipt), counter.device.public)
    # the same for a report, and for a real ticket's receipt under a changed record
    report = dict(m._to_text(decode(counter.till.report())[0]), gross=1, net=1, rates={"21": 1})
    made = reader.call("axl.plan", dict(plan, **{"return": report}), meta={"rcpt": True})
    with pytest.raises(TillError, match="receipt is for another call"):
        verify_report(pack(report, m.b64d(made["meta"]["rcpt"][4:])), counter.device.public)
    with pytest.raises(TillError, match="signature does not hold"):
        verify_ticket(pack(wanted, m.b64d(real["meta"]["rcpt"][4:])), counter.device.public)
    assert counter.till.nr == 1


def test_a_day_is_read_in_runs_of_at_most_sixty_four(shop):
    for _ in range(MAX_DAY + 1):
        shop.sell([BREAD], shop.seal)
    assert len(shop.day(1, MAX_DAY)) == MAX_DAY and len(shop.day(MAX_DAY + 1, MAX_DAY + 1)) == 1
    for first, last in ((1, MAX_DAY + 1), (0, 3), (3, 2), (1, 999), ("1", 2)):
        with pytest.raises(TillError, match="at most 64"):
            shop.day(first, last)
    assert len(m.to_binary({"v": 1, "op": "result", "id": 1, "res": {"forms": ["b64:" + m.b64e(f) for f in shop.day(1, 64)]}})) < 65519


def test_the_tools_belong_to_the_host_that_signs(counter):
    with pytest.raises(TillError, match="not the key this host signs with"):
        add_till_tools(counter.host, Till(SHOP, "K2", Signer().public))
    with pytest.raises(TillError, match="already serves a till"):
        add_till_tools(counter.host, Till(SHOP, "K2", counter.device.public))
    # a caller without a key gets no ticket, and nothing is registered
    cap = counter.cashier.cap
    msg = {"v": 1, "op": "call", "id": 1, "to": "till.sell", "args": {"lines": [BREAD]}, "cap": cap}
    assert counter.host.handle(_Conn(None), msg)["op"] == "error" and counter.till.nr == 0


# ---- claims ---------------------------------------------------------------------------------

@pytest.fixture
def office(tmp_path, shop):
    owner, device = Signer(), Signer()
    path = str(tmp_path / "claims.jsonl")

    def start():
        host = ToolHost(device, owner.public, name="office")
        host.work = Worklist(path, flow=EXPENSE_FLOW)
        add_claim_tools(host, {shop.device.public: SHOP}, host.work)
        return host

    class Office:
        pass

    o = Office()
    o.start, o.owner, o.host = start, owner, start()
    o.ann, o.bob = Caller(o.host, owner, "exp.claim"), Caller(o.host, owner, "exp.claim")
    return o


def b64(form):
    return "b64:" + m.b64e(form)


def test_a_ticket_is_claimed_once_whoever_hands_it_in_and_in_whatever_session(shop, office):
    form = form_of(shop, shop.sell([DRILL, BREAD], shop.seal))
    first = office.ann.res("exp.claim", {"ticket": b64(form), "note": "werf Gent"})
    assert first["new"] is True and first["key"] == f"{SHOP}/K1/1" and first["state"] == "claimed"
    assert first["total"] == 9280 and first["rows"] == verify_ticket(form, shop.device.public)["rows"]
    assert first["lines"][0][0] == {"$untrusted": "Boormachine 18 V"}   # the shop's text stays outside data
    again = office.bob.res("exp.claim", {"ticket": b64(form)})          # a colleague tries the same ticket
    assert again["new"] is False and again["first"]["who"] == "b64:" + m.b64e(office.ann.agent.public)
    assert "clash" not in again and len(office.host.work.items) == 1
    # the next day, after a restart, a new session
    office.host = office.start()
    later = Caller(office.host, office.owner, "exp.claim").res("exp.claim", {"ticket": b64(form)})
    assert later["new"] is False and later["first"] == again["first"] and len(office.host.work.items) == 1
    # the list is an ordinary follow-up list: approved, repaid, and then closed
    office.host.work.step(first["key"], "approved")
    office.host.work.step(first["key"], "repaid")
    assert Caller(office.host, office.owner, "exp.claim").res("exp.claim", {"ticket": b64(form)})["state"] == "repaid"


def test_what_an_office_does_not_take(shop, office):
    sale = form_of(shop, shop.sell([DRILL, SCREWS], shop.seal))
    refund = form_of(shop, shop.refund(1, [SCREWS], shop.seal))
    stranger = Signer()
    theirs = Till(SHOP, "K1", stranger.public)
    made_up = form_of(theirs, theirs.sell([dict(DRILL, ref="Diner", amount=18500, rate=12)], sealer(stranger)))
    bent, wrong_sum = decode(sale), decode(sale)
    bent[0]["lines"][0][2], bent[0]["total"] = 18995, bent[0]["total"] + 10000
    wrong_sum[0]["total"] += 1000
    for ticket, words in ((encode(wrong_sum), "do not add up"),
                          (made_up, "not signed by a till this office knows"), (refund, "a refund is not a claim"),
                          (encode(bent), "signature does not hold"), (b"\x82\xa0\x40", "not a signed form"),
                          (b"junk", "not a signed form"), (shop.close(shop.seal) and shop.report(), "not a sale"),
                          (encode([{}, encode([1])]), "not a signed form"), (encode([{}, encode({"by": 5})]), "not signed by a till"),
                          (sale + bytes(MAX_FORM), "1 to 4096 bytes")):
        err = office.ann.err("exp.claim", {"ticket": b64(ticket)})
        assert err["code"] == "tool_error" and words in err["msg"], (words, err)
    assert not office.host.work.items
    # a till that the office knows signs for its own shop only
    other = Signer()
    host = ToolHost(Signer(), office.owner.public)
    add_claim_tools(host, {other.public: "BE0428759497"}, Worklist(flow=EXPENSE_FLOW))
    theirs = Till(SHOP, "K1", other.public)
    wrong_shop = form_of(theirs, theirs.sell([BREAD], sealer(other)))
    assert "another shop" in Caller(host, office.owner, "exp.claim").err("exp.claim", {"ticket": b64(wrong_shop)})["msg"]


def test_two_tickets_with_one_number_show_a_till_that_cannot_be_trusted(shop, office):
    twin = Till(SHOP, "K1", shop.device.public, clock=Clock())          # a second book under the same key
    a = form_of(shop, shop.sell([DRILL], shop.seal))
    b = form_of(twin, twin.sell([dict(DRILL, amount=18995)], shop.seal))
    assert office.ann.res("exp.claim", {"ticket": b64(a)})["new"] is True
    clash = office.bob.res("exp.claim", {"ticket": b64(b)})
    assert clash["new"] is False and clash["clash"] is True and len(office.host.work.items) == 1


# ---- for people -----------------------------------------------------------------------------

def test_a_ticket_as_a_person_reads_it(shop):
    shop.sell([DRILL, SCREWS, OFF], shop.seal)
    shop.refund(1, [SCREWS], shop.seal)
    sale = render(verify_ticket(shop.ticket(1)["form"], shop.device.public), "nl")
    assert "KASTICKET 0001   BE0123456749   K1" in sale and "TOTAAL" in sale and "97,90" in sale and "-5,00" in sale
    assert "btw 21%" in sale and sale.splitlines()[-1].startswith("handtekening: ...")
    back = render(verify_ticket(shop.ticket(2)["form"], shop.device.public), "fr")
    assert "REMBOURSEMENT 0002" in back and "du ticket 0001" in back and "-12,95" in back
    shop.close(shop.seal)
    report = render(verify_report(shop.report(), shop.device.public))
    assert "DAILY REPORT 0001" in report and "registrations: 2 (0001-0002)" in report and "84,95" in report
    assert render(verify_ticket(shop.ticket(1)["form"], shop.device.public), "xx").startswith("TICKET 0001")


@pytest.mark.parametrize("lang, word", [("en", "refused"), ("nl", "geweigerd"), ("fr", "refusé")])
def test_the_demo_runs_in_three_languages(lang, word, capsys):
    assert demo(lang) == 0
    text = capsys.readouterr().out
    assert text.count(word) == 3 and "403 " in text and "(denied)" in text
    assert main(["demo", "--lang", lang]) == 0


def test_the_command_checks_a_form(shop, capsys):
    form = form_of(shop, shop.sell(DEMO_LINES, shop.seal))
    key = shop.device.public
    assert main(["check", form.hex(), "--key", key.hex(), "--lang", "nl"]) == 0
    assert "KASTICKET 0001" in capsys.readouterr().out
    assert main(["check", "b64:" + m.b64e(form), "--key", m.b64e(key)]) == 0
    shop.close(shop.seal)
    assert main(["check", shop.report().hex(), "--key", key.hex()]) == 0 and "DAILY REPORT" in capsys.readouterr().out
    assert main(["check", form.hex(), "--key", Signer().public.hex()]) == 1
    assert "signature does not hold" in capsys.readouterr().err
    assert main(["check", "zz", "--key", key.hex()]) == 1 and main(["check", "00", "--key", "00"]) == 1
    assert main([]) == 2 and main(["check", form.hex()]) == 2 and "give demo, or check" in capsys.readouterr().err


def test_the_command_is_listed():
    env = dict(os.environ, PYTHONPATH=ROOT)
    top = subprocess.run([sys.executable, "-m", "volmandaat", "--help"], capture_output=True, text=True, env=env, timeout=60)
    assert "volmandaat ticket demo" in top.stdout
    run = subprocess.run([sys.executable, "-m", "volmandaat", "ticket", "demo"], capture_output=True, text=True, env=env, timeout=60)
    assert run.returncode == 0 and "TICKET 0001" in run.stdout
