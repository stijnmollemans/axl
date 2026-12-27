"""A payment file for the bank: a SEPA credit transfer in the ISO 20022 form pain.001.001.09.

    xml = credit_transfer("Buurtwinkel Janssens bv", "BE35310123456737", "2026-12-29",
                          [{"id": "2026-0412", "name": "Groothandel Peeters bv", "iban": "BE68539007547034",
                            "eur": "598.07", "ref": "+++090/9337/55493+++"}], "VM-1-20261228")

The file asks the bank for nothing by itself: a person uploads it and signs there. The layout
follows the Febelfin standard for credit transfers (2025). A bank can have rules of its own; try a
small file first. Standard library only. Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import datetime
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from xml.sax.saxutils import escape

from .invoice import _squeeze, creditor_ref_ok, iban_ok, structured_ref

MAX_PAYMENTS = 1000
MAX_EUR = Decimal("999999999.99")
# the countries whose accounts a SEPA transfer reaches
SEPA = frozenset("AD AL AT BE BG CH CY CZ DE DK EE ES FI FR GB GI GR HR HU IE IS IT LI LT LU LV MC MD ME MK MT NL NO PL PT "
                 "RO RS SE SI SK SM VA".split())
_LETTERS = {"ß": "ss", "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE", "ø": "o", "Ø": "O", "ł": "l", "Ł": "L", "đ": "d", "Đ": "D",
            "&": "+", "’": "'", "‘": "'", "–": "-", "—": "-", "_": "-", "@": "(at)"}
_ID = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,33}[A-Za-z0-9])?")


class SepaError(ValueError):
    """This payment cannot stand in a file. The text is made here."""


def latin(text, size):
    """Text in the letters that every SEPA bank takes, cut to size."""
    out = "".join(_LETTERS.get(c, c) for c in str(text))
    out = "".join(c for c in unicodedata.normalize("NFKD", out) if not unicodedata.combining(c))
    out = " ".join(re.sub(r"[^A-Za-z0-9/?:().,'+ -]", " ", out).split())
    return re.sub(r"/{2,}", "/", out)[:size].strip(" /")


def _euro(value):
    try:
        d = Decimal(str(value))
        cents = d.quantize(Decimal("0.01"))
    except InvalidOperation:        # also for what is no number, infinite or far too large
        raise SepaError("the amount is not a number a bank can pay") from None
    if d != cents or not 0 < d <= MAX_EUR:
        raise SepaError("the amount must be above zero, in whole cents")
    return cents


def _account(iban, what):
    s = _squeeze(str(iban or "")).upper()
    if not iban_ok(s):
        raise SepaError(f"the check digits of {what} are wrong")
    if s[:2] not in SEPA:
        raise SepaError(f"{what} is outside the SEPA area")
    return s


def _about(ref):
    """What the payment is for: a structured communication, an RF reference or free text."""
    ogm = structured_ref(ref) if ref else None
    if ogm:
        code, issuer = re.sub(r"\D", "", ogm), "BBA"
    elif ref and creditor_ref_ok(ref):
        code, issuer = _squeeze(str(ref)).upper(), "ISO"
    else:
        text = latin(ref or "", 140)
        return f"<RmtInf><Ustrd>{escape(text)}</Ustrd></RmtInf>" if text else ""
    return ("<RmtInf><Strd><CdtrRefInf><Tp><CdOrPrtry><Cd>SCOR</Cd></CdOrPrtry>"
            f"<Issr>{issuer}</Issr></Tp><Ref>{code}</Ref></CdtrRefInf></Strd></RmtInf>")


def credit_transfer(name, iban, day, payments, message_id, now=None):
    """The file as bytes. day: YYYY-MM-DD, when the bank should pay. payments: dicts with id, name,
    iban, eur and, when there is one, ref. Raises SepaError, also for one wrong payment."""
    if not 1 <= len(payments) <= MAX_PAYMENTS:
        raise SepaError(f"a file holds 1 to {MAX_PAYMENTS} payments")
    if not _ID.fullmatch(message_id):
        raise SepaError("the message id holds letters, digits, dot and dash, at most 35")
    try:
        day = datetime.date.fromisoformat(day).isoformat()
    except (TypeError, ValueError):
        raise SepaError("the day is not a date as YYYY-MM-DD") from None
    debtor, own = latin(name, 70), _account(iban, "your own account")
    if not debtor:
        raise SepaError("the name of the payer is missing")
    rows, total = [], Decimal(0)
    for p in payments:
        eur, to, who = _euro(p["eur"]), _account(p["iban"], "the account of a supplier"), latin(p["name"], 70)
        if not who:
            raise SepaError("the name of a supplier is missing")
        if to == own:
            raise SepaError("a payment goes to your own account")
        total += eur
        rows.append(f"<CdtTrfTxInf><PmtId><EndToEndId>{escape(latin(p['id'], 35) or 'NOTPROVIDED')}</EndToEndId></PmtId>"
                    f"<Amt><InstdAmt Ccy=\"EUR\">{eur}</InstdAmt></Amt><Cdtr><Nm>{escape(who)}</Nm></Cdtr>"
                    f"<CdtrAcct><Id><IBAN>{to}</IBAN></Id></CdtrAcct>{_about(p.get('ref'))}</CdtTrfTxInf>")
    made = (now or datetime.datetime.now()).strftime("%Y-%m-%dT%H:%M:%S")
    sums = f"<NbOfTxs>{len(rows)}</NbOfTxs><CtrlSum>{total}</CtrlSum>"
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<Document xmlns="urn:iso:std:iso:20022:tech:xsd:pain.001.001.09">'
            f"<CstmrCdtTrfInitn><GrpHdr><MsgId>{message_id}</MsgId><CreDtTm>{made}</CreDtTm>{sums}"
            f"<InitgPty><Nm>{escape(debtor)}</Nm></InitgPty></GrpHdr><PmtInf><PmtInfId>{message_id}</PmtInfId>"
            f"<PmtMtd>TRF</PmtMtd>{sums}<PmtTpInf><SvcLvl><Cd>SEPA</Cd></SvcLvl></PmtTpInf><ReqdExctnDt><Dt>{day}</Dt>"
            f"</ReqdExctnDt><Dbtr><Nm>{escape(debtor)}</Nm></Dbtr><DbtrAcct><Id><IBAN>{own}</IBAN></Id></DbtrAcct>"
            "<DbtrAgt><FinInstnId><Othr><Id>NOTPROVIDED</Id></Othr></FinInstnId></DbtrAgt><ChrgBr>SLEV</ChrgBr>"
            f"{''.join(rows)}</PmtInf></CstmrCdtTrfInitn></Document>\n").encode()
