"""Suppliers: which account belongs to whom, as a person confirmed it.

An invoice with a false account number adds up like any other. What gives it away is that the
account is not the supplier's. This list holds the accounts that a person looked up in a
contract, or that came out of the bookkeeping package. No tool for an assistant adds to it.

    known = Suppliers("suppliers.jsonl")
    known.confirm("BE0123456749", "BE68539007547034", "Groothandel Peeters bv")
    known.accounts("BE0123456749")      # {"BE68539007547034"}, or None for a stranger
    known.import_csv(bytes)             # an export with a column VAT number and a column IBAN

The file is hash-chained like the follow-up list. Standard library only. Volmandaat was
conceived by Stijn Mollemans. See NOTICE.
"""
import csv
import io
import json
import re
import threading
import time

from .followup import LineFile, _canon, _hash
from .invoice import _VAT, _squeeze, belgian_vat_ok, iban_ok

MAX_SUPPLIERS = 50000
MAX_CSV = 8 << 20
MAX_NAME = 70           # what a payment file has room for


class SupplierError(ValueError):
    """A refused change. The text is made here."""


def number_of(text):
    """A VAT or enterprise number in one spelling, or None. Ten digits alone are Belgian."""
    s = _squeeze(str(text or "")).upper()
    if re.fullmatch(r"[01]?[0-9]{9}", s):
        s = "BE" + s.zfill(10)
    if s.startswith("BE"):
        return s if belgian_vat_ok(s) else None
    return s if _VAT.fullmatch(s) and re.search(r"[0-9]{2}", s) else None


def _name(text):
    return " ".join("".join(c if c.isprintable() else " " for c in str(text or "")).split())[:MAX_NAME]


class Suppliers(LineFile):
    """{number: {"name", "accounts"}} in a file that only grows. path=None keeps it in memory."""

    error, words = SupplierError, ("the supplier list", "nothing was changed")

    def __init__(self, path=None, clock=time.time):
        self.clock, self.items = clock, {}
        self._lock = threading.Lock()
        self._n, self._prev = 0, "0" * 64
        self._start(path)

    def _take(self, line):
        try:
            entry = json.loads(line)
            h = entry.pop("h")
            if entry["n"] != self._n + 1 or entry["prev"] != self._prev or _hash(entry) != h:
                raise ValueError
            self._apply(entry)
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            raise SupplierError(f"the supplier list does not hold at line {self._n + 1}") from None
        self._n, self._prev = entry["n"], h

    def _apply(self, e):
        if e["op"] == "confirm":
            for nr, iban, name in e["rows"]:
                item = self.items.setdefault(nr, {"name": "", "accounts": []})
                item["name"] = name or item["name"]
                if iban and iban not in item["accounts"]:
                    item["accounts"].append(iban)
        elif e["op"] == "drop":
            self.items[e["nr"]]["accounts"].remove(e["iban"])
        else:
            raise ValueError

    def _write(self, entry):
        entry = {"n": self._n + 1, "t": int(self.clock()), **entry, "prev": self._prev}
        h = _hash(entry)
        self._append(_canon(dict(entry, h=h)))
        self._apply(entry)
        self._n, self._prev = entry["n"], h

    @staticmethod
    def _row(number, iban, name):
        nr = number_of(number)
        if nr is None:
            raise SupplierError("this is not a VAT number, or its check digits are wrong")
        iban = _squeeze(str(iban or "")).upper()
        if iban and not iban_ok(iban):
            raise SupplierError("the check digits of this account number are wrong")
        return nr, iban, _name(name)

    def _add(self, rows, by):
        """Write the rows that say something new, as one line. Returns how many those are."""
        fresh, seen = [], {}
        for nr, iban, name in rows:
            old = seen.get(nr) or self.items.get(nr) or {"name": "", "accounts": []}
            if (nr in seen or nr in self.items) and (not iban or iban in old["accounts"]) and name in ("", old["name"]):
                continue
            seen[nr] = {"name": name or old["name"], "accounts": old["accounts"] + ([iban] if iban else [])}
            fresh.append([nr, iban, name])
        if len(set(seen) | set(self.items)) > MAX_SUPPLIERS:
            raise SupplierError("the supplier list is full")
        if fresh:
            self._write({"op": "confirm", "rows": fresh, "by": by})
        return len(fresh)

    def confirm(self, number, iban="", name="", by="person"):
        """Put a supplier on the list, or one more account with it. False when nothing was new."""
        row = self._row(number, iban, name)
        with self._lock, self._held():
            return bool(self._add([row], by))

    def drop(self, number, iban):
        """This account no longer belongs to this supplier."""
        nr, iban = number_of(number), _squeeze(str(iban or "")).upper()
        with self._lock, self._held():
            if nr not in self.items or iban not in self.items[nr]["accounts"]:
                raise SupplierError("this account is not on the list for this supplier")
            self._write({"op": "drop", "nr": nr, "iban": iban})

    def get(self, number):
        """{"name", "accounts"} of one supplier (a copy), or None."""
        with self._lock:
            self._catch_up()
            item = self.items.get(number_of(number))
            return item and {"name": item["name"], "accounts": list(item["accounts"])}

    def accounts(self, number):
        item = self.get(number)
        return None if item is None else set(item["accounts"])

    def view(self):
        with self._lock:
            self._catch_up()
            return [{"nr": nr, "name": i["name"], "accounts": list(i["accounts"])}
                    for nr, i in sorted(self.items.items(), key=lambda x: (x[1]["name"].lower(), x[0]))]

    # ---- an export of a bookkeeping package -------------------------------------------------

    _TITLES = (("nr", re.compile(r"btw|vat|tva|ondernemingsn|kbo|bce|numero d.entreprise|enterprise")),
               ("iban", re.compile(r"iban|rekening|bankreke|compte bancaire|account n|bank account")),
               ("name", re.compile(r"naam|name|nom|leverancier|fournisseur|supplier")))

    @classmethod
    def read_csv(cls, data):
        """[(number, iban, name)] as they stand in the file. Raises SupplierError when the columns are not found."""
        import unicodedata
        if len(data) > MAX_CSV:
            raise SupplierError("the file is too large")
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", "replace")
        first = text.split("\n", 1)[0]
        try:
            rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=max(";\t,", key=first.count)))
        except csv.Error:
            raise SupplierError("this file could not be read as a list with columns") from None
        where = {}
        for i, title in enumerate(rows[0] if rows else []):
            plain = "".join(c for c in unicodedata.normalize("NFKD", title.lower()) if not unicodedata.combining(c))
            for field, words in cls._TITLES:
                if field not in where and words.search(plain):
                    where[field] = i
                    break
        if not {"nr", "iban"} <= set(where):
            raise SupplierError("the first line must name a column with the VAT number and one with the IBAN")

        def cell(row, field):
            i = where.get(field)
            return row[i].strip() if i is not None and i < len(row) else ""
        return [(cell(r, "nr"), cell(r, "iban"), cell(r, "name")) for r in rows[1:] if any(c.strip() for c in r)]

    def import_csv(self, data):
        """Add the rows of an export. {"new", "known", "wrong"}: wrong is left out (check digits)."""
        rows, wrong = [], 0
        for number, iban, name in self.read_csv(data):
            try:
                rows.append(self._row(number, iban, name))
            except SupplierError:
                wrong += 1
        with self._lock, self._held():
            new = self._add(rows, "import")
        return {"new": new, "known": len(rows) - new, "wrong": wrong}
