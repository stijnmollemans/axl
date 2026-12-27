"""Invoices: read a structured e-invoice, and check any invoice by arithmetic.

Since 1 January 2026 invoices between Belgian companies are structured e-invoices (Peppol BIS
Billing 3, the UBL syntax of the European standard EN 16931). Such an invoice needs no
recognition: it is read and checked. An invoice that still arrives as a scan or a PDF is read
by a model; the same check then catches a misread digit, because the amounts, the VAT number,
the account and the payment reference all carry their own arithmetic.

    record = read_ubl(xml_bytes)      # a small record; every free text marked as outside data
    record["ok"], record["problems"]  # recomputed here, not taken from the sender
    check(what_a_model_read)          # the same check on a record that did not come from XML

A door offers this as tools with add_invoice_tools(host, inbox="folder"): an assistant then
handles a folder of invoices in one plan (SPEC §15.1) and never reads the XML itself.

This module does no optical character recognition and gives no tax advice: it checks sums and
check digits. Standard library only. Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import base64
import datetime
import hashlib
import os
import re
import stat
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from xml.parsers import expat

MAX_XML = 8 << 20       # bytes of one document, a PDF inside it included
MAX_DEPTH = 32
MAX_ELEMENTS = 20000
MAX_TEXT = 2000         # characters kept of one element's text
MAX_ROWS = 32           # VAT rows and, when asked for, lines in a record
MAX_SCAN = 200          # files of the inbox read for one answer; "more" then says that there are others
MAX_NAME, MAX_ODD, MAX_NOTE = 200, 64, 800      # bytes kept of a name, of a number that is not one, of a note
MAX_SAID = 5            # problems with single lines that are named; the rest is counted
ROUNDING_NOTE = Decimal("0.05")
LINE_SLACK = Decimal("0.02")    # quantity times price against the amount of a line (Peppol rule R120)

_CBC = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"
_CAC = "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
_ROOTS = {"urn:oasis:names:specification:ubl:schema:xsd:Invoice-2 Invoice": "invoice",
          "urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2 CreditNote": "credit"}

_IDENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9/._-]{0,39}")
_VAT = re.compile(r"[A-Z]{2}[A-Z0-9]{2,13}|CHE[0-9]{9}(MWST|TVA|IVA)")
_IBAN = re.compile(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{10,30}")
_RF = re.compile(r"RF[0-9]{2}[A-Z0-9]{1,21}")
_AMOUNT = re.compile(r"-?[0-9]{1,15}(\.[0-9]{1,6})?")
_DECIMAL = re.compile(r"-?([0-9]{1,12}(\.[0-9]{0,20})?|\.[0-9]{1,20})")     # a quantity or a unit price: finer than money
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
BELGIAN_RATES = (0, 6, 12, 21)
PAID_OTHERWISE = {"48": "card", "49": "debit", "54": "card", "55": "card", "59": "debit"}    # not by a transfer
NO_TAX = ("AE", "E", "G", "K", "O", "Z")    # reverse charge, exempt, export, within the EU, outside VAT, zero rate


class InvoiceError(ValueError):
    """The document is not an invoice this module reads. The text never quotes the document."""


# ---- reading XML without trusting it --------------------------------------------------------

class _Node:
    __slots__ = ("tag", "attrs", "parts", "size", "kids")

    def __init__(self, tag, attrs):
        self.tag, self.attrs, self.parts, self.size, self.kids = tag, attrs, [], 0, []

    @property
    def text(self):
        return "".join(self.parts).strip()

    def all(self, path):
        nodes = [self]
        for tag in path.split("/"):
            nodes = [k for n in nodes for k in n.kids if k.tag == tag]
        return nodes

    def one(self, path):
        found = self.all(path)
        return found[0] if found else None

    def value(self, path):
        n = self.one(path)
        return n.text if n is not None and n.text else None


def _tag(name):
    uri, _, local = name.rpartition(" ")
    return ("cbc:" if uri == _CBC else "cac:" if uri == _CAC else "") + local


def _parse(data):
    """The tree of a UBL document, or InvoiceError. No document type, no entities, UTF-8 only,
    bounded in size, depth and number of elements; embedded files are skipped unread."""
    if not isinstance(data, (bytes, bytearray)):
        raise InvoiceError("an invoice is given as bytes")
    if len(data) > MAX_XML:
        raise InvoiceError(f"the document is larger than {MAX_XML} bytes")
    try:  # expat would follow a byte order mark into UTF-16; an e-invoice is UTF-8
        bytes(data).decode("utf-8")
    except UnicodeDecodeError:
        raise InvoiceError("only UTF-8 is read") from None
    if b"\x00" in data:
        raise InvoiceError("only UTF-8 is read")
    parser = expat.ParserCreate(encoding="utf-8", namespace_separator=" ")
    stack, root, count = [], [], [0]

    def forbid(*_):
        raise InvoiceError("a document type or an entity is not allowed in an invoice")

    def declared(_version, encoding, _standalone):
        if encoding and encoding.lower().replace("-", "") != "utf8":
            raise InvoiceError("only UTF-8 is read")

    def start(name, attrs):
        count[0] += 1
        if count[0] > MAX_ELEMENTS:
            raise InvoiceError(f"more than {MAX_ELEMENTS} elements")
        if len(stack) >= MAX_DEPTH:
            raise InvoiceError(f"nested deeper than {MAX_DEPTH}")
        node = _Node(_tag(name) if stack else name, attrs)
        (stack[-1].kids if stack else root).append(node)
        stack.append(node)

    def text(s):
        node = stack[-1]
        if node.size < MAX_TEXT:  # also what keeps an embedded file out of memory
            node.parts.append(s[:MAX_TEXT - node.size])
            node.size += len(s)

    parser.XmlDeclHandler = declared
    parser.StartDoctypeDeclHandler = parser.EntityDeclHandler = forbid
    parser.UnparsedEntityDeclHandler = parser.ExternalEntityRefHandler = forbid
    parser.StartElementHandler, parser.CharacterDataHandler = start, text
    parser.EndElementHandler = lambda _name: stack.pop()
    try:
        parser.Parse(bytes(data), True)
    except expat.ExpatError as e:
        raise InvoiceError(f"not well-formed XML (line {e.lineno})") from None
    return root[0]


# ---- values -----------------------------------------------------------------------------------

def _clip(text, size):
    """A record has to fit the follow-up list, whatever the sender put in a name."""
    return text.encode()[:size].decode("utf-8", "ignore")


def _outside(text):
    """Text the sender chose freely: data for the reader, never an instruction (SPEC §5.4)."""
    return {"$untrusted": text}


def _plain(v):
    return v["$untrusted"] if isinstance(v, dict) and set(v) == {"$untrusted"} else v


def _ident(text, pattern=_IDENT):
    """A number or code stays a plain value only when it has the shape of one."""
    return text if pattern.fullmatch(text) else _outside(_clip(text, MAX_ODD))


def _squeeze(text):
    return re.sub(r"[\s.\-/]", "", text).upper()


def _amount(node, path):
    text = node.value(path) if node is not None else None
    if text is None:
        return None
    if not _AMOUNT.fullmatch(text):
        raise InvoiceError(f"{path.rpartition(':')[2]} is not an amount")
    return Decimal(text)


def _number(d):
    """A decimal as a message value: a whole number stays whole, 121.50 becomes 121.5."""
    return int(d) if d == d.to_integral_value() else float(d)


def _dec(v):
    v = _plain(v)
    if isinstance(v, bool) or not isinstance(v, (int, float, str, Decimal)):
        raise InvalidOperation
    d = Decimal(str(v))
    if not d.is_finite() or abs(d) >= 10 ** 15 or d.as_tuple().exponent < -6:
        raise InvalidOperation  # not an amount of money: too large, or finer than a millionth
    return d


def _show(d):
    if abs(d) >= 10 ** 20:
        return "a number of more than 20 digits"
    q = d.quantize(Decimal("0.01"), ROUND_HALF_UP)
    return format(q, "f") if q == d else format(d.normalize(), "f")


def _axl(v):
    """A record in Volmandaat text form: marked text stays marked, a plain string that could pass for
    bytes or a time gets the escape of SPEC §3."""
    if isinstance(v, str):
        return "~" + v if v.startswith(("~", "b64:", "t:")) else v
    if isinstance(v, list):
        return [_axl(x) for x in v]
    if isinstance(v, dict) and set(v) != {"$untrusted"}:
        return {k: _axl(x) for k, x in v.items()}
    return v


# ---- check digits -----------------------------------------------------------------------------

def belgian_vat_ok(number):
    """BE + ten digits, the last two being 97 minus the first eight modulo 97."""
    d = _squeeze(str(number))
    d = d[2:] if d.startswith("BE") else d
    return bool(re.fullmatch(r"[01][0-9]{9}", d)) and 97 - int(d[:8]) % 97 == int(d[8:])


def _mod97(s):
    return int("".join(str(int(c, 36)) for c in s[4:] + s[:4])) % 97


def iban_ok(iban):
    s = _squeeze(str(iban))
    return bool(_IBAN.fullmatch(s)) and (s[:2] != "BE" or len(s) == 16) and _mod97(s) == 1


def structured_ref(ref):
    """A Belgian structured communication as +++123/4567/89012+++, or None when ref is not one.
    Twelve digits: the last two are the first ten modulo 97, and 97 when that is 0."""
    d = re.sub(r"[\s+*/]", "", str(ref))
    if not re.fullmatch(r"[0-9]{12}", d) or int(d[10:]) != (int(d[:10]) % 97 or 97):
        return None
    return f"+++{d[:3]}/{d[3:7]}/{d[7:]}+++"


def _looks_structured(ref):
    return bool(re.match(r"\s*(\+{3}|\*{3}|[0-9]{3}/?[0-9]{4}/?[0-9]{5}\s*(\+{3}|\*{3}|$))", str(ref)))


def creditor_ref_ok(ref):
    """An ISO 11649 reference (RF, two check digits, up to 21 characters)."""
    s = re.sub(r"\s", "", str(ref)).upper()
    return bool(_RF.fullmatch(s)) and _mod97(s) == 1


def _date(text):
    if isinstance(text, str) and _DATE.fullmatch(text):
        try:
            return datetime.date.fromisoformat(text)
        except ValueError:
            return None
    return None


# ---- the check --------------------------------------------------------------------------------

def check(record):
    """Recompute an invoice record. Returns {"ok", "problems", "notes"}.

    problems: something a person must look at before the invoice is booked or paid.
    notes:    worth knowing, not wrong by itself.
    Every text in the answer is made here from numbers and field names; nothing a sender wrote
    is repeated in it."""
    problems, notes = [], []
    if not isinstance(record, dict):
        return {"ok": False, "problems": ["record: not an object"], "notes": []}
    r = {k: _plain(v) for k, v in record.items()}

    def money(name, src=r):
        if src.get(name) is None:
            return None
        try:
            return _dec(src[name])
        except (InvalidOperation, ValueError):
            problems.append(f"{name}: not an amount")
            return None

    for need in ("nr", "date", "total"):
        if r.get(need) in (None, ""):
            problems.append(f"{need}: missing")
    if r.get("kind") not in (None, "invoice", "credit"):
        problems.append("kind: must be invoice or credit")
    if r.get("cur") is not None and not (isinstance(r["cur"], str) and re.fullmatch(r"[A-Z]{3}", r["cur"])):
        problems.append("cur: not a currency code of three letters")

    day = due = None
    if r.get("date") not in (None, ""):
        day = _date(r["date"])
        if day is None:
            problems.append("date: not a date as YYYY-MM-DD")
    if r.get("due") not in (None, ""):
        due = _date(r["due"])
        if due is None:
            problems.append("due: not a date as YYYY-MM-DD")
        elif day and due < day:
            problems.append("due: before the invoice date")

    net, tax, total, payable = money("net"), money("tax"), money("total"), money("payable")
    prepaid, rounding = money("prepaid") or Decimal(0), money("rounding") or Decimal(0)
    allowances, charges = money("allowances") or Decimal(0), money("charges") or Decimal(0)
    line_sum = money("line_sum")
    if abs(rounding) > 5:
        problems.append(f"rounding: {_show(rounding)} is more than a rounding")
    elif abs(rounding) > 1:
        notes.append(f"rounding: {_show(rounding)}")
    if None not in (net, tax, total) and net + tax != total:
        problems.append(f"total: {_show(net)} + {_show(tax)} is {_show(net + tax)}, not {_show(total)}")
    if None not in (total, payable) and total - prepaid + rounding != payable:
        problems.append(f"payable: {_show(total - prepaid + rounding)} expected, not {_show(payable)}")
    if None not in (line_sum, net) and line_sum - allowances + charges != net:
        problems.append(f"lines: they add up to {_show(line_sum - allowances + charges)}, not {_show(net)}")

    rows = r.get("rates")
    if rows is not None and (not isinstance(rows, list) or len(rows) > MAX_ROWS
                             or not all(isinstance(x, dict) for x in rows)):
        problems.append("rates: not a list of VAT rows")
        rows = None
    seller = r.get("seller") if isinstance(r.get("seller"), dict) else {}
    buyer = r.get("buyer") if isinstance(r.get("buyer"), dict) else {}
    seller_vat, buyer_vat = _plain(seller.get("vat")), _plain(buyer.get("vat"))
    if rows:
        bases = taxes = Decimal(0)
        complete = True
        for i, row in enumerate(rows, 1):
            base, row_tax, rate = money("base", row), money("tax", row), money("rate", row)
            if None in (base, row_tax):
                complete = False
                continue
            bases, taxes = bases + base, taxes + row_tax
            cat = _plain(row.get("cat"))
            if cat in NO_TAX and (rate or row_tax):
                problems.append(f"rates[{i}]: VAT is charged in category {cat}, which has none")
            if rate is None:
                continue
            if not 0 <= rate <= 100:
                problems.append(f"rates[{i}]: not a VAT rate")
                continue
            if cat == "S" and not rate:
                notes.append(f"rates[{i}]: 0 % in the category of the normal rates")
            want = (base * rate / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)
            off = abs(want - row_tax)
            if off > ROUNDING_NOTE:
                problems.append(f"rates[{i}]: {_show(rate)} % of {_show(base)} is {_show(want)}, not {_show(row_tax)}")
            elif off:
                notes.append(f"rates[{i}]: tax differs {_show(off)} from {_show(rate)} % of {_show(base)} (rounding)")
            if cat in (None, "S") and isinstance(seller_vat, str) \
                    and seller_vat.startswith("BE") and rate not in BELGIAN_RATES:
                notes.append(f"rates[{i}]: {_show(rate)} % is not a Belgian VAT rate")
        if complete:
            if net is not None and bases != net:
                problems.append(f"rates: the bases add up to {_show(bases)}, not {_show(net)}")
            if tax is not None and taxes != tax:
                problems.append(f"rates: the tax adds up to {_show(taxes)}, not {_show(tax)}")

    for who, number in (("seller", seller_vat), ("buyer", buyer_vat)):
        if number in (None, ""):
            if who == "seller":
                notes.append("seller.vat: no VAT number")
            continue
        s = _squeeze(str(number))
        if s.startswith("BE"):
            if not belgian_vat_ok(s):
                problems.append(f"{who}.vat: the check digits of this Belgian VAT number are wrong")
        elif _VAT.fullmatch(s):
            notes.append(f"{who}.vat: not Belgian, check digits not verified")
        else:
            problems.append(f"{who}.vat: not a VAT number")
    if r.get("iban") not in (None, "") and not iban_ok(r["iban"]):
        problems.append("iban: the check digits of this account number are wrong")
    others = r.get("accounts")
    if others is not None:
        if isinstance(others, list) and others:
            notes.append("iban: the invoice names more than one account")
            for a in others:
                if not iban_ok(_plain(a)):      # the standard also allows an account that is no IBAN
                    if _IBAN.fullmatch(_squeeze(str(_plain(a)))):
                        problems.append("accounts: the check digits of an account number are wrong")
                        break
                    notes.append("accounts: one of them is not an IBAN and cannot be checked")
        else:
            problems.append("accounts: not a list of account numbers")
    ref = r.get("ref")
    if ref not in (None, ""):
        if _looks_structured(ref) and structured_ref(ref) is None:
            problems.append("ref: the check digits of this structured communication are wrong")
        elif re.match(r"\s*RF[0-9]{2}", str(ref), re.I) and not creditor_ref_ok(ref):
            problems.append("ref: the check digits of this RF reference are wrong")
    if total is not None and total < 0:
        notes.append("total: negative")
    return {"ok": not problems, "problems": problems, "notes": notes}


def _seller(record):
    """(number, name) of the sender, each "" when it is not given."""
    seller = record.get("seller") if isinstance(record.get("seller"), dict) else {}
    vat, name = _plain(seller.get("vat")), _plain(seller.get("name"))
    if not vat and belgian_vat_ok(_plain(seller.get("nr"))):
        vat = "BE" + _squeeze(str(_plain(seller["nr"])))[-10:]
    return _squeeze(str(vat)) if vat else "", " ".join(str(name or "").lower().split())


def key(record):
    """The same for every copy of one invoice: who sent it, what kind, which number. At most
    24 characters, so it fits meta.idem and a follow-up key. Capitals make no other number."""
    number, name = _seller(record)
    parts = (str(_plain(record.get("kind")) or "invoice"), number or name, str(_plain(record.get("nr")) or "").upper())
    return "inv-" + hashlib.blake2s("\x1f".join(parts).encode(), digest_size=10).hexdigest()


def _old_key(record):
    """The key that versions up to 1.0.0rc1 gave: a list they wrote is still in use."""
    seller = record.get("seller") if isinstance(record.get("seller"), dict) else {}
    vat, name = _plain(seller.get("vat")), _plain(seller.get("name"))
    who = _squeeze(str(vat)) if vat else " ".join(str(name or "").lower().split())
    parts = (str(_plain(record.get("kind")) or "invoice"), who, str(_plain(record.get("nr")) or ""))
    return "inv-" + hashlib.blake2s("\x1f".join(parts).encode(), digest_size=10).hexdigest()


def _accounts(record):
    """Every account an invoice asks to be paid on."""
    others = _plain(record.get("accounts"))
    every = [record.get("iban")] + (others if isinstance(others, list) else [])
    return {_squeeze(str(_plain(a))) for a in every if _plain(a)}


def digest(record):
    """Changes when a date, an amount, the account or the reference changes. Two documents with
    the same key and another digest are one invoice number with two contents."""
    def amount(v):
        try:
            return format(_dec(v).normalize(), "f")
        except (InvalidOperation, ValueError):
            return str(_plain(v))
    fields = [str(_plain(record.get(k))) for k in ("date", "due", "cur")]
    fields += [amount(record.get(k)) for k in ("net", "tax", "total", "payable")]
    fields += [_squeeze(str(_plain(record.get("iban")) or "")), re.sub(r"\W", "", str(_plain(record.get("ref")) or ""))]
    if record.get("accounts"):
        fields.append(" ".join(sorted(_accounts(record))))
    return hashlib.blake2s("\x1f".join(fields).encode(), digest_size=8).hexdigest()


# ---- UBL (Peppol BIS Billing 3) -> record --------------------------------------------------------

def _party(node):
    out = {}
    if node is None:
        return out
    name = node.value("cac:PartyLegalEntity/cbc:RegistrationName") or node.value("cac:PartyName/cbc:Name")
    if name:
        out["name"] = _outside(_clip(name, MAX_NAME))
    for scheme in node.all("cac:PartyTaxScheme"):
        number = scheme.value("cbc:CompanyID")
        if number and (scheme.value("cac:TaxScheme/cbc:ID") or "VAT").upper() == "VAT":
            out["vat"] = _ident(_squeeze(number), _VAT)
            break
    else:                       # a sender without VAT may still give its company number
        number = node.one("cac:PartyLegalEntity/cbc:CompanyID")
        if number is not None and number.attrs.get("schemeID") == "0208" and belgian_vat_ok(number.text):
            out["nr"] = _squeeze(number.text)[-10:]
    return out


# elements of which a second one would leave it to the reader which one counts
_ONCE = [("", ("cbc:ID", "cbc:IssueDate", "cbc:DueDate", "cbc:DocumentCurrencyCode", "cbc:TaxCurrencyCode",
               "cac:AccountingSupplierParty", "cac:AccountingCustomerParty", "cac:LegalMonetaryTotal")),
         ("cac:AccountingSupplierParty", ("cac:Party",)),
         ("cac:LegalMonetaryTotal", ("cbc:LineExtensionAmount", "cbc:TaxExclusiveAmount", "cbc:TaxInclusiveAmount",
                                     "cbc:AllowanceTotalAmount", "cbc:ChargeTotalAmount", "cbc:PrepaidAmount",
                                     "cbc:PayableRoundingAmount", "cbc:PayableAmount")),
         ("cac:TaxTotal", ("cbc:TaxAmount",)),
         ("cac:TaxTotal/cac:TaxSubtotal", ("cbc:TaxableAmount", "cbc:TaxAmount", "cac:TaxCategory"))]
_ONCE_LINE = ("cbc:InvoicedQuantity", "cbc:CreditedQuantity", "cbc:LineExtensionAmount", "cac:Item", "cac:Price")


def _other_currency(node, cur, tax_cur):
    """Whether an amount is in another currency than the document. One total of the VAT may be
    repeated in the currency of the tax authority."""
    for kid in node.kids:
        if not kid.tag.startswith(("cbc:", "cac:")):
            continue
        said = kid.attrs.get("currencyID")
        if said is not None and said != cur:
            return True
        if kid.tag == "cac:TaxTotal" and tax_cur and _currency(kid) == tax_cur != cur:
            continue
        if _other_currency(kid, cur, tax_cur):
            return True
    return False


def _currency(total):
    amount = total.one("cbc:TaxAmount")
    return amount.attrs.get("currencyID") if amount is not None else None


def _cents(d):
    return _show(d if abs(d) >= 10 ** 20 else d.quantize(Decimal("0.01"), ROUND_HALF_UP))


def _allowances(node):
    """(allowances, charges, [(node, signed amount)]) directly under an invoice or a line."""
    less, more, each = Decimal(0), Decimal(0), []
    for part in node.all("cac:AllowanceCharge"):
        amount = _amount(part, "cbc:Amount") or Decimal(0)
        if part.value("cbc:ChargeIndicator") in ("true", "1"):
            more += amount
        else:
            less, amount = less + amount, -amount
        each.append((part, amount))
    return less, more, each


def _vat_group(node, path):
    """What a line or a VAT row falls under: (category, rate), or None when that is not said."""
    cat, rate = node.value(path + "/cbc:ID"), _amount(node, path + "/cbc:Percent")
    if cat is None or (rate is None and cat not in NO_TAX):
        return None
    return cat, rate or Decimal(0)


def _document(root, rec, lines, rows):
    """What only the document itself shows, and a record no longer: the lines against the totals
    and against the VAT rows, the price of each line, the currency of each amount, what is
    missing or there twice. Returns (problems, notes)."""
    problems = [f"{name}: missing" for name in ("cur", "net", "tax", "payable", "line_sum") if name not in rec]
    notes, said = [], []
    for path, names in _ONCE:
        for node in root.all(path) if path else [root]:
            problems += [f"document: {name[4:]} is there twice" for name in names if len(node.all(name)) > 1]
    cur, tax_cur = root.value("cbc:DocumentCurrencyCode"), root.value("cbc:TaxCurrencyCode")
    if cur and _other_currency(root, cur, tax_cur):
        problems.append("cur: an amount is in another currency than the document")

    groups, whole, line_sum = {}, True, Decimal(0)

    def book(group, amount):
        nonlocal whole
        if group is None or amount is None:
            whole = False
        else:
            groups[group] = groups.get(group, Decimal(0)) + amount

    for i, line in enumerate(lines, 1):
        if any(len(line.all(name)) > 1 for name in _ONCE_LINE):
            said.append(f"lines[{i}]: an amount is there twice")
        net, group = _amount(line, "cbc:LineExtensionAmount"), _vat_group(line, "cac:Item/cac:ClassifiedTaxCategory")
        book(group, net)
        if net is None:
            said.append(f"lines[{i}]: no amount")
            continue
        line_sum += net
        if group is None:
            said.append(f"lines[{i}]: no VAT category or rate")
        numbers = [line.value(p) for p in ("cac:Price/cbc:PriceAmount", "cac:Price/cbc:BaseQuantity")]
        numbers.append(line.value("cbc:InvoicedQuantity") or line.value("cbc:CreditedQuantity"))
        price, per, qty = [Decimal(n) if n and _DECIMAL.fullmatch(n) else None for n in numbers]
        if price is None or qty is None or (numbers[1] and not per):
            said.append(f"lines[{i}]: no quantity or price to compute with")
            continue
        less, more, _ = _allowances(line)
        want = qty * price / (per or 1) - less + more
        if abs(want - net) > LINE_SLACK:
            said.append(f"lines[{i}]: quantity and price give {_cents(want)}, not {_show(net)}")
    if len(said) > MAX_SAID:
        said[MAX_SAID:] = [f"lines: {len(said) - MAX_SAID} more problems with single lines"]
    problems += said
    if not lines:
        problems.append("lines: none")
    elif "line_sum" in rec and line_sum != _dec(rec["line_sum"]):
        problems.append(f"lines: the invoice lines add up to {_show(line_sum)}, not {_show(_dec(rec['line_sum']))}")

    less, more, each = _allowances(root)
    for name, found in (("allowances", less), ("charges", more)):
        if found != _dec(rec.get(name, 0)):
            problems.append(f"{name}: they add up to {_show(found)}, not {_show(_dec(rec.get(name, 0)))}")
    for part, amount in each:
        book(_vat_group(part, "cac:TaxCategory"), amount)

    stated = {}
    for i, row in enumerate(rows, 1):
        group, base = _vat_group(row, "cac:TaxCategory"), _amount(row, "cbc:TaxableAmount")
        if group is None or base is None or _amount(row, "cbc:TaxAmount") is None:
            whole = False
            problems.append(f"rates[{i}]: a VAT row without its category, rate, base or tax")
        else:
            stated[group] = stated.get(group, Decimal(0)) + base
    if not rows:
        problems.append("rates: missing")
    elif whole:
        for group in sorted(set(groups) | set(stated)):
            found, base = groups.get(group, Decimal(0)), stated.get(group, Decimal(0))
            if found != base:
                (notes if abs(found - base) < 1 and group in stated else problems).append(
                    f"rates: the lines at {_show(group[1])} % add up to {_show(found)}, the VAT row says {_show(base)}")
    return problems, notes


def read_ubl(data, items=False):
    """A UBL 2.1 invoice or credit note as a record, checked. Raises InvoiceError when the bytes
    are not such a document. items=True adds the lines (at most 32)."""
    root = _parse(data)
    kind = _ROOTS.get(root.tag)
    if kind is None:
        raise InvoiceError("not a UBL Invoice or CreditNote")
    rec = {"kind": kind}

    def put(name, value):
        if value not in (None, "", {}):
            rec[name] = value

    def text(name, path, shape=None):
        v = root.value(path)
        if v:
            rec[name] = _ident(v, shape) if shape else _outside(v)

    text("nr", "cbc:ID", _IDENT)
    text("date", "cbc:IssueDate", _DATE)
    pays = root.all("cac:PaymentMeans")
    due = root.value("cbc:DueDate") or root.value("cac:PaymentMeans/cbc:PaymentDueDate")
    put("due", _ident(due, _DATE) if due else None)
    text("cur", "cbc:DocumentCurrencyCode", re.compile(r"[A-Z]{3}"))
    put("seller", _party(root.one("cac:AccountingSupplierParty/cac:Party")))
    put("buyer", _party(root.one("cac:AccountingCustomerParty/cac:Party")))

    totals = root.all("cac:TaxTotal")       # a second one may repeat the VAT in the currency of the tax authority
    totals = [t for t in totals if _currency(t) in (None, root.value("cbc:DocumentCurrencyCode"))] or totals
    totals = [t for t in totals if t.all("cac:TaxSubtotal")] or totals
    rows, subs = [], []
    if totals:
        tax = _amount(totals[0], "cbc:TaxAmount")
        put("tax", _number(tax) if tax is not None else None)
        subs = totals[0].all("cac:TaxSubtotal")
        for sub in subs[:MAX_ROWS]:
            row = {}
            cat = sub.value("cac:TaxCategory/cbc:ID")
            if cat:
                row["cat"] = _ident(cat, re.compile(r"[A-Z]{1,2}"))
            for name, path in (("rate", "cac:TaxCategory/cbc:Percent"), ("base", "cbc:TaxableAmount"),
                               ("tax", "cbc:TaxAmount")):
                d = _amount(sub, path)
                if d is not None:
                    row[name] = _number(d)
            rows.append(row)
    put("rates", rows)
    money = root.one("cac:LegalMonetaryTotal")
    for name, path in (("net", "cbc:TaxExclusiveAmount"), ("total", "cbc:TaxInclusiveAmount"),
                       ("payable", "cbc:PayableAmount"), ("prepaid", "cbc:PrepaidAmount"),
                       ("rounding", "cbc:PayableRoundingAmount"), ("allowances", "cbc:AllowanceTotalAmount"),
                       ("charges", "cbc:ChargeTotalAmount"), ("line_sum", "cbc:LineExtensionAmount")):
        d = _amount(money, path)
        if d is not None and (d or name in ("net", "total", "payable", "line_sum")):
            rec[name] = _number(d)

    found = list(dict.fromkeys(_squeeze(a.text) for a in root.all("cac:PaymentMeans/cac:PayeeFinancialAccount/cbc:ID")
                               if a.text))
    if found:
        rec["iban"] = _ident(found[0], _IBAN)
    if len(found) > 1:
        rec["accounts"] = [_ident(a, _IBAN) for a in found[1:MAX_ROWS]]
    pays.sort(key=lambda p: not p.value("cac:PayeeFinancialAccount/cbc:ID"))    # first the one with the account
    ref = next(filter(None, (p.value("cbc:PaymentID") for p in pays)), None)
    if ref:
        rec["ref"] = structured_ref(ref) or (_ident(_squeeze(ref), _RF) if creditor_ref_ok(ref) else
                                             _outside(_clip(ref, MAX_NAME)))
    note = root.value("cbc:Note")
    if note:
        rec["note"] = _outside(_clip(note, MAX_NOTE))
    text("order", "cac:OrderReference/cbc:ID", _IDENT)
    means = {p.value("cbc:PaymentMeansCode") for p in pays} & set(PAID_OTHERWISE)
    if means:
        rec["means"] = PAID_OTHERWISE[sorted(means)[0]]

    lines = root.all("cac:InvoiceLine") + root.all("cac:CreditNoteLine")
    rec["lines"] = len(lines)
    if items:
        rec["items"] = []
        for line in lines[:MAX_ROWS]:
            item = {}
            what = line.value("cac:Item/cbc:Name") or line.value("cac:Item/cbc:Description")
            if what:
                item["text"] = _outside(_clip(what, MAX_NAME))
            for name, path in (("qty", "cbc:InvoicedQuantity"), ("qty", "cbc:CreditedQuantity"),
                               ("net", "cbc:LineExtensionAmount"),
                               ("rate", "cac:Item/cac:ClassifiedTaxCategory/cbc:Percent")):
                d = line.value(path)
                if d is not None and _DECIMAL.fullmatch(d):
                    item[name] = _number(Decimal(d))
            rec["items"].append(item)
    attached = len(root.all("cac:AdditionalDocumentReference/cac:Attachment/cbc:EmbeddedDocumentBinaryObject"))
    if attached:
        rec["attachments"] = attached
    rec["peppol"] = "en16931" in (root.value("cbc:CustomizationID") or "").lower()
    rec["key"], rec["digest"] = key(rec), digest(rec)
    found = check(rec)
    problems, notes = _document(root, rec, lines, subs)
    problems = list(dict.fromkeys(found["problems"] + problems))
    rec.update(ok=not problems, problems=problems, notes=found["notes"] + notes)
    return rec


# ---- tools for a door -------------------------------------------------------------------------

def _inbox_names(inbox):
    names = []
    with os.scandir(inbox) as entries:
        for e in entries:
            if _FILE.fullmatch(e.name) and e.name.lower().endswith(".xml") and e.is_file(follow_symlinks=False):
                names.append(e.name)
    return sorted(names)


def _read_file(inbox, name, items):
    try:
        fd = os.open(os.path.join(inbox, name), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
        with os.fdopen(fd, "rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                raise InvoiceError("not a regular file")
            data = f.read(MAX_XML + 1)
        rec = read_ubl(data, items)
    except InvoiceError as e:
        rec = {"ok": False, "problems": [f"unreadable: {e}"], "notes": []}
    except (ValueError, ArithmeticError, RecursionError):   # one document never stops the others
        rec = {"ok": False, "problems": ["unreadable: a value in it cannot be computed with"], "notes": []}
    except OSError:
        rec = {"ok": False, "problems": ["unreadable: the file could not be opened"], "notes": []}
    return {"file": name, **rec}


def _used_accounts(work):
    """The accounts on the follow-up list, under the number of their sender and under its name:
    {("nr", number) | ("name", name) | ("bare", name): accounts}. "bare" is a sender without a
    number. A disputed invoice does not count, nor one with problems that nobody has checked."""
    used = {}
    for item in list(work.items.values()):
        data = item["data"] if isinstance(item["data"], dict) else {}
        accounts = _accounts(data)
        if not accounts or item["state"] in ("disputed", "closed") or (data.get("ok") is False
                                                                       and item["state"] == work.first):
            continue
        number, name = _seller(data)
        for place in (("nr", number), ("name", name), ("bare", "" if number else name)):
            if place[1]:
                used.setdefault(place, set()).update(accounts)
    return used


def _known_accounts(used, record):
    """The accounts this sender used before. The name decides only when a number is missing."""
    number, name = _seller(record)
    if number:
        return used.get(("nr", number), set()) | used.get(("bare", name), set())
    return used.get(("name", name), set())


def whose(record, buyer):
    """The problem when an invoice is not addressed to this VAT or enterprise number, else None."""
    to = record.get("buyer") if isinstance(record.get("buyer"), dict) else {}
    named = {_squeeze(str(_plain(to[k]))).upper() for k in ("vat", "nr") if to.get(k)}
    if not named:
        return "buyer: no number of the customer on the invoice"
    want = _squeeze(str(buyer)).upper()
    if any(n == want or (want.startswith("BE") and n == want[2:]) for n in named):
        return None
    return "buyer: addressed to another company"


def unconfirmed(record, suppliers):
    """The problem when the sender or its account is not on a suppliers.Suppliers list, else None."""
    number, _ = _seller(record)
    if not number:
        return "supplier: no number to look up on the supplier list"
    known = suppliers.accounts(number)
    if known is None:
        return "supplier: not on the supplier list"
    if not _accounts(record) <= known:
        return "account: not confirmed for this supplier"
    return None


def add_invoice_tools(host, inbox=None, work=None, prefix="inv.", buyer=None, suppliers=None):
    """Give a ToolHost the invoice tools.

    <prefix>read   an e-invoice sent in the call, as a checked record
    <prefix>check  the check alone, for a record that a model read from a scan or a PDF
    <prefix>list   with an inbox folder: the e-invoices waiting there, as checked records

    work: a followup.Worklist that holds invoices under their key, with the record as data. The
    list then knows what was seen before: an invoice that is on it comes back with "known" (its
    state there), and a document with the number of a known invoice but other amounts, dates or
    account comes back with a problem, because that is how a forged copy looks. Two such
    documents in the inbox at the same time both come back with a problem: which one is the
    real invoice is for a person to say. An invoice with an account that its sender did not use
    on the list before comes back with a problem too, from every tool: ask the sender, on a
    number you already had, before anything is paid there.

    buyer: the VAT number of the company whose invoices these are; one that is addressed to
    another comes back with a problem. suppliers: a suppliers.Suppliers list, which then decides
    which accounts are known instead of the follow-up list.

    A file name is never a path: only regular .xml files directly in the inbox, with names of
    letters, digits, dot, dash and underscore, are read. Nothing is moved or deleted."""
    from .bridge import ToolFailure, _AxlValue
    index = {}      # file -> (what the folder says of it, key, old key, digest, ok): read again when it changed

    def flag(rec, problem):
        rec["ok"], rec["problems"] = False, rec["problems"] + [problem]

    def new_account(rec, used, answer):
        for problem in (buyer and whose(rec, buyer), suppliers is not None and unconfirmed(rec, suppliers)):
            if problem:
                flag(answer, problem)
        if suppliers is not None:
            return
        known = _known_accounts(used, rec)
        if known and not _accounts(rec) <= known:
            flag(answer, "account: another account than this supplier used before")

    def on_list(rec):
        """(the item with the key of this record or None, whether it has the same contents)"""
        return found(key(rec), _old_key(rec), digest(rec))

    def found(number, old, content):
        item = (work.items.get(number) or work.items.get(old)) if work is not None else None
        return item, item is not None and (item["data"] or {}).get("digest") == content

    def refresh():
        try:
            work.refresh()
        except ValueError as e:
            raise ToolFailure(str(e)) from None

    def against(rec, answer):
        """One record that came in a call, held against the accounts on the list."""
        if work is not None:
            refresh()
        if not on_list(rec)[1]:
            new_account(rec, _used_accounts(work) if work is not None else {}, answer)
        return answer

    def read(a):
        try:
            raw = base64.urlsafe_b64decode(a["xml"] + "=" * (-len(a["xml"]) % 4))
        except ValueError:
            raise ToolFailure("xml is not bytes") from None
        try:
            rec = read_ubl(raw, a.get("items", False))
        except InvoiceError as e:
            raise ToolFailure(str(e)) from None
        except (ValueError, ArithmeticError, RecursionError):
            raise ToolFailure("a value in the document cannot be computed with") from None
        return _AxlValue(_axl(against(rec, rec)))

    def indexed(name):
        """(key, old key, digest, ok) of one document, from memory while the file did not change."""
        try:
            info = os.lstat(os.path.join(inbox, name))
            now = (info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_ino)
        except OSError:
            now = None
        if now is None or name not in index or index[name][0] != now:
            rec = _read_file(inbox, name, False)
            index[name] = (now, rec.get("key"), _old_key(rec), rec.get("digest"), rec["ok"])
        return index[name][1:]

    def listed(a):
        every = _inbox_names(inbox)
        for gone in set(index) - set(every):
            index.pop(gone, None)
        versions = {}
        for name in every:                  # all of them first: two documents may carry one number
            number, _, content, _ = indexed(name)
            if number:
                versions.setdefault(number, set()).add(content)
        if work is not None:
            refresh()
        used = _used_accounts(work) if work is not None else {}
        names = [n for n in every if n > a["after"]] if a.get("after") else every
        limit, only, out, last, reads = a.get("limit", 20), a.get("only"), [], None, 0
        for name in names:
            if len(out) >= limit or reads >= MAX_SCAN:
                break
            last = name
            number, old, content, ok = indexed(name)
            if ok and only in ("clean", "flagged") and found(number, old, content)[1]:
                continue                    # handled before: a folder that is never emptied stays quick
            rec, reads = _read_file(inbox, name, a.get("items", False)), reads + 1
            item, same = on_list(rec) if rec.get("key") else (None, False)
            if item is not None:
                rec["key"] = item["key"]    # the one to use for the next step on the list
            if same:
                rec["known"] = item["state"]
            elif item is not None:
                flag(rec, "copy: this invoice number is on the follow-up list with other amounts, dates or account")
            elif rec.get("key"):
                if len(versions.get(rec["key"], set()) | {rec["digest"]}) > 1:
                    flag(rec, "copy: another document in the inbox carries this invoice number with other amounts, "
                              "dates or account")
                new_account(rec, used, rec)
            group = "flagged" if not rec["ok"] else "known" if "known" in rec else "clean"
            if only in (None, group):
                out.append(rec)
        res = {"items": out, "count": len(out), "more": bool(names) and last != names[-1]}
        if last:
            res["last"] = last  # give it as "after" to read on
        return _AxlValue(_axl(res))

    host.add_tool(prefix + "read", "Read one e-invoice (UBL, Peppol BIS 3) and check its sums and check digits.",
                  "{xml: bytes, items?: bool}", read)
    host.add_tool(prefix + "check", "Check an invoice record: sums, VAT number, account, payment reference, dates.",
                  "map<any>", lambda a: against(a, check(a)))
    if inbox is not None:
        host.add_tool(prefix + "list", "The e-invoices waiting in the inbox, read and checked. only: clean = without "
                      "problems and not seen before, flagged = with problems, known = already on the follow-up list.",
                      '{limit?: int<1..50>, after?: text<1..128>, only?: "clean"|"flagged"|"known", items?: bool}', listed)


# ---- an example document, for demos and tests -----------------------------------------------------

def example_ubl(nr="F2026-0412", lines=((50, "Koffiebonen 1 kg", "4.99", 6), (30, "Schoonmaakmiddel 5 l", "9.19", 21)),
                seller=("Groothandel Peeters bv", "BE0123456749"), buyer=("Buurtwinkel Janssens bv", "BE0456789034"),
                date="2026-11-28", due="2026-12-28", iban="BE68539007547034", ref=909337554, note=None,
                total_off="0", credit=False):
    """A small Peppol-style invoice as bytes, with sums that are right. total_off adds an error
    to the total. Not an invoice writer: it leaves out most of what the standard allows."""
    def escape(text):
        return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    doc = "CreditNote" if credit else "Invoice"
    rows, body, net = {}, [], Decimal(0)
    for i, (qty, what, price, rate) in enumerate(lines, 1):
        amount = (Decimal(qty) * Decimal(price)).quantize(Decimal("0.01"), ROUND_HALF_UP)
        net += amount
        rows[rate] = rows.get(rate, Decimal(0)) + amount
        q = "CreditedQuantity" if credit else "InvoicedQuantity"
        body.append(f"<cac:{doc}Line><cbc:ID>{i}</cbc:ID><cbc:{q} unitCode=\"C62\">{qty}</cbc:{q}>"
                    f"<cbc:LineExtensionAmount currencyID=\"EUR\">{amount}</cbc:LineExtensionAmount>"
                    f"<cac:Item><cbc:Name>{escape(what)}</cbc:Name><cac:ClassifiedTaxCategory><cbc:ID>S</cbc:ID>"
                    f"<cbc:Percent>{rate}</cbc:Percent><cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme>"
                    f"</cac:ClassifiedTaxCategory></cac:Item><cac:Price><cbc:PriceAmount currencyID=\"EUR\">"
                    f"{price}</cbc:PriceAmount></cac:Price></cac:{doc}Line>")
    subs, tax = [], Decimal(0)
    for rate, base in sorted(rows.items()):
        part = (base * rate / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)
        tax += part
        subs.append(f"<cac:TaxSubtotal><cbc:TaxableAmount currencyID=\"EUR\">{base}</cbc:TaxableAmount>"
                    f"<cbc:TaxAmount currencyID=\"EUR\">{part}</cbc:TaxAmount><cac:TaxCategory><cbc:ID>S</cbc:ID>"
                    f"<cbc:Percent>{rate}</cbc:Percent><cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme>"
                    f"</cac:TaxCategory></cac:TaxSubtotal>")
    total = net + tax + Decimal(total_off)

    def party(role, who):
        return (f"<cac:Accounting{role}Party><cac:Party><cac:PartyTaxScheme><cbc:CompanyID>{escape(who[1])}"
                f"</cbc:CompanyID><cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:PartyTaxScheme>"
                f"<cac:PartyLegalEntity><cbc:RegistrationName>{escape(who[0])}</cbc:RegistrationName>"
                f"</cac:PartyLegalEntity></cac:Party></cac:Accounting{role}Party>")

    pay_ref = f"+++{ref:010d}{ref % 97 or 97:02d}+++" if isinstance(ref, int) else escape(str(ref))
    return (f"<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<{doc} xmlns=\"urn:oasis:names:specification:ubl:schema:xsd:"
            f"{doc}-2\" xmlns:cac=\"{_CAC}\" xmlns:cbc=\"{_CBC}\"><cbc:CustomizationID>urn:cen.eu:en16931:2017#compliant#"
            f"urn:fdc:peppol.eu:2017:poacc:billing:3.0</cbc:CustomizationID><cbc:ProfileID>urn:fdc:peppol.eu:2017:"
            f"poacc:billing:01:1.0</cbc:ProfileID><cbc:ID>{escape(nr)}</cbc:ID><cbc:IssueDate>{date}</cbc:IssueDate>"
            + ("" if credit else f"<cbc:DueDate>{due}</cbc:DueDate>")
            + f"<cbc:{doc}TypeCode>{381 if credit else 380}</cbc:{doc}TypeCode>"
            + (f"<cbc:Note>{escape(note)}</cbc:Note>" if note else "")
            + "<cbc:DocumentCurrencyCode>EUR</cbc:DocumentCurrencyCode>"
            + party("Supplier", seller) + party("Customer", buyer)
            + f"<cac:PaymentMeans><cbc:PaymentMeansCode>30</cbc:PaymentMeansCode>"
            + (f"<cbc:PaymentDueDate>{due}</cbc:PaymentDueDate>" if credit else "")
            + f"<cbc:PaymentID>{pay_ref}</cbc:PaymentID><cac:PayeeFinancialAccount><cbc:ID>{escape(iban)}</cbc:ID>"
            f"</cac:PayeeFinancialAccount></cac:PaymentMeans><cac:TaxTotal><cbc:TaxAmount currencyID=\"EUR\">{tax}"
            f"</cbc:TaxAmount>{''.join(subs)}</cac:TaxTotal><cac:LegalMonetaryTotal><cbc:LineExtensionAmount "
            f"currencyID=\"EUR\">{net}</cbc:LineExtensionAmount><cbc:TaxExclusiveAmount currencyID=\"EUR\">{net}"
            f"</cbc:TaxExclusiveAmount><cbc:TaxInclusiveAmount currencyID=\"EUR\">{total}</cbc:TaxInclusiveAmount>"
            f"<cbc:PayableAmount currencyID=\"EUR\">{total}</cbc:PayableAmount></cac:LegalMonetaryTotal>"
            f"{''.join(body)}</{doc}>\n").encode()
