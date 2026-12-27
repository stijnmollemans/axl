"""What the view "My office" of the app shows and does (app.py, app.html), over office.py.

Every action here is one that only a person may do: they are posts of the app's own page, behind
its guards (SPEC 7.1), and no tool for an assistant leads to them.

Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import base64
import json
import os
import subprocess
import sys
import threading

from .apptext import finding, refusal
from .office import MAX_LINES, OfficeError, claude_config, connect_claude
from .phone import READY, Phone

SHOWN = 200         # rows of one list on the screen
DIGITS = 4          # of an account that the person types from a source of their own


def _open_folder(path):
    if sys.platform == "win32":
        os.startfile(path)      # noqa: S606 - our own folder, never a name from outside
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class OfficeView:
    """The posts of the view. office: an office.Office; lang() gives the language of the window; relay: a phone.Relay
    for the telephone of the person, or None to stay off the internet; telephone: offer to link one."""

    def __init__(self, office, lang, relay=None, telephone=READY):
        self.office, self.lang, self.lock = office, lang, threading.RLock()
        self.phone = Phone(office, self.lock, lang, relay) if telephone else None

    def close(self):
        if self.phone:
            self.phone.close()

    def waiting(self, a=None):
        with self.lock:
            try:
                rows = self.office.waiting()
            except ValueError:      # the view itself says what is wrong
                rows = {}
            return {"waiting": sum(rows.values()), "client": next((n for n, k in rows.items() if k), None),
                    "stamp": self._stamp((a or {}).get("client"))}

    def _stamp(self, number):
        """Changes when a file of this client changed, so that the window reads the invoices only then."""
        folder = self.office.client_folder(number) if isinstance(number, int) else self.office.folder
        out = []
        for name in ("invoices", "followup.jsonl", "suppliers.jsonl", "proposals.jsonl", "../../office.json"):
            try:
                out.append(os.stat(os.path.join(folder, name)).st_mtime_ns)
            except OSError:
                out.append(0)
        if self.phone:
            out.append(json.dumps({k: v for k, v in self.phone.view().items() if k not in ("qr", "url")}))
        return "-".join(map(str, out))

    def post(self, a):
        """{"do", "client", ...} -> the view after it, with "said" (what was done) or "bad" (why not)."""
        with self.lock:
            out, number = {}, a.get("client")
            do = a.get("do")
            if do is not None:
                if do not in self.DO or do.startswith("phone-") and not self.phone:
                    raise ValueError("no such action")
                try:
                    out = self.DO[do](self, a) or {}
                except ValueError as e:         # OfficeError, SupplierError, FollowupError, BankError
                    out = {"bad": refusal(str(e), self.lang())}
            try:
                return dict(self.view(out.pop("client", number)), **out)
            except ValueError as e:
                return dict({"clients": [], "client": None, "folder": self.office.folder, "broken": True}, bad=refusal(str(e), self.lang()))

    # ---- what is shown

    def view(self, number):
        clients, waits = self.office.clients(), self.office.waiting()
        rows = [{"n": n, "name": c["name"], "vat": c["vat"], "accounts": c["accounts"], "assistant": c["assistant"] is True,
                 "waiting": waits.get(n, 0)} for n, c in clients.items()]
        out = {"clients": rows, "folder": self.office.folder, "config": claude_config(self.office.folder), "client": None,
               "phone": self.phone.view() if self.phone else None}
        if number not in clients:
            number = next((n for n, k in waits.items() if k), next(iter(clients), None))
        if number is None:
            return out
        c = self.office.client(number)
        v = c.view()
        items, booked = {i["key"]: i for i in v["items"]}, []
        busy = {r["key"] for p in v["proposals"] if p["state"] == "waiting" for r in p["rows"]}
        for i in v["items"]:
            if i["state"] == "booked" and i["key"] not in busy:
                try:
                    booked.append(c._payment(i["key"]))
                except OfficeError as e:
                    booked.append({"key": i["key"], "nr": i["data"]["nr"], "name": (i["data"].get("seller") or {}).get("name"),
                                   "eur": i["data"].get("payable"), "cur": i["data"].get("cur"), "due": i["data"].get("due"),
                                   "why": refusal(str(e), self.lang())})
        count = {s: sum(i["state"] == s for i in v["items"]) for s in ("checked", "booked", "paid", "disputed")}
        out["client"] = {
            "n": number, "count": dict(count, look=len(v["look"]), clean=len(v["clean"])),
            "look": [self._look(i) for i in v["look"][:SHOWN]],
            "clean": [self._row(i) for i in v["clean"] if i["key"] not in busy][:SHOWN]
                     + [self._row(i["data"], i["key"]) for i in v["items"] if i["state"] == "checked" and i["key"] not in busy
                        and not c.proposals.approved(i["key"], "book")][:SHOWN],
            "booked": booked[:SHOWN],
            "disputed": [self._row(i["data"], i["key"]) for i in v["items"] if i["state"] == "disputed"][:SHOWN],
            "waiting": [self._proposal(p) for p in v["proposals"] if p["state"] == "waiting"],
            "done": [dict(self._proposal(p, False), file=c.file_name(p) if p["yes"] else None,
                          paid=any(items[k]["state"] == "paid" for k in p["yes"] if k in items))
                     for p in reversed(v["proposals"]) if p["state"] != "waiting"][:20],
            "statements": [self._statement(s) for s in c.statements()],
            "suppliers": len(c.suppliers.view()), "today": c.today()}
        return out

    def _statement(self, s):
        return dict(s, why=[finding(w, self.lang()) for w in s["why"]], notes=[finding(w, self.lang()) for w in s["notes"]])

    @staticmethod
    def _row(rec, key=None):
        seller = rec.get("seller") or {}
        return {"key": key or rec["key"], "nr": rec.get("nr"), "name": seller.get("name"), "date": rec.get("date"),
                "due": rec.get("due"), "total": rec.get("total"), "cur": rec.get("cur"), "kind": rec.get("kind")}

    def _look(self, rec):
        from .app import invoice_row
        rec = dict({"notes": [], "problems": []}, **rec)
        row = dict(invoice_row(rec, self.lang()), key=rec.get("key"), digest=rec.get("digest"), status="look")
        if any(p.startswith(("supplier: not on", "account: not confirmed")) for p in rec["problems"]) and row["iban"]:
            row["confirm"] = True       # the person types what is not shown, from a source of their own
            row["iban"] = row["iban"][:-DIGITS] + "?" * DIGITS
        return row

    @staticmethod
    def _proposal(p, rows=True):
        out = {"id": p["id"], "kind": p["kind"], "state": p["state"], "t": p["t"], "yes": len(p["yes"]), "no": len(p["no"]),
               "day": p.get("day"), "by": p.get("by", "window")}
        if rows:
            out["rows"] = [r if p["kind"] == "pay" else
                           dict(OfficeView._row(r["data"], r["key"]), account=r["account"]) for r in p["rows"]]
        return out

    # ---- what a person does

    def _client(self, a):
        return self.office.client(a["client"])

    def add(self, a):
        return {"client": self.office.add_client(a["name"], a["vat"], str(a.get("account") or "").split(",")), "said": "added"}

    def assistant(self, a):
        self.office.change_client(a["client"], assistant=a["on"] is True)

    def file(self, a):
        c, data = self._client(a), base64.b64decode(a["data"], validate=True)
        kind = c.store(a["name"], data)
        if kind == "statement":
            return {"said": "statement", "bank": self._settle(c)}
        return {"said": kind}

    def _settle(self, c):
        r = c.settle()
        return r and {"paid": r["paid"], "held": len(r["held_back"]), "flags": [{"n": f.get("n"), "statement": f.get("statement"), "amount": f.get("amount"),
                                                    "text": finding(f["problem"], self.lang())} for f in r["flagged"]]}

    def bank(self, a):
        return {"said": "statement", "bank": self._settle(self._client(a))}

    def import_list(self, a):
        return {"said": "imported", "import": self._client(a).suppliers.import_csv(base64.b64decode(a["data"], validate=True))}

    def confirm(self, a):
        """Put the supplier of this invoice on the list, when the last digits come from the person."""
        c = self._client(a)
        rec = next((i for i in c.view()["look"] if i["file"] == a["file"] and i.get("digest") == a["digest"]), None)
        if rec is None:
            raise OfficeError("this invoice is no longer there, or it changed")
        seller = rec.get("seller") or {}
        if not rec.get("iban") or "".join(str(a["digits"]).split()) != rec["iban"][-DIGITS:]:
            raise OfficeError("these are not the last digits of the account on this invoice")
        number = seller.get("vat") or seller.get("nr")
        known = c.suppliers.get(number)         # an invoice gives a new supplier its name, and never changes one
        c.suppliers.confirm(number, rec["iban"], "" if known and known["name"] else seller.get("name") or "")
        return {"said": "confirmed"}

    def accept(self, a):
        self._client(a).accept(a["file"], a["digest"])

    def dispute(self, a):
        self._client(a).dispute(a["key"])

    def restore(self, a):
        self._client(a).restore(a["key"])

    def propose(self, a):
        """The person makes the proposal: the same road, so the same checks."""
        lines = a["lines"]
        if a["kind"] not in ("book", "pay") or not isinstance(lines, list) or len(lines) > MAX_LINES:
            raise ValueError("not a proposal")
        lines = [{"key": str(i["key"]), "account": "".join(str(i.get("account") or "").split())} for i in lines]
        r = self._client(a).propose(a["kind"], lines)
        if r["refused"]:
            return {"bad": refusal(r["refused"][0]["why"], self.lang())}
        return None

    def answer(self, a):
        name = self._client(a).answer(a["id"], [str(k) for k in a["yes"]], day=a.get("day"), lang=self.lang())
        return {"said": "file" if name else "refused", "file": name}

    def take_back(self, a):
        self._client(a).take_back(a["id"])

    def folder(self, a):
        c = self._client(a)
        _open_folder(c.out if os.path.isdir(c.out) else c.folder)

    def claude(self, a):
        connect_claude(self.office.folder)
        return {"said": "claude"}

    def trial(self, a):
        return {"said": "trial", "file": self._client(a).trial("".join(str(a["account"]).split()).upper())}

    def phone_link(self, a):
        self.phone.link()

    def phone_code(self, a):
        self.phone.code(str(a["code"])[:20])
        return {"said": "phone"}

    def phone_stop(self, a):
        self.phone.stop()

    def phone_remove(self, a):
        self.phone.remove()

    DO = {"add": add, "assistant": assistant, "file": file, "bank": bank, "import": import_list, "confirm": confirm, "accept": accept,
          "dispute": dispute, "restore": restore, "propose": propose, "answer": answer, "back": take_back, "folder": folder,
          "claude": claude, "trial": trial, "phone-link": phone_link, "phone-code": phone_code, "phone-stop": phone_stop,
          "phone-remove": phone_remove}
