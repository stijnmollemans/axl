"""Findings K1..K21 of the office part of the re-check of 22 December 2026. For every finding a
test fails on the code before the repair; the valid invoices, worked out by hand, must stay valid."""
import errno
import multiprocessing
import os
import re
import threading
from decimal import Decimal

import pytest

from _office import Caller, door
from volmandaat.bank import add_bank_tools, example_coda, read_coda, settle
from volmandaat.car import add_car_tools
from volmandaat.followup import INVOICE_FLOW, FollowupError, Worklist, add_followup_tools
from volmandaat.guard import make_receipt
from volmandaat.invoice import add_invoice_tools, belgian_vat_ok, check, example_ubl, key, read_ubl, structured_ref
from volmandaat.till import Till, TillError, call_of, verify_day, verify_ticket
from volmandaat.token import Signer

IBAN, OTHER = "BE68539007547034", "BE43068999999501"
REF = 909337554


# ---- invoices written out by hand ------------------------------------------------------------------

def eur(tag, amount, cur="EUR"):
    return f'<cbc:{tag} currencyID="{cur}">{amount}</cbc:{tag}>'


def group(tag, cat, rate):
    percent = "" if rate is None else f"<cbc:Percent>{rate}</cbc:Percent>"
    return f"<cac:{tag}><cbc:ID>{cat}</cbc:ID>{percent}<cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:{tag}>"


def extra(charge, amount, tax=""):
    return (f"<cac:AllowanceCharge><cbc:ChargeIndicator>{charge}</cbc:ChargeIndicator>{eur('Amount', amount)}{tax}"
            "</cac:AllowanceCharge>")


def line(net, qty, price, cat="S", rate="21", per="", more="", doc="Invoice"):
    q = "CreditedQuantity" if doc == "CreditNote" else "InvoicedQuantity"
    per = f'<cbc:BaseQuantity unitCode="C62">{per}</cbc:BaseQuantity>' if per else ""
    return (f'<cac:{doc}Line><cbc:ID>1</cbc:ID><cbc:{q} unitCode="C62">{qty}</cbc:{q}>{eur("LineExtensionAmount", net)}'
            f'{more}<cac:Item><cbc:Name>x</cbc:Name>{group("ClassifiedTaxCategory", cat, rate)}</cac:Item>'
            f'<cac:Price>{eur("PriceAmount", price)}{per}</cac:Price></cac:{doc}Line>')


def ubl(lines, rows, tax, totals, extras="", more_tax="", taxcur="", seller=True, doc="Invoice", pay=None):
    """lines, extras: XML. rows: (cat, rate, base, tax). totals: (element, amount) of the last block."""
    subs = "".join(f"<cac:TaxSubtotal>{eur('TaxableAmount', b)}{eur('TaxAmount', t)}{group('TaxCategory', c, r)}"
                   "</cac:TaxSubtotal>" for c, r, b, t in rows)
    scheme = "<cac:PartyTaxScheme><cbc:CompanyID>{}</cbc:CompanyID><cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme>" \
             "</cac:PartyTaxScheme>"
    pay = pay or (f"<cac:PaymentMeans><cbc:PaymentMeansCode>30</cbc:PaymentMeansCode><cbc:PaymentID>+++090/9337/55493+++"
                  f"</cbc:PaymentID><cac:PayeeFinancialAccount><cbc:ID>{IBAN}</cbc:ID></cac:PayeeFinancialAccount>"
                  "</cac:PaymentMeans>")
    return (f'<{doc} xmlns="urn:oasis:names:specification:ubl:schema:xsd:{doc}-2" '
            'xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2" '
            'xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">'
            "<cbc:CustomizationID>urn:cen.eu:en16931:2017</cbc:CustomizationID><cbc:ID>F1</cbc:ID>"
            f"<cbc:IssueDate>2026-12-01</cbc:IssueDate><cbc:DocumentCurrencyCode>EUR</cbc:DocumentCurrencyCode>{taxcur}"
            f"<cac:AccountingSupplierParty><cac:Party>{scheme.format('BE0123456749') if seller else ''}"
            "<cac:PartyLegalEntity><cbc:RegistrationName>Peeters</cbc:RegistrationName>"
            '<cbc:CompanyID schemeID="0208">0123456749</cbc:CompanyID></cac:PartyLegalEntity>'
            "</cac:Party></cac:AccountingSupplierParty>"
            f"<cac:AccountingCustomerParty><cac:Party>{scheme.format('BE0456789034')}</cac:Party>"
            f"</cac:AccountingCustomerParty>{pay}{extras}<cac:TaxTotal>{eur('TaxAmount', tax)}{subs}</cac:TaxTotal>{more_tax}"
            f"<cac:LegalMonetaryTotal>{''.join(eur(t, a) for t, a in totals)}</cac:LegalMonetaryTotal>{lines}</{doc}>").encode()


def total(lines, net, gross, payable, *more):
    return [("LineExtensionAmount", lines), ("TaxExclusiveAmount", net), ("TaxInclusiveAmount", gross), *more,
            ("PayableAmount", payable)]


S21, S6 = group("TaxCategory", "S", "21"), group("TaxCategory", "S", "6")
VALID = {
    "three rates": ubl(line("100.00", 10, "10.00") + line("50.00", 4, "12.50", rate="6") + line("20.00", 1, "20", rate="12"),
                       [("S", "21.00", "100.00", "21.00"), ("S", "6", "50.00", "3.00"), ("S", "12", "20.00", "2.40")], "26.40",
                       total("170.00", "170.00", "196.40", "196.40")),
    "allowance and charge on the document": ubl(
        line("200.00", 2, "100.00") + line("80.00", 1, "80.00", rate="6"),
        [("S", "21", "195.00", "40.95"), ("S", "6", "80.00", "4.80")], "45.75",
        total("280.00", "275.00", "320.75", "320.75", ("AllowanceTotalAmount", "20.00"), ("ChargeTotalAmount", "15.00")),
        extra("false", "20.00", S21) + extra("true", "15.00", S21)),
    "allowance and charge on a line": ubl(
        line("93.50", 10, "10.00", more=extra("false", "10.00") + extra("true", "3.50")), [("S", "21", "93.50", "19.64")],
        "19.64", total("93.50", "93.50", "113.14", "113.14")),
    "reverse charge": ubl(line("1000.00", 1, "1000.00", "AE", "0"), [("AE", "0", "1000.00", "0.00")], "0.00",
                          total("1000.00", "1000.00", "1000.00", "1000.00")),
    "exempt beside taxed": ubl(line("40.00", 1, "40.00", "E", "0") + line("10.00", 1, "10.00"),
                               [("E", "0", "40.00", "0.00"), ("S", "21", "10.00", "2.10")], "2.10",
                               total("50.00", "50.00", "52.10", "52.10")),
    "outside VAT, without a rate": ubl(line("75.00", 3, "25.00", "O", None), [("O", None, "75.00", "0.00")], "0.00",
                                       total("75.00", "75.00", "75.00", "75.00"), seller=False),
    "within the EU": ubl(line("75.00", 3, "25.00", "K", "0.0"), [("K", "0", "75.00", "0")], "0",
                         total("75.00", "75.00", "75.00", "75.00")),
    "credit note": ubl(line("30.00", 3, "10.00", doc="CreditNote"), [("S", "21", "30.00", "6.30")], "6.30",
                       total("30.00", "30.00", "36.30", "36.30"), doc="CreditNote"),
    "a line taken back": ubl(line("100.00", 10, "10.00") + line("-20.00", -2, "10.00"), [("S", "21", "80.00", "16.80")],
                             "16.80", total("80.00", "80.00", "96.80", "96.80")),
    "prepaid and rounding": ubl(line("99.99", 1, "99.99"), [("S", "21", "99.99", "21.00")], "21.00",
                                total("99.99", "99.99", "120.99", "71.00", ("PrepaidAmount", "50.00"),
                                      ("PayableRoundingAmount", "0.01"))),
    "price per hundred, four decimals": ubl(line("30.86", 250, "12.3450", per="100"), [("S", "21", "30.86", "6.48")], "6.48",
                                            total("30.86", "30.86", "37.34", "37.34")),
    "energy, many decimals": ubl(line("42.70", "312.12345678", "0.1368", rate="6"), [("S", "6", "42.70", "2.56")], "2.56",
                                 total("42.70", "42.70", "45.26", "45.26")),
    "VAT also in the tax currency": ubl(
        line("100.00", 1, "100.00"), [("S", "21", "100.00", "21.00")], "21.00", total("100.00", "100.00", "121.00", "121.00"),
        more_tax=f"<cac:TaxTotal>{eur('TaxAmount', '90.00', 'PLN')}</cac:TaxTotal>",
        taxcur="<cbc:TaxCurrencyCode>PLN</cbc:TaxCurrencyCode>"),
    "a free line at a rate without a row": ubl(line("100.00", 1, "100.00") + line("0.00", 1, "0.00", rate="6"),
                                               [("S", "21", "100.00", "21.00")], "21.00",
                                               total("100.00", "100.00", "121.00", "121.00")),
}


@pytest.mark.parametrize("name", VALID)
def test_a_valid_invoice_stays_without_problems(name):
    r = read_ubl(VALID[name], items=True)
    assert r["problems"] == [] and r["ok"] is True
    assert r["notes"] == (["seller.vat: no VAT number"] if name.startswith("outside") else [])


def swap(raw, *pairs):
    for old, new in pairs:
        assert old.encode() in raw, old
        raw = raw.replace(old.encode(), new.encode(), 1)
    return raw


def problems(raw):
    r = read_ubl(raw)
    assert r["ok"] is (not r["problems"])
    return r["problems"]


def without(raw, tag):
    return re.sub(rb"<%b\b.*?</%b>" % (tag.encode(), tag.encode()), b"", raw, flags=re.S)


def last_line(raw):
    """Where the second line of the example starts and ends."""
    at = raw.rindex(b"<cac:InvoiceLine>")
    return at, raw.index(b"</cac:InvoiceLine>", at) + len(b"</cac:InvoiceLine>")


# ---- K1: the lines count ---------------------------------------------------------------------------

def test_K1_a_line_that_was_dropped_or_changed_is_found():
    raw = example_ubl()
    a, b = last_line(raw)
    assert "lines: the invoice lines add up to 249.50, not 525.20" in problems(raw[:a] + raw[b:])
    found = problems(swap(raw, ('<cbc:LineExtensionAmount currencyID="EUR">249.50<',
                                '<cbc:LineExtensionAmount currencyID="EUR">49.50<')))
    assert "lines[1]: quantity and price give 249.50, not 49.50" in found
    assert "lines: the invoice lines add up to 325.20, not 525.20" in found


def test_K1_a_line_in_the_wrong_VAT_row_is_found():
    raw = example_ubl()
    a, _ = last_line(raw)
    assert problems(raw[:a] + swap(raw[a:], ("<cbc:Percent>21<", "<cbc:Percent>6<"))) == [
        "rates: the lines at 6.00 % add up to 525.20, the VAT row says 249.50",
        "rates: the lines at 21.00 % add up to 0.00, the VAT row says 275.70"]
    moved = swap(VALID["allowance and charge on the document"], (S21, S6))        # the allowance now lowers the 6 % row
    assert len([p for p in problems(moved) if p.startswith("rates: the lines at")]) == 2


def test_K1_the_price_of_a_line_is_recomputed():
    assert problems(swap(example_ubl(), (">4.99<", ">1.99<"))) == ["lines[1]: quantity and price give 99.50, not 249.50"]
    assert "lines[1]: no quantity or price to compute with" in problems(
        swap(VALID["price per hundred, four decimals"], (">100</cbc:Base", ">0</cbc:Base")))
    many = tuple((1, "x", "1.00", 21) for _ in range(12))
    found = problems(example_ubl(lines=many).replace(b'"EUR">1.00</cbc:PriceAmount', b'"EUR">2.00</cbc:PriceAmount'))
    assert len(found) == 6 and found[-1] == "lines: 7 more problems with single lines"


def test_K1_allowances_of_the_document_are_added_up():
    raw = VALID["allowance and charge on the document"]
    assert "allowances: they add up to 10.00, not 20.00" in problems(swap(raw, ('"EUR">20.00</cbc:Amount', '"EUR">10.00</cbc:Amount')))


# ---- K2: every file has its turn -------------------------------------------------------------------

def pages(caller, tool, **args):
    names, res = [], {"more": True}
    while res["more"]:
        res = caller.res(tool, dict(args, **({"after": res["last"]} if "last" in res else {})))
        names += [i["file"] for i in res["items"]]
    return names


def test_K2_the_invoice_after_the_two_hundredth_is_reached(tmp_path):
    for i in range(205):
        (tmp_path / f"f{i:04d}.xml").write_bytes(example_ubl(nr=f"F{i}"))
    (tmp_path / "zz.xml").write_bytes(example_ubl(nr="F3", iban=OTHER))
    host, owner = door()
    work = Worklist(flow=INVOICE_FLOW)
    add_invoice_tools(host, str(tmp_path), work)
    c = Caller(host, owner)
    assert len(pages(c, "inv.list", limit=50)) == 206
    assert sorted(pages(c, "inv.list", only="flagged")) == ["f0003.xml", "zz.xml"]        # a pair 200 files apart
    cut = c.res("inv.list", {"only": "flagged", "limit": 50})
    assert cut["more"] is True and cut["last"] == "f0199.xml"                      # not everything was read: it says so


def test_K2_the_statement_after_the_fiftieth_settles(tmp_path, monkeypatch):
    for i in range(1, 52):
        (tmp_path / f"s{i:03d}.cod").write_bytes(example_coda(moves=(("-1.00", "x", None, None),) if i < 51 else
                                                              ((("-598.07", REF, IBAN, "P")),), nr=i))
    host, owner = door()
    work, number = booked()
    add_bank_tools(host, str(tmp_path), work)
    c = Caller(host, owner)
    assert len(pages(c, "bank.list")) == 51
    res = c.res("bank.settle")
    assert res["paid"] == 1 and "more" not in res and work.items[number]["state"] == "paid"
    monkeypatch.setattr("volmandaat.bank.MAX_READ", 3000)
    res = c.res("bank.settle")
    assert res["more"] is True and res["statements"] < 51 and res["last"] < "s051.cod"
    assert c.res("bank.settle", {"after": "s050.cod"})["known"] == 1


# ---- K3: one bad file stops nothing ----------------------------------------------------------------

def test_K3_a_digit_that_is_not_one_stops_nothing(tmp_path):
    assert not belgian_vat_ok("BE01234567\u00b29") and structured_ref("09093375549\u00b2") is None
    (tmp_path / "a.xml").write_bytes(example_ubl(ref="09093375549\u00b2"))
    (tmp_path / "b.xml").write_bytes(example_ubl(nr="F2", seller=("x", "BE01234567\u00b29")))
    (tmp_path / "c.xml").write_bytes(example_ubl(nr="F3"))
    rate = swap(example_ubl(nr="F4"), ("<cbc:Percent>21<", "<cbc:Percent>999999999999999<"))
    (tmp_path / "d.xml").write_bytes(rate.replace(b">275.70<", b">999999999999999<"))
    for at, name in ((b"101090933755493", "a.cod"), (b"0101000", "b.cod"), (b"000000000598070", "c.cod")):
        (tmp_path / name).write_bytes(example_coda().replace(at, at[:-1] + b"\xb2"))
    (tmp_path / "d.cod").write_bytes(example_coda())
    host, owner = door()
    work, number = booked()
    add_invoice_tools(host, str(tmp_path))
    add_bank_tools(host, str(tmp_path), work)
    c = Caller(host, owner)
    assert [i["ok"] for i in c.res("inv.list")["items"]] == [True, False, True, False]
    assert len(c.res("bank.list")["items"]) == 4
    res = c.res("bank.settle")
    assert res["paid"] == 1 and res["held_back"] == ["b.cod", "c.cod"] and work.items[number]["state"] == "paid"


# ---- the bank --------------------------------------------------------------------------------------

def plain(v):
    if isinstance(v, dict):
        return v["$untrusted"] if set(v) == {"$untrusted"} else {k: plain(x) for k, x in v.items()}
    return [plain(x) for x in v] if isinstance(v, list) else v


def booked(raw=None, work=None, **change):
    rec = {k: v for k, v in {**plain(read_ubl(raw or example_ubl())), **change}.items() if v is not None}
    work = work or Worklist(flow=INVOICE_FLOW, proven=("paid",))
    work.add(rec["key"], "x", data=rec)
    work.step(rec["key"], "checked")
    work.step(rec["key"], "booked")
    return work, rec["key"]


def paid(*moves, **kw):
    return read_coda(example_coda(moves=moves or (("-598.07", REF, IBAN, "P"),), **kw))


def only_problem(res):
    assert res["paid"] == 0 and res["for_a_person"] == 1, res
    return res["flagged"][0]["problem"].split(":")[0]


def returned(raw, nth):
    """The nth movement of a file gets the second line with which a bank marks a return."""
    rows = raw.split(b"\r\n")
    at = [i for i, r in enumerate(rows) if r[:2] == b"21"][nth]
    rows[at] = rows[at][:125] + b"1" + rows[at][126:]
    rows.insert(at + 1, b"22" + rows[at][2:10] + b" " * 102 + b"2AC04" + b" " * 8 + b"1 0")
    end = next(i for i, r in enumerate(rows) if r[:1] == b"9")
    rows[end] = rows[end][:16] + b"%06d" % (int(rows[end][16:22]) + 1) + rows[end][22:]
    return b"\r\n".join(rows)


@pytest.mark.parametrize("to, change", [(None, {}), ("GB00ATTACKER12345", {}), (OTHER, {"iban": None}),
                                        (IBAN, {"iban": "BE68539007547043"})],
                         ids=["no counterparty", "no valid counterparty", "invoice without", "invoice with a wrong one"])
def test_K4_without_two_accounts_to_compare_nothing_is_paid(to, change):
    work, number = booked(**change)
    assert only_problem(settle(paid(("-598.07", REF, to, "Mallory")), work)) == "account"
    assert work.items[number]["state"] == "booked"


def test_K7_another_currency_is_not_a_payment_of_this_invoice():
    work, _ = booked(example_ubl().replace(b"EUR", b"USD"))
    assert only_problem(settle(paid(), work)) == "currency"


def test_K8_a_payment_the_bank_sent_back_is_reported_without_a_reference():
    work, number = booked()
    raw = returned(example_coda(moves=(("-598.07", REF, IBAN, "P"), ("598.07", "RETOUR", IBAN, "P"))), 1)
    res = settle(read_coda(raw), work)
    assert res["paid"] == 1 and res["flagged"][0]["key"] == number
    assert res["flagged"][0]["problem"] == "returned: the bank sent a payment back"
    other = settle(paid(("598.07", "RETOUR", IBAN, "P"), nr=30), work)      # no mark of the bank: amount and account tell
    assert other["flagged"][0]["key"] == number and other["flagged"][0]["problem"].startswith("returned")
    back = returned(example_coda(), 0)
    assert only_problem(settle(read_coda(back), booked()[0])) == "returned"


def test_K9_a_returned_payment_can_be_booked_and_paid_again():
    work, number = booked()
    first = paid()
    settle(first, work)
    assert work.open()["items"] == [] and work.get(number)["open"] is False         # paid is still done
    assert work.step(number, "disputed", note="rekening afgesloten")["open"] is True
    work.step(number, "checked")
    work.step(number, "booked")
    assert "proof" not in work.items[number] and settle(first, work)["known"] == 1     # the old line pays nothing again
    assert work.items[number]["state"] == "booked"
    again = settle(paid(nr=31, date="2026-12-20"), work)
    assert again["paid"] == 1 and work.items[number]["proof"]["statement"] == "2026-031"
    assert [s.get("proof", {}).get("statement") for s in work.items[number]["steps"] if s["state"] == "paid"] == \
        ["2026-024", "2026-031"]


def test_K9_a_caller_still_cannot_set_paid():
    work, number = booked()
    settle(paid(), work)
    for state in ("disputed", "checked", "booked"):
        work.step(number, state)
    with pytest.raises(FollowupError, match="set by the door"):
        work.step(number, "paid")


def test_K10_a_credit_note_is_not_paid():
    assert only_problem(settle(paid(), booked(example_ubl(nr="CN-7", credit=True))[0])) == "kind"


def test_K12_parts_that_do_not_add_up_to_their_total_settle_nothing():
    raw = example_coda(moves=(("-598.07", REF, IBAN, "P"), ("-10.00", "x", IBAN, "Q")), parts=(0, 1))
    rows = raw.split(b"\r\n")
    rows = [r[:32] + b"%015d" % 1000 + r[47:] if r[:10] == b"2100010000" else
            r[:42] + b"%015d" % 12499000 + r[57:] if r[:1] == b"8" else
            r[:22] + b"%015d" % 1000 + r[37:] if r[:1] == b"9" else r for r in rows]
    (st,) = read_coda(b"\r\n".join(rows))
    assert st["ok"] and st["out"] == 1                                             # the balance itself is right
    assert only_problem(settle([st], booked()[0])) == "parts" and st["notes"][0].startswith("parts: 1 ")
    assert settle(read_coda(raw), booked()[0])["paid"] == 1


def test_K14_the_same_number_and_line_on_another_day_is_a_second_payment():
    work, _ = booked()
    settle(paid(nr=0), work)
    later = settle(paid(nr=0, date="2026-12-18"), work)
    assert later["known"] == 0 and later["flagged"][0]["problem"].startswith("twice")
    assert settle(paid(nr=0), work)["known"] == 1


# ---- K5: two programs, one file --------------------------------------------------------------------

def test_K5_two_programs_on_one_list_see_each_other(tmp_path):
    path = str(tmp_path / "w.jsonl")
    a, b = Worklist(path), Worklist(path)
    assert a.add("one", "a")["new"] and b.add("two", "a longer text")["new"]
    assert b.add("one", "again")["new"] is False and a.step("two", "done")["state"] == "done"
    assert b.get("two")["state"] == "done" and a.mark() == b.mark()
    with pytest.raises(FollowupError, match="in state 'done'"):
        b.step("two", "done")
    assert sorted(Worklist(path).items) == ["one", "two"]


def _add_many(path, who, both_open):
    w = Worklist(path)
    both_open.wait(60)
    for i in range(25):
        w.add(f"{who}-{i}", "x" * (i + 1))


def test_K5_two_processes_lose_nothing(tmp_path):
    path = str(tmp_path / "w.jsonl")
    Worklist(path).add("first", "x")
    ctx = multiprocessing.get_context("spawn")
    both_open = ctx.Barrier(2)
    both = [ctx.Process(target=_add_many, args=(path, who, both_open)) for who in ("a", "b")]
    for p in both:
        p.start()
    for p in both:
        p.join(60)
    assert [p.exitcode for p in both] == [0, 0] and len(Worklist(path).items) == 51


@pytest.mark.parametrize("harm, words", [
    (lambda p: os.remove(p), "could not be written"), (lambda p: open(p, "wb").close(), "cut back or replaced"),
    (lambda p: open(p, "r+b").truncate(os.path.getsize(p) - 5), "cut back or replaced")], ids=["removed", "emptied", "cut"])
def test_K5_a_file_that_shrank_is_not_written_over(tmp_path, harm, words):
    path = str(tmp_path / "w.jsonl")
    w = Worklist(path)
    w.add("one", "x")
    w.add("two", "x")
    harm(path)
    before = open(path, "rb").read() if os.path.exists(path) else None
    with pytest.raises(FollowupError, match=words):
        w.add("three", "x")
    with pytest.raises(FollowupError, match="could not be written earlier"):
        w.add("four", "x")
    assert (open(path, "rb").read() if os.path.exists(path) else None) == before


def test_K5_a_file_that_another_program_makes_at_this_moment_is_kept(tmp_path):
    path = str(tmp_path / "w.jsonl")
    a, b = Worklist(path), Worklist(path)
    held = a._held

    def meanwhile():                        # b makes the file after a looked and before a writes
        cm = held()
        cm.__enter__()
        b.add("two", "x")
        return cm
    a._held = lambda: _After(meanwhile())
    with pytest.raises(FollowupError, match="ask again"):
        a.add("one", "x")
    a._held = held
    assert a.add("one", "x")["new"] and sorted(Worklist(path).items) == ["one", "two"]


class _After:
    def __init__(self, cm):
        self.cm = cm

    def __enter__(self):
        return None

    def __exit__(self, *exc):
        return self.cm.__exit__(*exc)


class Clock:
    def __init__(self, now=1797850000):
        self.now = now

    def __call__(self):
        return self.now


def till(path=None, clock=None, device=None):
    device = device or Signer()
    t = Till("BE0123456749", "K1", device.public, path, clock=clock or Clock())
    t.device, t.seal = device, lambda record: make_receipt(device, device.public, *call_of(record), record)
    return t


def item(ref, amount, rate):
    return {"ref": ref, "qty": 1, "amount": amount, "rate": rate}


def test_K5_two_programs_on_one_book_give_each_number_once(tmp_path):
    path = str(tmp_path / "till.book")
    a = till(path)
    b = till(path, device=a.device)
    a.sell([item("Brood", 285, 6)], a.seal)
    b.sell([item("Boor", 8995, 21)], b.seal)
    with pytest.raises(TillError, match="no sale with this number"):
        a.refund(3, [item("Boor", 8995, 21)], a.seal)
    a.refund(2, [item("Boor", 8995, 21)], a.seal)
    b.close(b.seal)
    again = till(path, device=a.device)
    assert (again.nr, again.report_nr) == (3, 1) and a.report() == b.report()
    threads = [threading.Thread(target=lambda t=t: [t.sell([item("Brood", 285, 6)], t.seal) for _ in range(10)]) for t in (a, b)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert till(path, device=a.device).nr == 23


# ---- the rest of the invoice -----------------------------------------------------------------------

def test_K6_a_missing_VAT_section_or_rate_is_a_problem():
    raw = example_ubl()
    assert {"tax: missing", "rates: missing"} <= set(problems(without(raw, "cac:TaxTotal")))
    assert "rates: missing" in problems(without(raw, "cac:TaxSubtotal"))
    bare = re.sub(rb"(<cac:TaxCategory><cbc:ID>S</cbc:ID>)<cbc:Percent>\d+</cbc:Percent>", rb"\1", raw)
    assert "rates[1]: a VAT row without its category, rate, base or tax" in problems(bare)
    assert "net: missing" in problems(without(raw, "cbc:TaxExclusiveAmount"))


@pytest.mark.parametrize("cat", ["AE", "E", "Z", "G", "K", "O"])
def test_K6_a_category_without_VAT_carries_none(cat):
    raw = example_ubl(lines=((1, "werk", "1000.00", 21),)).replace(b"<cbc:ID>S</cbc:ID>", f"<cbc:ID>{cat}</cbc:ID>".encode())
    assert problems(raw) == [f"rates[1]: VAT is charged in category {cat}, which has none"]
    scan = {"nr": "1", "date": "2026-12-01", "total": 121, "rates": [{"cat": cat, "rate": 21, "base": 100, "tax": 21}]}
    assert check(scan)["ok"] is False


def test_K7_one_currency_and_it_is_said():
    mixed = re.sub(rb'(<cbc:PayableAmount currencyID=")EUR', rb"\1USD", example_ubl())
    assert problems(mixed) == ["cur: an amount is in another currency than the document"]
    assert problems(without(example_ubl(), "cbc:DocumentCurrencyCode")) == ["cur: missing"]
    usd = swap(VALID["VAT also in the tax currency"], ("<cbc:TaxCurrencyCode>PLN", "<cbc:TaxCurrencyCode>CZK"))
    assert problems(usd) == ["cur: an amount is in another currency than the document"]


@pytest.mark.parametrize("change", [
    dict(nr="F2026-0413"), dict(nr="F2026-0413", credit=True), dict(nr="F2026-0413", seller=("Groothandel Peeters bv", "")),
], ids=["next number", "credit note", "VAT number left out"])
def test_K11_a_new_account_of_a_known_supplier_is_a_problem(tmp_path, change):
    new = "account: another account than this supplier used before"
    host, owner = door()
    work, _ = booked()
    add_invoice_tools(host, str(tmp_path), work)
    c = Caller(host, owner)
    (tmp_path / "forged.xml").write_bytes(example_ubl(**{**change, "iban": OTHER}))
    (tmp_path / "real.xml").write_bytes(example_ubl(**{**change, "nr": "F2026-0414"}))
    forged, real = c.res("inv.list")["items"]
    assert new in forged["problems"] and forged["ok"] is False and new not in real["problems"]
    from volmandaat import message as m
    assert new in c.res("inv.read", {"xml": "b64:" + m.b64e(example_ubl(**{**change, "iban": OTHER}))})["problems"]
    scan = {"nr": "7", "date": "2026-12-01", "total": 10, "iban": "BE43 0689 9999 9501", "seller": {"vat": "BE 0123.456.749"}}
    assert c.res("inv.check", scan)["problems"] == [new]
    assert c.res("inv.check", dict(scan, iban="BE68 5390 0754 7034"))["ok"] is True


def test_K11_the_new_account_counts_only_after_a_person_checked_it(tmp_path):
    host, owner = door()
    work, _ = booked()
    add_invoice_tools(host, str(tmp_path), work)
    add_followup_tools(host, work)
    c = Caller(host, owner)
    (tmp_path / "a.xml").write_bytes(example_ubl(nr="A", iban=OTHER))
    (tmp_path / "b.xml").write_bytes(example_ubl(nr="B", iban=OTHER))
    first = c.res("inv.list")["items"][0]
    c.res("todo.add", {"key": first["key"], "what": "invoice", "data": first})
    assert [i["file"] for i in c.res("inv.list", {"only": "flagged"})["items"]] == ["b.xml"]
    c.res("todo.step", {"key": first["key"], "state": "checked"})
    assert [i["file"] for i in c.res("inv.list", {"only": "clean"})["items"]] == ["b.xml"]


def test_K11_the_same_number_in_other_letters_or_without_VAT_is_a_copy(tmp_path):
    real = plain(read_ubl(example_ubl()))
    assert key(dict(real, nr="f2026-0412")) == real["key"]
    assert read_ubl(VALID["three rates"])["key"] == read_ubl(re.sub(
        rb"(AccountingSupplierParty><cac:Party>)<cac:PartyTaxScheme>.*?</cac:PartyTaxScheme>", rb"\1",
        VALID["three rates"]))["key"]             # the company number says who it is


def test_K15_a_structured_reference_of_eleven_digits():
    wrong = "ref: the check digits of this structured communication are wrong"
    assert problems(example_ubl(ref="+++090/9337/5549+++")) == [wrong]
    assert problems(example_ubl(ref="***090/9337/554933***")) == [wrong]
    assert problems(example_ubl(ref="PO 7781")) == []


def test_K16_every_way_to_pay_is_read():
    raw = example_ubl()
    a, b = raw.index(b"<cac:PaymentMeans>"), raw.index(b"</cac:PaymentMeans>") + len(b"</cac:PaymentMeans>")
    card = b"<cac:PaymentMeans><cbc:PaymentMeansCode>48</cbc:PaymentMeansCode></cac:PaymentMeans>"
    r = read_ubl(raw[:a] + card + raw[a:])
    assert (r["iban"], r["ref"], r["ok"], r["digest"]) == (IBAN, "+++090/9337/55493+++", True, read_ubl(raw)["digest"])
    two = read_ubl(raw[:b] + raw[a:b].replace(IBAN.encode(), OTHER.encode()) + raw[b:])
    assert two["accounts"] == [OTHER] and two["digest"] != r["digest"]
    assert two["notes"] == ["iban: the invoice names more than one account"]
    work, _ = booked(raw[:b] + raw[a:b].replace(IBAN.encode(), OTHER.encode()) + raw[b:])
    assert settle(paid(("-598.07", REF, OTHER, "P")), work)["paid"] == 1


def test_K17_a_rounding_of_five_hundred_and_an_amount_twice():
    raw = example_ubl()
    asked = eur("PayableAmount", "598.07")
    assert problems(swap(raw, (asked, eur("PayableRoundingAmount", "500.00") + eur("PayableAmount", "1098.07")))) == \
        ["rounding: 500.00 is more than a rounding"]
    assert problems(swap(raw, (asked, asked + eur("PayableAmount", "9598.07")))) == ["document: PayableAmount is there twice"]


def test_K18_valid_documents_that_were_refused():
    pdf = (b"<cac:AdditionalDocumentReference><cbc:ID>b</cbc:ID><cac:Attachment><cbc:EmbeddedDocumentBinaryObject>"
           + b"QUJD" * 1000000 + b"</cbc:EmbeddedDocumentBinaryObject></cac:Attachment></cac:AdditionalDocumentReference>")
    r = read_ubl(example_ubl().replace(b"<cac:AccountingSupplierParty>", pdf + b"<cac:AccountingSupplierParty>"))
    assert r["ok"] is True and r["attachments"] == 1
    swiss = read_ubl(example_ubl(seller=("x", "CHE-123.456.788 MWST")))
    assert swiss["ok"] is True and swiss["seller"]["vat"] == "CHE123456788MWST"
    assert read_ubl(VALID["energy, many decimals"], items=True)["items"][0]["qty"] == 312.12345678


def test_K19_a_wordy_invoice_fits_the_follow_up_list():
    wordy = "Onze algemene voorwaarden zijn van toepassing \u20ac. " * 60
    r = plain(read_ubl(example_ubl(note=wordy, seller=(wordy, "BE0123456749"), buyer=(wordy, "BE0456789034"), nr=wordy)))
    assert Worklist(flow=INVOICE_FLOW).add(r["key"], "x", data=r)["new"] is True


# ---- the till and the car --------------------------------------------------------------------------

def test_K13_a_refund_gives_back_no_more_than_was_paid_at_its_rate():
    t = till()
    t.sell([item("Boor", 10000, 21), item("Korting boor", -3000, 21), item("Boek", 5000, 6)], t.seal)
    with pytest.raises(TillError, match="more than was paid at this VAT rate"):
        t.refund(1, [item("Boor", 10000, 21)], t.seal)
    t.refund(1, [item("Boor", 7000, 21)], t.seal)
    t.refund(1, [item("Boek", 5000, 6)], t.seal)
    with pytest.raises(TillError):
        t.refund(1, [item("Boor", 1, 21)], t.seal)


def test_K20_a_clock_that_was_set_back():
    clock = Clock()
    t = till(clock=clock)
    t.sell([item("Brood", 285, 6)], t.seal)
    clock.now -= 60                                                   # a correction of the clock: the time stands still
    t.sell([item("Brood", 285, 6)], t.seal)
    clock.now -= 30 * 86400
    with pytest.raises(TillError, match="set the clock first"):
        t.sell([item("Brood", 285, 6)], t.seal)
    clock.now += 31 * 86400
    t.close(t.seal)
    assert verify_day(t.report(), [t.forms[1], t.forms[2]], t.device.public)["tickets"] == 2
    times = {verify_ticket(t.forms[n], t.device.public)["record"]["t"] for n in (1, 2)}
    assert len(times) == 1


def test_K20_a_registration_outside_the_period_is_not_part_of_the_day():
    clock = Clock()
    t = till(clock=clock)
    t.sell([item("Brood", 285, 6)], t.seal)
    clock.now -= 30 * 86400
    t._now = lambda closing=False: clock.now                                        # a till as it was before the repair
    t.sell([item("Brood", 285, 6)], t.seal)
    t.close(t.seal)
    with pytest.raises(TillError, match="outside the period"):
        verify_day(t.report(), [t.forms[1], t.forms[2]], t.device.public)


@pytest.mark.parametrize("rpm, cleared", [(None, False), (0, True), (800, False)])
def test_K21_fault_codes_stay_when_the_engine_speed_is_unknown(rpm, cleared):
    class Elm:
        protocol, cleared = "6", False

        def value(self, name):
            return 0 if name == "speed_kmh" else rpm

        def clear_faults(self):
            self.cleared = True
    host, owner = door()
    elm = Elm()
    add_car_tools(host, elm)
    assert (Caller(host, owner).call("car.service.clear_faults")["op"] == "result") is cleared
    assert elm.cleared is cleared


def test_the_amounts_above_were_worked_out_right():
    """The rows of the hand-made invoices, recomputed without the module under test."""
    for raw in VALID.values():
        for base, tax, rate in re.findall(rb'TaxableAmount currencyID="EUR">([\d.]+)<.*?TaxAmount currencyID="EUR">([\d.]+)<.*?'
                                          rb"<cbc:Percent>([\d.]+)<", raw, re.S):
            assert abs(Decimal(base.decode()) * Decimal(rate.decode()) / 100 - Decimal(tax.decode())) <= Decimal("0.005")


# ---- found by a second look at the repairs themselves (R-*) ------------------------------------

def _old_list_key(rec):
    """The key as 1.0.0rc1 computed it."""
    import hashlib
    who = plain(rec["seller"]).get("vat") or " ".join(plain(rec["seller"])["name"].lower().split())
    parts = (rec["kind"], who, plain(rec["nr"]))
    return "inv-" + hashlib.blake2s("\x1f".join(parts).encode(), digest_size=10).hexdigest()


NO_VAT = re.compile(rb"<cac:PartyTaxScheme>.*?</cac:PartyTaxScheme>")
NR0208 = b'</cbc:RegistrationName><cbc:CompanyID schemeID="0208">0123456749</cbc:CompanyID>'


@pytest.mark.parametrize("raw", [
    example_ubl(nr="Fact-2026-118"),
    NO_VAT.sub(b"", example_ubl(), count=1).replace(b"</cbc:RegistrationName>", NR0208, 1)])
def test_R5_a_list_of_the_version_before_still_knows_its_invoices(tmp_path, raw):
    rec = read_ubl(raw)
    old = _old_list_key(rec)
    assert old != rec["key"]
    work = Worklist(str(tmp_path / "f.jsonl"), flow=INVOICE_FLOW, proven=("paid",))
    work.add(old, plain(rec["nr"]), plain(rec))
    (tmp_path / "in").mkdir()
    (tmp_path / "in" / "a.xml").write_bytes(raw)
    host, owner = door()
    add_invoice_tools(host, str(tmp_path / "in"), work)
    who = Caller(host, owner)
    assert who.res("inv.list", {"only": "clean"})["items"] == []
    [seen] = who.res("inv.list")["items"]
    assert (seen["known"], seen["key"]) == ("new", old)     # the key that works on the list
    (tmp_path / "in" / "b.xml").write_bytes(raw.replace(b"BE68539007547034", b"BE35310123456737"))
    forged = who.res("inv.list", {"after": "a.xml"})["items"][0]
    assert not forged["ok"] and "copy" in forged["problems"][-1]


def test_R6_a_book_whose_clock_was_ahead_can_be_closed():
    clock = Clock()
    t = till(clock=clock)
    clock.now += 30 * 86400
    t.sell([item("Brood", 285, 6)], t.seal)
    clock.now -= 30 * 86400
    with pytest.raises(TillError, match="another till name"):
        t.sell([item("Brood", 285, 6)], t.seal)
    t.close(t.seal)
    assert verify_day(t.report(), [t.forms[1]], t.device.public)["tickets"] == 1


def test_R10_a_day_in_which_an_older_till_followed_a_small_correction():
    clock = Clock()
    t = till(clock=clock)
    t._now = lambda closing=False: clock.now
    t.sell([item("Brood", 285, 6)], t.seal)
    clock.now -= 2
    t.sell([item("Brood", 285, 6)], t.seal)
    clock.now += 60
    t.close(t.seal)
    assert verify_day(t.report(), [t.forms[1], t.forms[2]], t.device.public)["tickets"] == 2


def test_R11_a_busy_file_is_not_a_broken_one(tmp_path, monkeypatch):
    """What Windows says when another program holds the lock for more than ten seconds."""
    from volmandaat import followup

    class Msvcrt:
        LK_LOCK, LK_UNLCK, busy = 1, 0, True

        def locking(self, fd, how, n):
            if how == self.LK_LOCK and self.busy:
                raise OSError(errno.EDEADLK, "Resource deadlock avoided")
    path = str(tmp_path / "f.jsonl")
    work = Worklist(path)
    work.add("a", "x")
    ms = Msvcrt()
    monkeypatch.setattr(followup, "fcntl", None)
    monkeypatch.setattr(followup, "msvcrt", ms, raising=False)
    with pytest.raises(FollowupError, match="busy.*ask again"):
        work.add("b", "x")
    new = Worklist(str(tmp_path / "new.jsonl"))
    with pytest.raises(FollowupError, match="busy.*ask again"):
        new.add("b", "x")
    ms.busy = False
    work.add("b", "x")
    assert set(Worklist(path).items) == {"a", "b"}


def test_R12_what_the_standard_allows_is_not_a_problem():
    raw = example_ubl()
    other = (b"</cac:PaymentMeans><cac:PaymentMeans><cbc:PaymentMeansCode>30</cbc:PaymentMeansCode>"
             b"<cac:PayeeFinancialAccount><cbc:ID>%s</cbc:ID></cac:PayeeFinancialAccount></cac:PaymentMeans>")
    rec = read_ubl(raw.replace(b"</cac:PaymentMeans>", other % b"12345678", 1))
    assert rec["ok"] and any("not an IBAN" in n for n in rec["notes"])
    assert not read_ubl(raw.replace(b"</cac:PaymentMeans>", other % b"BE68539007547035", 1))["ok"]
    from volmandaat.invoice import _DECIMAL
    assert all(_DECIMAL.fullmatch(x) for x in (".5", "5.", "-0.25", "3")) and not _DECIMAL.fullmatch(".")
    host, owner = door()
    add_invoice_tools(host)
    assert Caller(host, owner).res("inv.check", {"key": [1]})["ok"] is False
