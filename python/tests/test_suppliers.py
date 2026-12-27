"""The supplier list, and what it and the client's own number say about an invoice."""
import pytest
from _office import Caller, door

from volmandaat.followup import INVOICE_FLOW, Worklist
from volmandaat.invoice import add_invoice_tools, example_ubl, read_ubl
from volmandaat.suppliers import SupplierError, Suppliers, number_of

NR, IBAN, OTHER = "BE0123456749", "BE68539007547034", "BE43068999999501"


def test_a_number_has_one_spelling():
    assert number_of("BE 0123.456.749") == number_of("0123456749") == number_of("123.456.749") == NR
    assert number_of("BE0123456748") is None and number_of("") is None and number_of("hello") is None
    assert number_of("nl 001234567B01") == "NL001234567B01"


def test_the_list_keeps_what_a_person_confirmed(tmp_path):
    path = str(tmp_path / "s.jsonl")
    s = Suppliers(path)
    assert s.accounts(NR) is None
    assert s.confirm(NR, IBAN, "Groothandel Peeters bv") and not s.confirm("0123.456.749", "BE68 5390 0754 7034")
    assert s.confirm(NR, OTHER)
    again = Suppliers(path)
    assert again.get(NR) == {"name": "Groothandel Peeters bv", "accounts": [IBAN, OTHER]}
    again.drop(NR, OTHER)
    assert s.accounts(NR) == {IBAN}         # written by another program, seen by this one
    for bad in ((NR, "BE68539007547035"), ("BE0123456748", IBAN), ("", IBAN)):
        with pytest.raises(SupplierError):
            s.confirm(*bad)
    with pytest.raises(SupplierError):
        s.drop(NR, OTHER)


def test_a_changed_file_is_refused(tmp_path):
    path = tmp_path / "s.jsonl"
    Suppliers(str(path)).confirm(NR, IBAN, "Peeters")
    path.write_bytes(path.read_bytes().replace(IBAN.encode(), OTHER.encode()))
    with pytest.raises(SupplierError, match="line 1"):
        Suppliers(str(path))


@pytest.mark.parametrize("data", [
    "Naam;Btw-nummer;IBAN\nPeeters;BE 0123.456.749;BE68 5390 0754 7034\nFout;BE0123456749;BE00\n;;\nZonder;0812.345.603;\n".encode("utf-8-sig"),
    "N° TVA\tNom\tCompte bancaire\r\n0123456749\tPeeters\tBE68539007547034\r\nx\tFautif\tBE68539007547034\r\n0812345603\tCaf\xe9\t\r\n".encode("cp1252"),
])
def test_an_export_of_a_bookkeeping_package_is_read(data):
    s = Suppliers()
    assert s.import_csv(data) == {"new": 2, "known": 0, "wrong": 1}
    assert s.import_csv(data) == {"new": 0, "known": 2, "wrong": 1}
    assert s.accounts(NR) == {IBAN} and s.accounts("BE0812345603") == set()


def test_an_export_without_the_two_columns_is_refused():
    for data in (b"", b"a;b\n1;2\n", b"Naam;IBAN\nx;BE68539007547034\n", b"\xff\xfe\x00"):
        with pytest.raises(SupplierError):
            Suppliers().import_csv(data)


# ---- held against an invoice ----

def _inbox(tmp_path, **docs):
    for name, data in docs.items():
        (tmp_path / f"{name}.xml").write_bytes(data)
    return str(tmp_path)


def test_an_invoice_for_another_company_is_held_back(tmp_path):
    host, owner = door()
    odd = example_ubl("3").replace(b"<cbc:CompanyID>BE0456789034</cbc:CompanyID>", b"")
    add_invoice_tools(host, _inbox(tmp_path, a=example_ubl("1"), b=example_ubl("2", buyer=("X nv", "BE0403170701")), c=odd),
                      buyer="BE0456789034")
    a, b, c = Caller(host, owner).res("inv.list")["items"]
    assert a["ok"] and b["problems"] == ["buyer: addressed to another company"]
    assert "buyer: no number of the customer on the invoice" in c["problems"]


def test_an_unknown_supplier_or_account_is_held_back(tmp_path):
    host, owner = door()
    known = Suppliers()
    work = Worklist(flow=INVOICE_FLOW)
    add_invoice_tools(host, _inbox(tmp_path, a=example_ubl("1")), work, suppliers=known)
    c = Caller(host, owner)

    def problems():
        return c.res("inv.list")["items"][0]["problems"]
    assert problems() == ["supplier: not on the supplier list"]
    known.confirm(NR, OTHER)
    assert problems() == ["account: not confirmed for this supplier"]
    known.confirm(NR, IBAN)
    assert problems() == []
    assert c.res("inv.check", {"nr": "9", "date": "2026-12-01", "total": 1, "seller": {"vat": NR}, "iban": "BE71096123456769"}
                 )["problems"] == ["account: not confirmed for this supplier"]


def test_a_record_says_when_no_transfer_is_expected():
    doc = example_ubl()
    assert "means" not in read_ubl(doc)
    for code, word in ((b"49", "debit"), (b"59", "debit"), (b"48", "card")):
        assert read_ubl(doc.replace(b"Code>30<", b"Code>" + code + b"<"))["means"] == word
