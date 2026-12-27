"""The payment file for the bank."""
import datetime
import xml.etree.ElementTree as ET

import pytest

from volmandaat.sepa import SepaError, credit_transfer, latin

OWN = "BE35310123456737"
PAY = {"id": "2026-0412", "name": "Groothandel Peeters & Zoon bv", "iban": "BE68 5390 0754 7034", "eur": "598.07",
       "ref": "+++090/9337/55493+++"}
NS = {"p": "urn:iso:std:iso:20022:tech:xsd:pain.001.001.09"}


def make(*payments, **k):
    a = dict(name="Café Janssens bv", iban=OWN, day="2026-12-29", message_id="VM-1-20261228")
    a.update(k)
    return credit_transfer(a["name"], a["iban"], a["day"], payments, a["message_id"], datetime.datetime(2026, 12, 28, 9, 0))


def test_the_file_says_who_pays_whom_and_adds_up():
    xml = make(PAY, dict(PAY, id="77", eur=10, ref="RF18539007547034"), dict(PAY, id="78", eur="0.10", ref="factuur n° 12"),
               dict(PAY, id="79", ref=None))
    root = ET.fromstring(xml)

    def all_of(path):
        return [e.text for e in root.findall(".//p:" + path, NS)]
    assert all_of("NbOfTxs") == ["4", "4"] and all_of("CtrlSum") == ["1206.24"] * 2
    assert all_of("DbtrAcct/p:Id/p:IBAN") == [OWN] and all_of("CdtrAcct/p:Id/p:IBAN") == ["BE68539007547034"] * 4
    assert all_of("InstdAmt") == ["598.07", "10.00", "0.10", "598.07"]
    assert all_of("Cdtr/p:Nm")[0] == "Groothandel Peeters + Zoon bv" and all_of("Dbtr/p:Nm") == ["Cafe Janssens bv"]
    assert all_of("Issr") == ["BBA", "ISO"] and all_of("CdtrRefInf/p:Ref") == ["090933755493", "RF18539007547034"]
    assert all_of("Ustrd") == ["factuur n 12"] and all_of("ReqdExctnDt/p:Dt") == ["2026-12-29"]


@pytest.mark.parametrize("bad", [dict(eur=0), dict(eur=-1), dict(eur="1.005"), dict(eur="NaN"), dict(eur="1E400"), dict(eur="x"),
                                 dict(iban="BE68539007547035"), dict(iban=""), dict(iban=OWN), dict(name="  "),
                                 dict(iban="BR1500000000000010932840814P2")])
def test_one_wrong_payment_and_there_is_no_file(bad):
    with pytest.raises(SepaError):
        make(PAY, dict(PAY, **bad))


def test_the_frame_is_checked_too():
    for k in (dict(iban="BE00"), dict(name="漢"), dict(day="29/12/2026"), dict(message_id="a/b"), dict(message_id="x" * 36)):
        with pytest.raises(SepaError):
            make(PAY, **k)
    with pytest.raises(SepaError):
        make()


def test_text_of_a_sender_cannot_break_out():
    assert latin("</Nm><Amt>é//ß\n漢", 70) == "Nm Amt e/ss"
    assert b"<evil" not in make(dict(PAY, name="<evil/>", ref="]]><evil/>", id="<evil/>"))
