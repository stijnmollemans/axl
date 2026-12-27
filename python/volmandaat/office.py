"""An office with client files: the assistant reads, checks and proposes, the person approves.

    office = Office("folder")
    office.add_client("Buurtwinkel Janssens bv", "BE0456789034", ["BE35310123456737"])     # client file 1
    add_office_tools(host, office)          # inv.list, bank.settle, book.propose, pay.propose, ...

    python -m volmandaat office mcp         the MCP server that Claude starts
    python -m volmandaat office config      what to paste in the settings of Claude Desktop

Every tool takes `client`, the number of a client file. So a right with a limit on `client` is a
right to one client file, and a file that the person closed for the assistant does not exist for it.

A proposal is a list of bookings or payments. The assistant names invoices, never an amount, a
name or an account number: those come from the checked invoice and from the supplier list
(suppliers.py). A person approves all or some of the lines in the app (app.py). Then, and only
then, a file is written: bookings as CSV, payments as a SEPA file (sepa.py) that a person signs at
the bank. An invoice counts as paid when a bank statement says so (bank.py).

What this does not stop: a program that may write in this folder can write an approval too.
Standard library and cryptography only. Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import argparse
import csv
import datetime
import hashlib
import io
import json
import os
import re
import sys
import threading
import time

from .bank import BankError, _read_file, add_bank_tools
from .bank import _names as _statement_names
from .followup import INVOICE_FLOW, LineFile, Worklist, _canon, _check_data, _hash, add_followup_tools
from .invoice import _FILE, _plain, _squeeze, add_invoice_tools, iban_ok
from .sepa import SepaError, credit_transfer
from .suppliers import SupplierError, Suppliers, number_of

MAX_CLIENTS = 5000
MAX_LINES = 100         # of one proposal
MAX_WAITING = 20        # proposals of one client file that wait for a person
MAX_FILE = 8 << 20
KINDS = ("book", "pay")
KEPT = ("kind", "nr", "date", "due", "cur", "net", "tax", "total", "payable", "rates", "iban", "accounts", "ref", "seller",
        "means", "digest", "file")       # of an invoice, on the follow-up list

_ACCOUNT = re.compile(r"[0-9]{2,10}")
_NEVER = re.compile(r"[=+\-@\t\r]")      # a spreadsheet would start a formula

HEAD = {
    "en": ("kind", "number", "date", "due", "supplier", "supplier number", "ledger account", "VAT rate", "base", "VAT",
           "invoice total", "currency", "reference", "file", "invoice", "credit note"),
    "nl": ("soort", "nummer", "datum", "vervaldag", "leverancier", "nummer leverancier", "grootboekrekening", "btw-tarief",
           "maatstaf", "btw", "factuurtotaal", "munt", "mededeling", "bestand", "factuur", "creditnota"),
    "fr": ("type", "numéro", "date", "échéance", "fournisseur", "numéro du fournisseur", "compte général", "taux de TVA",
           "base", "TVA", "total de la facture", "devise", "communication", "fichier", "facture", "note de crédit"),
}


class OfficeError(ValueError):
    """Something that is refused. The text is made here and names invoices by their key only."""


def _bare(v):
    """A record without the marks of outside text, to keep it as data."""
    v = _plain(v)
    if isinstance(v, dict):
        return {k: _bare(x) for k, x in v.items()}
    return [_bare(x) for x in v] if isinstance(v, list) else v


def _outside(text):
    return {"$untrusted": str(text)}


def _write(path, data):
    """A whole file or none."""
    tmp = path + ".tmp"
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), 0o600), "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


# ---- proposals ----------------------------------------------------------------------------------

class Proposals(LineFile):
    """What the assistant proposed and what the person answered, in a hash-chained file.

    One proposal: {"id", "kind", "rows", "t", "state", "yes", "no", "day", "lang", "at"}. state is waiting,
    approved, refused or back (a payment file that the person took back). done: what follows from
    the approval was carried out, so a file that a person moved away is not made again."""

    error, words = OfficeError, ("the list of proposals", "nothing was changed")

    def __init__(self, path=None, clock=time.time):
        self.clock, self.items = clock, {}
        self._lock = threading.RLock()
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
            raise OfficeError(f"the list of proposals does not hold at line {self._n + 1}") from None
        self._n, self._prev = entry["n"], h

    def _apply(self, e):
        if e["op"] == "propose":
            if e["id"] != len(self.items) + 1 or e["kind"] not in KINDS:
                raise ValueError
            self.items[e["id"]] = {"id": e["id"], "kind": e["kind"], "rows": e["rows"], "t": e["t"], "state": "waiting",
                                   "yes": [], "no": []}
            return
        item = self.items[e["id"]]
        if e["op"] == "answer" and item["state"] == "waiting":
            item.update(state="approved" if e["yes"] else "refused", yes=e["yes"], no=e["no"], day=e.get("day"),
                        lang=e.get("lang", "en"), at=e["t"], by=e.get("by", "window"))
        elif e["op"] == "back" and item["state"] == "approved" and item["kind"] == "pay":
            item["state"] = "back"
        elif e["op"] == "done" and item["state"] == "approved":
            item["done"] = True
        else:
            raise ValueError

    def _write(self, entry):
        entry = {"n": self._n + 1, "t": int(self.clock()), **entry, "prev": self._prev}
        h = _hash(entry)
        self._append(_canon(dict(entry, h=h)))
        self._apply(entry)
        self._n, self._prev = entry["n"], h

    def all(self):
        with self._lock:
            self._catch_up()
            return list(self.items.values())

    def get(self, number):
        with self._lock:
            self._catch_up()
            item = self.items.get(number)
            if item is None:
                raise OfficeError("there is no such proposal")
            return item

    def waiting(self, kind=None):
        return [p for p in self.all() if p["state"] == "waiting" and kind in (None, p["kind"])]

    def approved(self, key, kind):
        """How many approved proposals hold this invoice; a file that was taken back does not count."""
        return sum(p["state"] == "approved" and p["kind"] == kind and key in p["yes"] for p in self.all())


# ---- one client file ------------------------------------------------------------------------------

class _Tools:
    """Stands in for a host while the tools of one client file are collected."""

    def __init__(self):
        self.tools = {}

    def add_tool(self, name, doc, schema, handler, caller=False):
        self.tools[name] = (doc, schema, handler, caller)


class ClientFile:
    """The invoices, statements and lists of one client. Made by Office.client()."""

    def __init__(self, folder, number, about, clock=time.time):
        self.folder, self.number, self.clock = folder, number, clock
        self.name, self.vat, self.accounts = about["name"], about["vat"], tuple(about["accounts"])
        self.inbox, self.bank, self.out = (os.path.join(folder, n) for n in ("invoices", "statements", "ready"))
        self.work = Worklist(os.path.join(folder, "followup.jsonl"), INVOICE_FLOW, clock=clock, proven=("paid",))
        self.suppliers = Suppliers(os.path.join(folder, "suppliers.jsonl"), clock)
        self.proposals = Proposals(os.path.join(folder, "proposals.jsonl"), clock)
        self._read = {}         # of a statement file: (size and time, what was read)
        host = _Tools()
        add_invoice_tools(host, self.inbox, self.work, buyer=self.vat, suppliers=self.suppliers)
        add_followup_tools(host, self.work)
        add_bank_tools(host, self.bank, self.work, accounts=self.accounts)
        host.add_tool("book.propose", "Propose to book invoices, each on a ledger account. A person approves in the app. "
                      "refused: lines that were left out, with the reason.",
                      "{lines: list<{key: text<1..64>, account: text<2..10>}, 1..100>}",
                      lambda a: self.propose("book", a["lines"]))
        host.add_tool("pay.propose", "Propose to pay booked invoices. The amount, the name and the account come from the "
                      "checked invoice and the supplier list. A person approves in the app and signs at the bank.",
                      "{keys: list<text<1..64>, 1..100>}", lambda a: self.propose("pay", [{"key": k} for k in a["keys"]]))
        host.add_tool("office.proposals", "The latest proposals and what the person answered: waiting, approved, refused, "
                      "or back for a payment file that was taken back.", "{limit?: int<1..50>}", self._listed)
        for name in ("todo.add", "todo.step", "inv.read", "bank.read"):     # the assistant sets no state and brings no files
            del host.tools[name]
        self.tools = host.tools

    # ---- reading

    def _invoices(self, only):
        """Every record of the folder in this group, without the marks of outside text."""
        out, after = [], None
        while True:
            r = self.tools["inv.list"][2]({"limit": 50, "only": only, **({"after": after} if after else {})})
            out += [_bare(i) for i in r["items"]]
            if not r["more"]:
                return out
            after = r["last"]

    def _items(self):
        self.work.refresh()
        return self.work.items

    def _listed(self, a):
        rows = self.proposals.all()[-a.get("limit", 10):]
        return {"items": [{"id": p["id"], "kind": p["kind"], "state": p["state"], "lines": len(p["rows"]),
                           "yes": p["yes"], "no": p["no"]} for p in reversed(rows)]}

    # ---- proposing

    def _bookable(self):
        """{key: record} of what may be booked: in order, or accepted by a person."""
        out = {i["key"]: {k: i[k] for k in KEPT if k in i} for i in self._invoices("clean")}
        out.update({k: i["data"] for k, i in self._items().items() if i["state"] == "checked"})
        return {k: r for k, r in out.items() if not self.proposals.approved(k, "book")}

    def _payment(self, key):
        """One line of a payment proposal, or an OfficeError that says why not."""
        item = self._items().get(key)
        if item is None or item["state"] != "booked":
            raise OfficeError("this invoice is not booked, or it is already paid")
        r = item["data"]
        if r.get("kind") == "credit":
            raise OfficeError("a credit note asks for no payment")
        if r.get("means"):
            raise OfficeError("the supplier collects this by direct debit" if r["means"] == "debit" else "this was paid by card")
        if r.get("cur") != "EUR":
            raise OfficeError("only an invoice in euro can go in a payment file")
        seller = r.get("seller") or {}
        known = self.suppliers.get(seller.get("vat") or seller.get("nr"))
        if known is None or r.get("iban") not in known["accounts"]:
            raise OfficeError("a person has not confirmed the account of this supplier")
        paid = sum(1 for s in item["steps"] if s.get("proof"))
        if self.proposals.approved(key, "pay") > paid:
            raise OfficeError("this invoice is already in a payment file")
        row = {"key": key, "nr": r["nr"], "name": known["name"] or seller.get("name") or "", "iban": r["iban"],
               "eur": r.get("payable", r.get("total")), "ref": r.get("ref") or r["nr"], "due": r.get("due"), "digest": r["digest"]}
        self._xml([row], self.today(), 1)       # what cannot stand in a file is refused now, not after the approval
        return row

    def _line(self, kind, line, bookable):
        key = line["key"]
        if kind == "pay":
            return self._payment(key)
        if not _ACCOUNT.fullmatch(line["account"]):
            raise OfficeError("a ledger account is 2 to 10 digits")
        if key not in bookable:
            raise OfficeError("this invoice is not in order, not here, or booked before")
        return {"key": key, "account": line["account"], "data": bookable[key]}

    def propose(self, kind, lines):
        """The assistant's side: put a proposal before the person. Nothing else changes."""
        rows, refused = [], []
        with self.proposals._lock, self.proposals._held():
            waiting = self.proposals.waiting()
            if len(waiting) >= MAX_WAITING:
                raise OfficeError("too many proposals wait for the person")
            taken = {r["key"] for p in waiting if p["kind"] == kind for r in p["rows"]}
            bookable = self._bookable() if kind == "book" else {}
            for line in lines[:MAX_LINES]:
                try:
                    if line["key"] in taken:
                        raise OfficeError("this invoice is already in a proposal")
                    rows.append(self._line(kind, line, bookable))
                    taken.add(line["key"])
                except OfficeError as e:
                    refused.append({"key": line["key"], "why": str(e)})
            if rows:
                self.proposals._write({"op": "propose", "id": len(self.proposals.items) + 1, "kind": kind, "rows": rows})
        return {"id": len(self.proposals.items) if rows else None, "lines": len(rows), "refused": refused}

    # ---- the person's side: no tool leads here

    def today(self):
        return datetime.date.fromtimestamp(self.clock()).isoformat()

    def answer(self, number, yes, day=None, lang="en", by="window"):
        """Approve the lines with these keys and refuse the others. by: where the person did it, window or phone.
        Returns the name of the file."""
        with self.proposals._lock, self.proposals._held():
            p = self.proposals.get(number)
            if p["state"] != "waiting":
                raise OfficeError("this proposal was already answered")
            keys = [r["key"] for r in p["rows"]]
            yes = [k for k in keys if k in set(yes)]
            if yes:
                bookable = self._bookable() if p["kind"] == "book" else {}
                for r in p["rows"]:
                    if r["key"] in yes:
                        nr = r["nr"] if p["kind"] == "pay" else r["data"]["nr"]
                        try:
                            now = self._line(p["kind"], r, bookable)
                        except OfficeError as e:
                            raise OfficeError(f"nothing was approved, because of invoice {nr}: {e}") from None
                        if now != r:
                            raise OfficeError(f"nothing was approved, because invoice {nr} changed after the proposal")
                if p["kind"] == "pay":
                    day = day or self.today()
                    last = (datetime.date.fromisoformat(self.today()) + datetime.timedelta(days=365)).isoformat()
                    if not re.fullmatch(r"\d{4}-\d\d-\d\d", day) or not self.today() <= day <= last:
                        raise OfficeError("the day of payment is today or later, within a year")
                    self._xml([r for r in p["rows"] if r["key"] in yes], day, number)
            self.proposals._write({"op": "answer", "id": number, "yes": yes, "no": [k for k in keys if k not in yes],
                                   "day": day if p["kind"] == "pay" else None, "lang": lang if lang in HEAD else "en", "by": by})
            return self._finish(p) if yes else None

    def resume(self):
        """Finish an approval that this computer stopped halfway."""
        for p in self.proposals.all():
            if p["state"] == "approved" and not p.get("done"):
                with self.proposals._lock, self.proposals._held():
                    if not p.get("done"):
                        self._finish(p)

    def _xml(self, rows, day, number):
        if not self.accounts:
            raise OfficeError("this client file has no bank account of its own")
        try:
            return credit_transfer(self.name, self.accounts[0], day, [dict(r, id=r["nr"]) for r in rows],
                                   f"VM-{self.number}-{number}-{day.replace('-', '')}",
                                   datetime.datetime.fromtimestamp(self.clock()))
        except SepaError as e:
            raise OfficeError(str(e)) from None

    def file_name(self, p):
        return f"payments-{p['id']:04d}.xml" if p["kind"] == "pay" else f"bookings-{p['id']:04d}.csv"

    def _finish(self, p):
        """What follows from an approval: the state of the invoices, and the file. Doing it twice changes nothing."""
        rows = [r for r in p["rows"] if r["key"] in p["yes"]]
        if p["kind"] == "book":
            for r in rows:
                self._put(r["key"], r["data"])
                if self._items()[r["key"]]["state"] == "checked" and not any(
                        s["state"] == "booked" for s in self.work.items[r["key"]]["steps"]):
                    self.work.step(r["key"], "booked", note=f"proposal {p['id']}, account {r['account']}")
        name = self.file_name(p)
        os.makedirs(self.out, mode=0o700, exist_ok=True)
        if not os.path.exists(os.path.join(self.out, name)):
            data = self._xml(rows, p["day"], p["id"]) if p["kind"] == "pay" else self._csv(rows, p["lang"])
            _write(os.path.join(self.out, name), data)
        self.proposals._write({"op": "done", "id": p["id"]})
        return name

    def _put(self, key, data):
        """On the follow-up list, checked."""
        if key not in self._items():
            seller = data.get("seller") or {}
            what = " ".join(f"{seller.get('name') or ''} {data['nr']}".split())[:200]
            self.work.add(key, what, data, data.get("due"))
        if self.work.items[key]["state"] == "new":
            self.work.step(key, "checked")

    def _csv(self, rows, lang):
        """One line for each VAT rate of each invoice, for the import of a bookkeeping package."""
        head, comma = HEAD[lang], lang != "en"

        def cell(v):
            if isinstance(v, (int, float)):
                v = f"{v:.2f}"
                return v.replace(".", ",") if comma else v
            v = " ".join(str(v or "").split())
            return "'" + v if _NEVER.match(v) else v
        out = io.StringIO(newline="")
        w = csv.writer(out, delimiter=";" if comma else ",")
        w.writerow(head[:14])
        for r in rows:
            d = r["data"]
            seller, credit = d.get("seller") or {}, d.get("kind") == "credit"
            for rate in d.get("rates") or [{"base": d.get("net"), "tax": d.get("tax")}]:
                w.writerow([head[15 if credit else 14], cell(d["nr"]), d.get("date"), d.get("due"), cell(seller.get("name")),
                            seller.get("vat") or seller.get("nr"), r["account"], cell(rate.get("rate")), cell(rate.get("base")),
                            cell(rate.get("tax")), cell(d.get("total")), d.get("cur"), cell(d.get("ref")), cell(d.get("file"))])
        return out.getvalue().encode("utf-8-sig")

    def take_back(self, number):
        """The payment file was not sent to the bank: its invoices may be proposed again."""
        with self.proposals._lock, self.proposals._held():
            p = self.proposals.get(number)
            if p["state"] != "approved" or p["kind"] != "pay":
                raise OfficeError("only an approved payment file can be taken back")
            if any(self._items()[k]["state"] == "paid" for k in p["yes"]):
                raise OfficeError("the bank already paid an invoice of this file")
            self.proposals._write({"op": "back", "id": number})
        path = os.path.join(self.out, self.file_name(p))
        if os.path.exists(path):
            os.replace(path, path + ".taken-back")      # no longer a file that a bank takes

    def accept(self, file, digest):
        """A person looked at an invoice with a problem and accepts it. digest: of what was on the screen."""
        rec = next((i for i in self._invoices("flagged") if i["file"] == file and "known" not in i), None)
        if rec is None or rec.get("digest") != digest:
            raise OfficeError("this invoice is no longer there, or it changed")
        if rec["key"] in self._items():
            raise OfficeError("another document with this invoice number is on the list")
        if not all(rec.get(k) for k in ("nr", "date", "total", "cur")) or not isinstance(rec["nr"], str):
            raise OfficeError("this document lacks what a booking needs")
        data = {k: rec[k] for k in KEPT if k in rec}
        _check_data(data)
        self._put(rec["key"], data)

    def dispute(self, key):
        self.work.step(key, "disputed")

    def restore(self, key):
        """The dispute is over: back to booked when it was booked before, else to checked."""
        self.work.step(key, "checked", expect="disputed")
        if any(s["state"] == "booked" for s in self.work.items[key]["steps"]):
            self.work.step(key, "booked")

    def store(self, name, data):
        """Put a file that the person dropped in its folder. Returns "invoice", "statement" or "known"."""
        if not isinstance(data, bytes) or not 0 < len(data) <= MAX_FILE:
            raise OfficeError("the file is empty or too large")
        stem, dot, end = os.path.basename(str(name).replace("\\", "/")).rpartition(".")
        end = end.lower()
        if not dot or end not in ("xml", "cod", "coda"):
            raise OfficeError("only an e-invoice (.xml) or a bank statement in CODA (.cod) can be added")
        folder, kind = (self.inbox, "invoice") if end == "xml" else (self.bank, "statement")
        os.makedirs(folder, mode=0o700, exist_ok=True)
        stem = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).lstrip("._-")[:90] or "file"
        mark = hashlib.blake2s(data, digest_size=4).hexdigest()
        final = f"{stem}-{mark}.{end}"          # the same file twice is one file
        if not _FILE.fullmatch(final):
            raise OfficeError("this file name cannot be used")
        if os.path.exists(os.path.join(folder, final)):
            return "known"
        _write(os.path.join(folder, final), data)
        return kind

    def settle(self):
        """What the bank paid, from the statements in the folder."""
        if not os.path.isdir(self.bank) or not _statement_names(self.bank):
            return None
        res, after = None, None
        while True:
            r = self.tools["bank.settle"][2]({"after": after} if after else {}, None)
            res = r if res is None else dict(res, paid=res["paid"] + r["paid"], flagged=res["flagged"] + r["flagged"],
                                             held_back=res["held_back"] + r["held_back"])
            if not r.get("more"):
                return _bare(res)
            after = r["last"]

    def statements(self, most=12):
        """What was read in the newest statement files, to hold against the paper of the bank. Each: file, ok, why not,
        and when it could be read the account, number, date, both balances, in, out and how many movements."""
        if not os.path.isdir(self.bank):
            return []
        out, kept = [], {}
        for name in _statement_names(self.bank):
            try:
                about = os.lstat(os.path.join(self.bank, name))
                mark = (about.st_size, about.st_mtime_ns)
            except OSError:
                mark = None
            old = self._read.get(name)
            if old is None or old[0] != mark or mark is None:
                old = (mark, self._statement(name))
            kept[name] = old
            out += old[1]
        self._read = kept
        for row in out:         # the accounts of the client may have changed since
            if row.get("account") and row["account"] not in self.accounts:
                row.update(ok=False, why=[*(w for w in row["why"] if not w.startswith("account:")), "account: not an account of this client file"])
        return sorted(out, key=lambda r: (r.get("date") or "9999", r.get("nr") or 0, r["file"]), reverse=True)[:most]

    def _statement(self, name):
        try:
            return [{"file": name, "ok": st["ok"], "why": list(st["problems"]), "notes": st["notes"], "cur": st.get("cur"),
                     "account": st["account"] if isinstance(st["account"], str) else None,
                     **{k: st[k] for k in ("nr", "date", "old", "new", "in", "out", "count")}} for st in _read_file(self.bank, name)]
        except BankError as e:
            return [{"file": name, "ok": False, "why": ["file: " + str(e)], "notes": []}]

    def trial(self, iban, day=None):
        """A payment file of one cent to another account of this client, to try at the bank. It is on no list, so it
        books and pays nothing here. Returns the name of the file."""
        if not self.accounts:
            raise OfficeError("this client file has no bank account of its own")
        now = datetime.datetime.fromtimestamp(self.clock())
        stamp = now.strftime("%Y%m%d-%H%M%S")
        try:
            data = credit_transfer(self.name, self.accounts[0], day or self.today(),
                                   [{"id": "TRIAL", "name": self.name, "iban": iban, "eur": 0.01, "ref": "Test Volmandaat"}],
                                   f"VM-{self.number}-TRIAL-{stamp}", now)
        except SepaError as e:
            raise OfficeError(str(e)) from None
        os.makedirs(self.out, mode=0o700, exist_ok=True)
        _write(os.path.join(self.out, f"trial-{stamp}.xml"), data)
        return f"trial-{stamp}.xml"

    def view(self):
        """What the window shows: what needs a look, what is in order, and what is on the list."""
        look = [i for i in self._invoices("flagged") if "known" not in i]
        items = list(self._items().values())
        return {"look": look, "clean": self._invoices("clean"), "items": items, "proposals": self.proposals.all()}


# ---- the office -----------------------------------------------------------------------------------

class Office:
    """A folder with client files. The person's program changes it, the assistant's only reads office.json."""

    def __init__(self, folder, clock=time.time):
        self.folder, self.clock = os.path.abspath(folder), clock
        self._files, self._lock = {}, threading.RLock()
        os.makedirs(self.folder, mode=0o700, exist_ok=True)

    @property
    def _path(self):
        return os.path.join(self.folder, "office.json")

    def clients(self):
        """{number: {"name", "vat", "accounts", "assistant"}}"""
        try:
            with open(self._path, encoding="utf-8") as f:
                raw = json.load(f)
            return {int(n): c for n, c in sorted(raw["clients"].items(), key=lambda x: int(x[0]))}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            raise OfficeError("office.json cannot be read") from None

    def _save(self, clients):
        _write(self._path, json.dumps({"v": 1, "clients": {str(n): c for n, c in clients.items()}}, ensure_ascii=False, indent=1).encode())

    @staticmethod
    def _about(name, vat, accounts):
        name = " ".join("".join(c if c.isprintable() else " " for c in str(name)).split())[:70]
        number, accounts = number_of(vat), [_squeeze(str(a)).upper() for a in accounts if str(a).strip()]
        if not name:
            raise OfficeError("the name is missing")
        if number is None:
            raise OfficeError("this is not a VAT number, or its check digits are wrong")
        if not all(iban_ok(a) for a in accounts):
            raise OfficeError("the check digits of an account number are wrong")
        return {"name": name, "vat": number, "accounts": list(dict.fromkeys(accounts))}

    def add_client(self, name, vat, accounts=(), assistant=True):
        with self._lock:
            clients, about = self.clients(), self._about(name, vat, accounts)
            if any(c["vat"] == about["vat"] for c in clients.values()):
                raise OfficeError("there is already a client file with this VAT number")
            if len(clients) >= MAX_CLIENTS:
                raise OfficeError("there are too many client files")
            number = max(clients, default=0) + 1
            folder = self.client_folder(number)
            for part in ("invoices", "statements", "ready"):
                os.makedirs(os.path.join(folder, part), mode=0o700, exist_ok=True)
            clients[number] = dict(about, assistant=bool(assistant))
            self._save(clients)
            return number

    def change_client(self, number, name=None, accounts=None, assistant=None):
        with self._lock:
            clients = self.clients()
            if number not in clients:
                raise OfficeError("there is no such client file")
            old = clients[number]
            clients[number] = dict(self._about(old["name"] if name is None else name, old["vat"],
                                               old["accounts"] if accounts is None else accounts),
                                   assistant=old["assistant"] if assistant is None else bool(assistant))
            self._save(clients)

    def client_folder(self, number):
        return os.path.join(self.folder, "clients", f"{number:04d}")

    def client(self, number, assistant=False):
        """The ClientFile with this number. assistant=True: only one that is open for the assistant."""
        about = self.clients().get(number)
        if about is None or (assistant and about.get("assistant") is not True):
            raise OfficeError("there is no such client file")
        with self._lock:
            old = self._files.get(number)
            if old is None or old[0] != about:
                old = self._files[number] = (about, ClientFile(self.client_folder(number), number, about, self.clock))
            if not assistant:       # only the person's program finishes what the person approved
                old[1].resume()
            return old[1]

    def waiting(self):
        """{number: how many proposals wait}, for the client files where one was ever made."""
        out = {}
        for number in self.clients():
            if os.path.exists(os.path.join(self.client_folder(number), "proposals.jsonl")):
                out[number] = len(self.client(number).proposals.waiting())
        return out

    def keys(self):
        """The keys of the owner, the door and the assistant's side, made at the first use: {name: seed}."""
        path = os.path.join(self.folder, "keys.json")
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            with open(path, encoding="utf-8") as f:
                return {k: bytes.fromhex(v) for k, v in json.load(f).items()}
        seeds = {k: os.urandom(32) for k in ("owner", "door", "assistant")}
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({k: v.hex() for k, v in seeds.items()}, f)
        return seeds


def add_office_tools(host, office):
    """Give a ToolHost the tools of every client file, each with the number of the client in front."""
    from .bridge import ToolFailure, _AxlValue

    def refuse(e):
        return ToolFailure(str(e))

    def tool(name):
        def run(a, caller):
            a = dict(a)
            try:
                _, schema, handler, wants = office.client(a.pop("client"), assistant=True).tools[name]
                if not schema.startswith("{"):
                    a = a["record"]
                return handler(a, caller) if wants else handler(a)
            except (OfficeError, SupplierError) as e:
                raise refuse(e) from None
        return run

    def clients(_):
        try:
            out = []
            for number, about in office.clients().items():
                if about.get("assistant") is True:
                    waiting = office.client(number, assistant=True).proposals.waiting()
                    out.append({"client": number, "name": _outside(about["name"]), "waiting": len(waiting)})
            return _AxlValue({"items": out[:1000], "count": len(out)})
        except (OfficeError, SupplierError, ValueError) as e:
            raise refuse(e) from None

    model = ClientFile(os.path.join(office.folder, "clients", "none"), 0, {"name": "-", "vat": "BE0123456749", "accounts": []})
    for name, (doc, schema, _, _) in model.tools.items():
        inner = schema[1:].strip() if schema.startswith("{") else f"record: {schema}}}"
        host.add_tool(name, doc, "{client: int<1..999999>, " + inner, tool(name), caller=True)
    host.add_tool("office.clients", "The client files you may work in: their number, their name and how many proposals "
                  "wait for the person.", "{}", clients)


# ---- for Claude: an MCP server over the folder -------------------------------------------------------

def default_folder():
    from .app import data_dir
    return os.path.join(data_dir(), "office")


def local_bridge(office):
    """(DeviceBridge, server): a door on this computer with the office's tools, and the bridge to it. The
    right lasts as long as the program: 30 days at most."""
    from .bridge import DeviceBridge, Peer, Pins, ToolHost
    from .link import connect, serve
    from .noise import KeyPair
    from .token import Signer, issue
    seeds = office.keys()
    owner, door, agent = Signer(seeds["owner"]), Signer(seeds["door"]), Signer(seeds["assistant"])
    static, mine = KeyPair(), KeyPair()
    host = ToolHost(door, owner.public, name="office", state=os.path.join(office.folder, "door"))
    add_office_tools(host, office)
    server = serve("127.0.0.1", 0, door, static, host.handle, pattern="XX")
    token = issue(owner, agent.public, "*", ["call", "discover", "describe"], int(time.time()) + 30 * 86400, rsc=door.public)
    peer = Peer("office", lambda: connect("127.0.0.1", server.address[1], agent, static=mine, pattern="XX",
                                          expect_peer=door.public), [[token]])
    # these tools are our own and come with this program, so there is no stranger's description to approve
    return DeviceBridge([peer], pins=Pins(tofu=True)), server


def command():
    """How another program starts `volmandaat` on this computer: [program, arguments...]."""
    if getattr(sys, "frozen", False):       # the window and the command stand side by side
        end = ".exe" if sys.platform == "win32" else ""
        return [os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "volmandaat" + end)]
    return [sys.executable, "-m", "volmandaat"]


def claude_config(folder):
    """The settings of Claude Desktop that connect it to this office."""
    program, *args = command()
    return json.dumps({"mcpServers": {"volmandaat-office": {
        "command": program, "args": [*args, "office", "mcp", "--folder", os.path.abspath(folder)]}}}, indent=2, ensure_ascii=False)


def claude_folders():
    """Where Claude Desktop keeps its settings on this computer, as far as it is installed."""
    home = os.path.expanduser("~")
    if sys.platform == "win32":     # the app from the store keeps its files in a folder of its own
        local = os.environ.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local")
        found = [os.path.join(os.environ.get("APPDATA") or os.path.join(home, "AppData", "Roaming"), "Claude")]
        try:
            found += [os.path.join(local, "Packages", n, "LocalCache", "Roaming", "Claude")
                      for n in sorted(os.listdir(os.path.join(local, "Packages"))) if n.startswith("Claude_")]
        except OSError:
            pass
    elif sys.platform == "darwin":
        found = [os.path.join(home, "Library", "Application Support", "Claude")]
    else:
        found = [os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config"), "Claude")]
    return [f for f in found if os.path.isdir(f)]


def connect_claude(folder, places=None):
    """Add this office to the settings of Claude Desktop, when the person asked for it. Everything else
    in those settings stays, and the old file is kept next to it. Returns the files that were written."""
    mine, todo = json.loads(claude_config(folder))["mcpServers"], []
    for place in claude_folders() if places is None else places:
        path = os.path.join(place, "claude_desktop_config.json")
        try:
            with open(path, "rb") as f:
                old = f.read()
        except FileNotFoundError:
            old = b""
        try:
            settings = json.loads(old.decode("utf-8-sig")) if old.strip() else {}
            servers = settings.setdefault("mcpServers", {})
            servers.update(mine)
        except (ValueError, AttributeError, TypeError):
            raise OfficeError("the settings of Claude Desktop cannot be read, so nothing was changed") from None
        todo.append((path, old, json.dumps(settings, indent=2, ensure_ascii=False).encode()))
    if not todo:
        raise OfficeError("Claude Desktop was not found on this computer")
    for path, old, new in todo:
        if old and old != new:
            _write(path + ".before-volmandaat", old)
        _write(path, new)
    return [path for path, _, _ in todo]


def main(argv=None):
    p = argparse.ArgumentParser(prog="volmandaat office", description="Your own client files, for an assistant that proposes "
                                                                      "and a person who approves in the app.")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, text in (("mcp", "the MCP server that Claude starts"), ("config", "print what to paste in Claude Desktop"),
                       ("clients", "list the client files")):
        s = sub.add_parser(name, help=text)
        s.add_argument("--folder", help="the office folder (default: the one of the app)")
    a = p.parse_args(argv)
    folder = a.folder or default_folder()
    if a.cmd == "config":
        print(claude_config(folder))
        return 0
    office = Office(folder)
    try:
        if a.cmd == "clients":
            for number, c in office.clients().items():
                print(f"{number}\t{c['vat']}\t{c['name']}\t{'open' if c.get('assistant') else 'closed'} for the assistant")
            return 0
        bridge, server = local_bridge(office)
    except (OfficeError, SupplierError) as e:
        print(f"volmandaat office: {e}", file=sys.stderr)
        return 1
    try:
        bridge.server().serve_stdio()
    except KeyboardInterrupt:
        pass
    finally:
        server.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
