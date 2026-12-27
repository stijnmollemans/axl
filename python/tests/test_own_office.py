"""An own office: client files, proposals of the assistant, and files after a person approved."""
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest
from _office import Caller, door

from volmandaat.bank import example_coda
from volmandaat.invoice import example_ubl, key, read_ubl
from volmandaat.office import Office, OfficeError, add_office_tools, claude_config, main

NOW = 1798362000        # 2026-12-27 09:00 UTC
NR, IBAN, OWN = "BE0123456749", "BE68539007547034", "BE35310123456737"


def key_of(nr):
    return key({"nr": nr, "seller": {"vat": NR}})


KEY = key_of("F2026-0412")


@pytest.fixture
def office(tmp_path):
    o = Office(str(tmp_path / "office"), clock=lambda: NOW)
    assert o.add_client("Buurtwinkel Janssens bv", "0456.789.034", [OWN]) == 1
    c = o.client(1)
    c.suppliers.confirm(NR, IBAN, "Groothandel Peeters bv")
    c.store("peeters.xml", example_ubl())
    return o


@pytest.fixture
def ai(office):
    host, owner = door()
    add_office_tools(host, office)
    return Caller(host, owner)


def booked(office, ai, account="604000"):
    pid = ai.res("book.propose", {"client": 1, "lines": [{"key": KEY, "account": account}]})["id"]
    return office.client(1).answer(pid, [KEY], lang="nl")


def test_from_invoice_to_paid(office, ai):
    c = office.client(1)
    r = ai.res("book.propose", {"client": 1, "lines": [{"key": KEY, "account": "604000"}, {"key": "BE0/x", "account": "604000"}]})
    assert r["lines"] == 1 and r["refused"][0]["key"] == "BE0/x"
    assert KEY not in c.work.items and not os.listdir(c.out)        # a proposal changes nothing
    name = c.answer(1, [KEY], lang="nl")
    with open(os.path.join(c.out, name), encoding="utf-8-sig", newline="") as f:
        head, *rows = f.read().splitlines()
    assert head.startswith("soort;nummer;datum") and len(rows) == 2
    assert rows[0].startswith("factuur;F2026-0412;2026-11-28;2026-12-28;Groothandel Peeters bv;BE0123456749;604000;6,00;249,50;")
    assert c.work.items[KEY]["state"] == "booked"

    assert ai.res("pay.propose", {"client": 1, "keys": [KEY]})["lines"] == 1
    name = c.answer(2, [KEY], day="2026-12-28")
    with open(os.path.join(c.out, name), "rb") as f:
        text = "".join(ET.fromstring(f.read()).itertext())
    for part in ("598.07", IBAN, OWN, "090933755493", "2026-12-28", "Groothandel Peeters bv"):
        assert part in text
    assert c.work.items[KEY]["state"] == "booked"                   # sent is not paid
    assert "already in a payment file" in ai.res("pay.propose", {"client": 1, "keys": [KEY]})["refused"][0]["why"]
    c.store("dec.cod", example_coda())
    assert c.settle()["paid"] and c.work.items[KEY]["state"] == "paid"
    assert [p["state"] for p in ai.res("office.proposals", {"client": 1})["items"]] == ["approved", "approved"]


def test_the_assistant_has_no_tool_that_decides(ai):
    names = set(ai.host.tools)
    assert names == {"office.clients", "office.proposals", "inv.list", "inv.check", "todo.open", "todo.get", "bank.list",
                     "bank.settle", "book.propose", "pay.propose"}
    for name in names - {"office.clients"}:
        assert ai.err(name, {})["code"]                             # no tool works without a client file


def test_a_closed_client_file_does_not_exist(office, ai):
    office.add_client("Maes bv", "BE0812345603", assistant=False)
    said = [ai.err("inv.list", {"client": n}) for n in (2, 3)]
    assert said[0] == said[1]
    assert [i["client"] for i in ai.res("office.clients")["items"]] == [1]
    office.change_client(1, assistant=False)
    assert ai.err("inv.list", {"client": 1}) == said[0]


def test_only_what_is_in_order_or_accepted_can_be_booked(office, ai):
    c = office.client(1)
    c.store("b.xml", example_ubl("B1", total_off="10"))
    c.store("other.xml", example_ubl("B2", buyer=("X nv", "BE0403170701")))
    lines = [{"key": key_of(n), "account": "604000"} for n in ("B1", "B2")]
    assert ai.res("book.propose", {"client": 1, "lines": lines})["lines"] == 0
    flagged = {i["nr"]: i for i in c.view()["look"]}
    assert flagged["B2"]["problems"] == ["buyer: addressed to another company"]
    with pytest.raises(OfficeError):
        c.accept(flagged["B1"]["file"], "0" * 8)                    # not what was on the screen
    c.accept(flagged["B1"]["file"], flagged["B1"]["digest"])
    assert ai.res("book.propose", {"client": 1, "lines": lines})["lines"] == 1


@pytest.mark.parametrize("change", [
    lambda c: c.suppliers.drop(NR, IBAN),
    lambda c: c.suppliers.confirm(NR, name="Somebody else"),
    lambda c: c.dispute(KEY),
])
def test_a_change_after_the_proposal_stops_the_payment(office, ai, change):
    booked(office, ai)
    c = office.client(1)
    ai.res("pay.propose", {"client": 1, "keys": [KEY]})
    change(c)
    before = os.listdir(c.out)
    with pytest.raises(OfficeError, match="nothing was approved"):
        c.answer(2, [KEY])
    assert os.listdir(c.out) == before and c.proposals.get(2)["state"] == "waiting"


def test_an_invoice_that_changed_on_disk_is_not_booked(office, ai):
    c = office.client(1)
    ai.res("book.propose", {"client": 1, "lines": [{"key": KEY, "account": "604000"}]})
    path = os.path.join(c.inbox, os.listdir(c.inbox)[0])
    with open(path, "r+b") as f:
        f.seek(f.read().index(b"2026-12-28"))
        f.write(b"2026-12-27")                                      # another due date
    with pytest.raises(OfficeError, match="changed after the proposal"):
        c.answer(1, [KEY])


@pytest.mark.parametrize("doc", [
    dict(credit=True), "debit", "usd",
])
def test_what_asks_for_no_transfer_is_not_paid(office, ai, doc):
    c = office.client(1)
    data = example_ubl("P1", **doc) if isinstance(doc, dict) else example_ubl("P1")
    if doc == "debit":
        data = data.replace(b"Code>30<", b"Code>59<")
    if doc == "usd":
        data = data.replace(b"EUR", b"USD")
    c.store("p.xml", data)
    key = read_ubl(data)["key"]
    r = ai.res("book.propose", {"client": 1, "lines": [{"key": key, "account": "604000"}]})
    assert r["lines"] == 1, (r, c.view()["look"])
    c.answer(1, [key])
    r = ai.res("pay.propose", {"client": 1, "keys": [key]})
    assert r["lines"] == 0 and r["refused"]


def test_some_lines_yes_and_the_others_no(office, ai):
    c = office.client(1)
    c.store("2.xml", example_ubl("F2"))
    k2 = key_of("F2")
    lines = [{"key": k, "account": "604000"} for k in (KEY, k2)]
    ai.res("book.propose", {"client": 1, "lines": lines})
    assert ai.res("book.propose", {"client": 1, "lines": lines})["lines"] == 0      # waits already
    c.answer(1, [k2])
    p = c.proposals.get(1)
    assert (p["yes"], p["no"]) == ([k2], [KEY]) and KEY not in c.work.items
    with pytest.raises(OfficeError, match="already answered"):
        c.answer(1, [KEY])
    assert ai.res("book.propose", {"client": 1, "lines": lines})["lines"] == 1      # the refused one may come back
    assert c.answer(2, []) is None and c.proposals.get(2)["state"] == "refused"


def test_a_payment_file_can_be_taken_back(office, ai):
    booked(office, ai)
    c = office.client(1)
    ai.res("pay.propose", {"client": 1, "keys": [KEY]})
    name = c.answer(2, [KEY])
    c.take_back(2)
    assert name not in os.listdir(c.out)
    assert ai.res("pay.propose", {"client": 1, "keys": [KEY]})["lines"] == 1
    c.answer(3, [KEY])
    c.store("dec.cod", example_coda())
    c.settle()
    with pytest.raises(OfficeError, match="already paid"):
        c.take_back(3)


def test_a_day_of_payment_in_the_past_is_refused(office, ai):
    booked(office, ai)
    c = office.client(1)
    ai.res("pay.propose", {"client": 1, "keys": [KEY]})
    for day in ("2026-12-26", "2028-01-01", "tomorrow", "2026-13-40"):
        with pytest.raises(OfficeError):
            c.answer(2, [KEY], day=day)


def test_a_stop_halfway_an_approval_is_finished_at_the_next_start(office, ai, monkeypatch):
    from volmandaat.office import ClientFile
    c = office.client(1)
    ai.res("book.propose", {"client": 1, "lines": [{"key": KEY, "account": "604000"}]})
    monkeypatch.setattr(ClientFile, "_finish", lambda self, p: None)
    c.answer(1, [KEY])
    assert not os.listdir(c.out)
    monkeypatch.undo()
    again = Office(office.folder, clock=lambda: NOW).client(1)
    assert os.listdir(again.out) == ["bookings-0001.csv"] and again.work.items[KEY]["state"] == "booked"
    os.remove(os.path.join(again.out, "bookings-0001.csv"))         # a person moved it: it is not made twice
    assert not os.listdir(Office(office.folder, clock=lambda: NOW).client(1).out)


def test_a_spreadsheet_gets_no_formula_from_a_supplier(office, ai):
    c = office.client(1)
    c.store("evil.xml", example_ubl("=1+1", seller=('=HYPERLINK("http://x")', NR)))
    evil = key_of("=1+1")
    ai.res("book.propose", {"client": 1, "lines": [{"key": evil, "account": "604000"}]})
    name = c.answer(1, [evil])
    with open(os.path.join(c.out, name), encoding="utf-8-sig") as f:
        text = f.read()
    assert "'=1+1" in text and "'=HYPERLINK" in text


def test_the_folder_takes_only_invoices_and_statements(office):
    c = office.client(1)
    assert c.store("../../../x y.XML", b"<a/>") == "invoice" and c.store("x y.xml", b"<a/>") == "known"
    assert all(n.endswith(".xml") for n in os.listdir(c.inbox))
    for name, data in (("a.exe", b"x"), ("a.xml", b""), ("xml", b"x")):
        with pytest.raises(OfficeError):
            c.store(name, data)


def test_a_client_file_needs_right_numbers(office):
    for bad in (("", "BE0812345603"), ("x", "BE0812345604"), ("x", "BE0456789034"), ("x", "BE0812345603", ["BE00"])):
        with pytest.raises(OfficeError):
            office.add_client(*bad)
    with open(os.path.join(office.folder, "office.json"), "w") as f:
        f.write("[]")
    with pytest.raises(OfficeError):
        office.clients()


def test_a_right_can_be_limited_to_one_client_file(office):
    import time

    from volmandaat import message as m
    from volmandaat.token import issue
    office.add_client("Maes bv", "BE0812345603")
    host, owner = door()
    add_office_tools(host, office)
    c = Caller(host, owner)
    token = issue(owner, c.agent.public, "*", ["call"], int(time.time()) + 60, lim={"client": [2, 2]}, rsc=host.signer.public)
    c.cap = {"chain": ["b64:" + m.b64e(token)]}
    assert c.res("inv.list", {"client": 2})["items"] == []
    assert c.err("inv.list", {"client": 1})["code"] == "denied"


def test_claude_starts_it_and_gets_the_tools(office, capsys):
    config = json.loads(claude_config(office.folder))["mcpServers"]["volmandaat-office"]
    say = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}},
           {"jsonrpc": "2.0", "method": "notifications/initialized"},
           {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
           {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "office__inv_list", "arguments": {"client": 1}}}]
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    p = subprocess.run([config["command"], *config["args"]], input="".join(json.dumps(s) + "\n" for s in say).encode(),
                       capture_output=True, timeout=60, env=dict(os.environ, PYTHONPATH=root))
    out = {r.get("id"): r for r in map(json.loads, p.stdout.splitlines())}
    names = {t["name"] for t in out[2]["result"]["tools"]}
    assert {"office__book_propose", "office__pay_propose", "office__office_clients"} <= names, p.stderr
    assert "F2026-0412" in json.dumps(out[3]["result"]) and not out[3]["result"].get("isError")
    assert main(["clients", "--folder", office.folder]) == 0 and "Janssens" in capsys.readouterr().out
    assert sys.executable == config["command"]


# ---- the view in the app: what only a person does ----

def _b64(data):
    import base64
    return base64.b64encode(data).decode()


def _view(tmp_path, lang="nl"):
    from volmandaat.officeview import OfficeView
    return OfficeView(Office(str(tmp_path / "o"), clock=lambda: NOW), lambda: lang)


def test_the_view_asks_for_digits_it_does_not_show(tmp_path):
    v = _view(tmp_path)
    assert v.post({"do": "add", "name": "Janssens", "vat": "BE0456789035"})["bad"] == "Dit btw-nummer klopt niet."
    assert v.post({"do": "add", "name": "Janssens", "vat": "BE0456789034", "account": OWN})["said"] == "added"
    r = v.post({"do": "file", "client": 1, "name": "p.xml", "data": _b64(example_ubl())})
    row = r["client"]["look"][0]
    assert row["confirm"] and row["iban"].endswith("????") and IBAN not in json.dumps(r) and IBAN[-4:] not in json.dumps(row)
    ask = {"do": "confirm", "client": 1, "file": row["file"], "digest": row["digest"]}
    assert "laatste vier cijfers" in v.post(dict(ask, digits="0000"))["bad"] and v.office.client(1).suppliers.view() == []
    r = v.post(dict(ask, digits="7034"))
    assert r["said"] == "confirmed" and r["client"]["count"]["clean"] == 1


def test_an_invoice_does_not_rename_a_supplier(tmp_path):
    v = _view(tmp_path)
    v.post({"do": "add", "name": "Janssens", "vat": "BE0456789034"})
    s = v.office.client(1).suppliers
    s.confirm(NR, IBAN, "Groothandel Peeters bv")
    data = example_ubl(seller=("Peeters Incasso", NR), iban="BE71096123456769")
    row = v.post({"do": "file", "client": 1, "name": "p.xml", "data": _b64(data)})["client"]["look"][0]
    v.post({"do": "confirm", "client": 1, "file": row["file"], "digest": row["digest"], "digits": "6769"})
    assert s.get(NR)["name"] == "Groothandel Peeters bv" and len(s.accounts(NR)) == 2


def test_a_person_can_do_it_without_an_assistant(tmp_path):
    v = _view(tmp_path, "fr")
    v.post({"do": "add", "name": "Janssens", "vat": "BE0456789034", "account": OWN})
    v.post({"do": "import", "client": 1, "data": _b64(f"TVA;IBAN;Nom\n{NR};{IBAN};Peeters\n".encode())})
    v.post({"do": "file", "client": 1, "name": "p.xml", "data": _b64(example_ubl())})
    r = v.post({"do": "propose", "client": 1, "kind": "book", "lines": [{"key": KEY, "account": "x"}]})
    assert r["bad"] == "Un compte général compte de 2 à 10 chiffres."
    v.post({"do": "propose", "client": 1, "kind": "book", "lines": [{"key": KEY, "account": "604 000"}]})
    was = v.waiting({"client": 1})
    assert (was["waiting"], was["client"]) == (1, 1) and v.waiting({"client": 1}) == was
    r = v.post({"do": "answer", "client": 1, "id": 1, "yes": [KEY]})
    assert v.waiting({"client": 1})["stamp"] != was["stamp"]       # the window sees that it must read again
    assert r["file"] == "bookings-0001.csv" and r["client"]["booked"][0]["eur"] == 598.07
    v.post({"do": "propose", "client": 1, "kind": "pay", "lines": [{"key": KEY}]})
    r = v.post({"do": "answer", "client": 1, "id": 2, "yes": [KEY], "day": "2026-12-28"})
    assert r["file"] == "payments-0002.xml" and "déjà" in r["client"]["booked"][0]["why"].lower()
    r = v.post({"do": "file", "client": 1, "name": "b.cod", "data": _b64(example_coda())})
    assert r["bank"]["paid"] == 1 and r["client"]["count"]["paid"] == 1 and r["client"]["done"][0]["paid"]


def test_a_broken_office_says_so_and_changes_nothing(tmp_path):
    v = _view(tmp_path)
    v.post({"do": "add", "name": "Janssens", "vat": "BE0456789034"})
    path = os.path.join(v.office.client_folder(1), "proposals.jsonl")
    with open(path, "w") as f:
        f.write('{"n":1}\n')
    r = _view(tmp_path).post({})
    assert r["broken"] and "Zet een kopie terug" in r["bad"]


def test_every_refusal_has_words_in_each_language():
    import re

    import volmandaat
    from volmandaat.apptext import refusal
    said = set()
    for name in ("office", "officeview", "suppliers", "sepa", "phone"):
        with open(os.path.join(os.path.dirname(volmandaat.__file__), name + ".py"), encoding="utf-8") as f:
            source = f.read()
        said |= {t for _, t in re.findall(r'(Office|Supplier|Sepa)Error\(f?"([^"]+)"', source)}
    said |= {"this was paid by card"}
    said.discard("nothing was approved, because of invoice {nr}: {e}")
    texts = {t.format_map({"what": "your own account", "nr": "F1", "MAX_PAYMENTS": 1000}) if "self._n" not in t
             else re.sub(r"\{.*\}", "7", t) for t in said}
    texts |= {"the check digits of the account of a supplier are wrong"}
    assert len(texts) > 40
    for text in texts:
        assert refusal(text, "nl") != text and refusal(text, "fr") != text, text
    assert refusal("nothing was approved, because of invoice F1: this was paid by card", "nl").endswith("Dit is met een kaart betaald.")


def test_claude_keeps_its_other_settings(tmp_path):
    from volmandaat.office import connect_claude
    place = tmp_path / "Claude"
    place.mkdir()
    path = place / "claude_desktop_config.json"
    path.write_text('{"theme": "dark", "mcpServers": {"other": {"command": "x"}}}')
    connect_claude(str(tmp_path / "o"), [str(place)])
    connect_claude(str(tmp_path / "o"), [str(place)])
    now = json.loads(path.read_text())
    assert now["theme"] == "dark" and set(now["mcpServers"]) == {"other", "volmandaat-office"}
    path.write_text("{broken")
    with pytest.raises(OfficeError):
        connect_claude(str(tmp_path / "o"), [str(place)])
    assert path.read_text() == "{broken"
    with pytest.raises(OfficeError):
        connect_claude(str(tmp_path / "o"), [])


def test_the_window_and_the_assistant_are_two_programs_on_one_folder(office, ai):
    window = Office(office.folder, clock=lambda: NOW)
    assert window.waiting() == {} and window.client(1).view()["proposals"] == []
    ai.res("book.propose", {"client": 1, "lines": [{"key": KEY, "account": "604000"}]})
    assert window.waiting() == {1: 1}
    window.client(1).answer(1, [KEY])
    with pytest.raises(OfficeError, match="already answered"):
        office.client(1).answer(1, [KEY])
    assert ai.res("pay.propose", {"client": 1, "keys": [KEY]})["lines"] == 1       # booked by the other program
    window.client(1).answer(2, [KEY])
    assert ai.res("pay.propose", {"client": 1, "keys": [KEY]})["lines"] == 0
    window.change_client(1, assistant=False)
    assert ai.err("inv.list", {"client": 1})["msg"] == "there is no such client file"


# ---- a first try at the bank

def test_the_window_shows_what_was_read_in_each_statement(office):
    from volmandaat.apptext import finding
    c = office.client(1)
    assert c.statements() == []
    c.store("good.cod", example_coda())
    c.store("wrong.cod", example_coda(off="1", nr=25))
    c.store("other.cod", example_coda(account=IBAN, nr=26, moves=()))
    c.store("half.cod", example_coda()[:260])
    c.store("letter.cod", b"Dear client\r\n")
    rows = {r["file"].split("-")[0]: r for r in c.statements()}
    good = rows["good"]
    assert good["ok"] and (good["nr"], good["date"], good["old"], good["new"], good["out"], good["in"], good["count"]) == (
        24, "2026-12-15", 12500, 11901.93, 598.07, 0, 1) and good["account"] == OWN
    assert [rows[k]["ok"] for k in ("wrong", "other", "half", "letter")] == [False] * 4
    said = {k: [finding(w, "nl") for w in rows[k]["why"]] for k in rows}
    assert said["wrong"] == ["Het eindsaldo klopt niet: 12500,00 + 0,00 - 598,07 is 11901,93, niet 11902,93."]
    assert said["other"] == ["Deze rekening staat niet in dit klantdossier."]
    assert said["half"] == ["Het bestand is niet volledig. Haal het opnieuw op bij uw bank."]
    assert said["letter"] == ["Dit is geen CODA-bestand: lijn 1 telt 11 tekens in plaats van 128."]
    office.change_client(1, accounts=[OWN, IBAN])
    assert {r["file"].split("-")[0]: r["ok"] for r in office.client(1).statements()}["other"]
    assert len(c.statements(most=2)) == 2


def test_the_trial_file_is_one_cent_and_on_no_list(office):
    c = office.client(1)
    name = c.trial(IBAN)
    with open(os.path.join(c.out, name), "rb") as f:
        root = ET.fromstring(f.read())
    ns = {"p": "urn:iso:std:iso:20022:tech:xsd:pain.001.001.09"}
    assert [e.text for e in root.iterfind(".//p:InstdAmt", ns)] == ["0.01"]
    assert [e.text for e in root.iterfind(".//p:IBAN", ns)] == [OWN, IBAN]
    assert not c.work.items and not c.proposals.all()
    for bad in (OWN, "BE68539007547035", "", "US00"):
        with pytest.raises(OfficeError):
            c.trial(bad)


def test_the_window_offers_no_telephone_while_the_service_refuses_its_page(office):
    """ntfy.sh refuses what a web page of others sends: linking could only fail."""
    from volmandaat import app, phone
    from volmandaat.officeview import OfficeView
    view = OfficeView(office, lambda: "nl")
    assert phone.READY is False and view.phone is None and view.post({})["phone"] is None
    for do in ("phone-link", "phone-code", "phone-stop", "phone-remove"):
        with pytest.raises(ValueError):
            view.post({"do": do, "code": "123456"})
    page = app.AppPage(lang="nl")
    assert page.office.phone is None
    page.office.close()
    assert not os.path.exists(os.path.join(office.folder, "phone.json"))


def test_the_window_links_a_telephone_and_shows_it(office):
    from _phone import SoftPhone

    from volmandaat.officeview import OfficeView
    view = OfficeView(office, lambda: "nl", telephone=True)
    before = view.waiting({"client": 1})["stamp"]
    assert view.post({})["phone"] == {"state": "off"}
    v = view.post({"do": "phone-link"})["phone"]
    assert v["state"] == "linking" and view.waiting({"client": 1})["stamp"] != before
    assert view.post({"do": "phone-code", "code": "000 000"})["bad"].startswith("Geen enkele telefoon")
    soft = SoftPhone()
    view.phone._linking.hear(soft.link(v["url"])[1])
    r = view.post({"do": "phone-code", "code": soft.code})
    assert r["said"] == "phone" and r["phone"]["state"] == "on" and r["phone"]["name"] == "iPhone"
    assert view.post({"do": "phone-remove"})["phone"] == {"state": "off"}
    assert view.post({"do": "trial", "client": 1, "account": "BE68 5390 0754 7034"})["said"] == "trial"
