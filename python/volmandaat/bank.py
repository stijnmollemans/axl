"""Bank statements: an invoice is paid when the bank says so.

An assistant that prepared a payment has not paid anything: a person signs at the bank, and
only the statement shows what left the account. This module reads the statement on the door
and moves an invoice to its paid state from that evidence alone.

    read_coda(bytes)                  the statements in a CODA file, recomputed
    settle(statements, work)          each payment matched to the follow-up list, once
    add_bank_tools(host, folder, work)   bank.read, bank.list, bank.settle

CODA is the Belgian coded statement of account (Febelfin, version 2: lines of 128 positions).
The reader recomputes what the file states about itself: the closing balance from the opening
balance and the movements, the totals and the number of lines in the last record, the order of
the lines, the check digits of each structured communication.

A payment is matched on its structured communication (or ISO 11649 reference) only, never on a
name or on words in free text. It settles an invoice when the amount is the invoice's and the
money went to the account on the checked invoice. Everything else is reported for a person: a
second payment of the same invoice, another amount, another currency, another account or none
that can be compared, a credit note that was paid, an invoice that was never booked, a payment
that the bank sent back. An invoice whose payment came back goes to "disputed" by hand, and
from there it can be booked and paid again.

What this cannot know: a statement has no signature. Whoever can put a file in the statements
folder can make an invoice look paid, so that folder belongs to the link with the bank alone.
The tools give no accounting advice. Standard library only. Volmandaat was conceived by Stijn Mollemans.
See NOTICE.
"""
import base64
import datetime
import hashlib
import os
import re
import stat
from decimal import Decimal

from .followup import FollowupError
from .invoice import _FILE, _IBAN, _IDENT, _accounts, _axl, _dec, _number, _outside, _plain, _show, creditor_ref_ok
from .invoice import iban_ok, structured_ref

MAX_CODA = 4 << 20      # bytes of one file
MAX_MOVES = 200         # movements of one statement in one answer
MAX_READ = 32 << 20     # bytes of statements that one call settles; "more" then says that there are others
MAX_FLAGGED = 50        # payments for a person in one answer
LINE = 128

_CUR = re.compile(r"[A-Z]{3}")
_BIC = re.compile(r"[A-Z]{6}[A-Z0-9]{2}([A-Z0-9]{3})?")
_DIGITS = re.compile(r"[0-9]+")     # str.isdigit() also takes digits that int() cannot read
_PAYMENT_TYPES = "03567"    # a line that is itself a payment: not a total (1, 2), not a breakdown (8, 9)


class BankError(ValueError):
    """These bytes are not a statement this reader can vouch for."""


# ---- reading ----------------------------------------------------------------------------------

def _rows(data):
    if not isinstance(data, (bytes, bytearray)):
        raise BankError("a statement is bytes")
    if len(data) > MAX_CODA:
        raise BankError(f"the file is larger than {MAX_CODA} bytes")
    try:
        text = bytes(data).decode("utf-8")
    except UnicodeDecodeError:
        text = bytes(data).decode("latin-1")    # how most banks write a name with an accent
    rows = [r[:-1] if r.endswith("\r") else r for r in text.split("\n")]
    while rows and not rows[-1]:
        rows.pop()
    if not rows:
        raise BankError("the file is empty")
    for number, row in enumerate(rows, 1):
        if len(row) != LINE:
            raise BankError(f"line {number} has {len(row)} positions, not {LINE}: not a CODA file")
        if any(ord(c) < 32 or 127 <= ord(c) < 160 for c in row):
            raise BankError(f"line {number} holds a control character")
    return rows


def _date(text, number, zero=False):
    if zero and text == "000000":
        return None
    try:
        if not _DIGITS.fullmatch(text):
            raise ValueError
        day, month, year = int(text[:2]), int(text[2:4]), int(text[4:])
        return datetime.date(2000 + year if year < 70 else 1900 + year, month, day).isoformat()
    except ValueError:
        raise BankError(f"line {number}: {text!r} is not a date") from None


def _money(sign, digits, number):
    if sign not in "01" or not _DIGITS.fullmatch(digits):
        raise BankError(f"line {number}: an amount is a sign and fifteen digits")
    d = Decimal(int(digits)) / 1000
    return -d if sign == "1" else d


def _num(text, number, what):
    if not _DIGITS.fullmatch(text):
        raise BankError(f"line {number}: {what} is not a number")
    return int(text)


def _bban_to_iban(bban):
    """A Belgian account of twelve digits as an IBAN, or None when its own check digits fail."""
    if not re.fullmatch(r"[0-9]{12}", bban) or int(bban[10:]) != (int(bban[:10]) % 97 or 97):
        return None
    return f"BE{98 - int(bban + '111400') % 97:02d}{bban}"


def _account(field, structure=None):
    """(account, currency) from a field of 37 positions. An account that is not a valid IBAN
    stays outside text. The layout of the statement's own account follows its structure code;
    for a counterparty the standard fixes none, so the currency is looked for at the end."""
    if structure == "0":
        body, cur = field[:12], field[13:16]
    else:
        body, cur = (field[:34], field[34:]) if not field[34:].strip() or _CUR.fullmatch(field[34:]) else (field, "")
        if structure == "2":
            body = body[:31]        # after it: three positions of the bank's own
    parts = body.split()
    if not _CUR.fullmatch(cur):
        cur = parts.pop() if len(parts) > 1 and _CUR.fullmatch(parts[-1]) else None
    if not parts:
        return None, cur
    acct = "".join(parts)
    acct = _bban_to_iban(acct) or acct
    return (acct if _IBAN.fullmatch(acct) and iban_ok(acct) else _outside(" ".join(parts))), cur


def _text(s):
    s = " ".join(s.split())
    return _outside(s) if s else None


def _reference(kind, comm):
    """(ref, text, note) from a movement's communication."""
    if kind != "1":
        return None, _text(comm), None
    code, body = comm[:3], comm[3:]
    if code in ("101", "102"):
        ref = structured_ref(body[:12])
        return (ref, None, None) if ref else (None, _text(body), "check digits")
    if code == "100":
        rf = body.split()[0].upper() if body.split() else ""
        return (rf, None, None) if creditor_ref_ok(rf) else (None, _text(body), "check digits")
    return None, _text(body), None      # card payments, direct debits and the rest: no invoice reference


def read_coda(data):
    """The statements of a CODA file, each as a record with its movements under "moves" and the
    result of the recomputation under ok, problems and notes. Raises BankError when the bytes
    are not a CODA file of version 2."""
    out, st, mv = [], None, None
    for number, row in enumerate(_rows(data), 1):
        kind = row[0]
        if kind == "0":
            if st is not None:
                raise BankError(f"line {number}: a new file starts before the last one ended")
            if row[127] != "2":
                raise BankError(f"line {number}: not CODA version 2")
            st = {"made": _date(row[5:11], number), "duplicate": row[16] == "D", "bic": row[60:71].strip(),
                  "moves": [], "records": 0, "lines": []}
            mv = None
            continue
        if st is None:
            raise BankError(f"line {number}: a file starts with a line of type 0")
        if kind == "1":
            if "old" in st:
                raise BankError(f"line {number}: a second opening balance")
            if row[1] not in "0123":
                raise BankError(f"line {number}: unknown account structure")
            st["field"] = row[5:42]
            st["account"], st["cur"] = _account(row[5:42], row[1])
            st["old"], st["old_date"] = _money(row[42], row[43:58], number), _date(row[58:64], number)
            st["holder"], st["nr"] = _text(row[64:90]), _num(row[125:128], number, "the statement number")
            st["records"] += 1
        elif kind == "2" and row[1] in "123":
            if "old" not in st or "new" in st:
                raise BankError(f"line {number}: a movement outside a statement")
            seq, det = _num(row[2:6], number, "the sequence number"), _num(row[6:10], number, "the detail number")
            st["records"] += 1
            if row[1] == "1":
                amount = _money(row[31], row[32:47], number)
                mv = {"n": seq, "d": det, "amount": amount, "date": _date(row[115:121], number),
                      "value": _date(row[47:53], number, zero=True), "bank": row[10:31].strip(), "code": row[53:61],
                      "kind": row[61], "comm": row[62:115], "parts": {"1"}}
                if not _DIGITS.fullmatch(mv["code"]) or mv["kind"] not in "01":
                    raise BankError(f"line {number}: a movement has a transaction code of eight digits and a "
                                    "communication type 0 or 1")
                st["moves"].append(mv)
                continue
            if mv is None or (seq, det) != (mv["n"], mv["d"]) or row[1] in mv["parts"] or max(mv["parts"]) > row[1]:
                raise BankError(f"line {number}: a movement's second or third line without its first")
            mv["parts"].add(row[1])
            if row[1] == "2":
                mv["comm"] += row[10:63]
                mv["bic"] = row[98:109].strip()
                mv["back"] = row[112] if row[112] in "12345" else ""    # 1 reject, 2 return, 3 refund, 4 reversal, 5 cancellation
            else:
                mv["iban"], mv["cur"] = _account(row[10:47])
                mv["name"] = _text(row[47:82])
                mv["comm"] += row[82:125]
        elif kind == "3" and row[1] in "123":
            if mv is None or "new" in st:
                raise BankError(f"line {number}: an information line without a movement")
            st["records"] += 1
        elif kind == "8":
            if "old" not in st or "new" in st:
                raise BankError(f"line {number}: a closing balance without an opening balance")
            if row[4:41] != st["field"]:
                raise BankError(f"line {number}: the closing balance names another account than the opening balance")
            st["new"], st["date"] = _money(row[41], row[42:57], number), _date(row[57:63], number)
            st["records"] += 1
        elif kind == "4":
            if "new" not in st:
                raise BankError(f"line {number}: a free message before the closing balance")
        elif kind == "9":
            if "new" not in st:
                raise BankError(f"line {number}: the file ends without a closing balance")
            stated = (_num(row[16:22], number, "the number of lines"), _money("0", row[22:37], number),
                      _money("0", row[37:52], number))
            out.append(_statement(st, stated))
            st, mv = None, None
        else:
            raise BankError(f"line {number}: unknown type of line")
    if st is not None:
        raise BankError("the file stops before its last line")
    return out


def _parts_off(moves):
    """Mark the payments of a collective transfer whose total is not the sum of its parts: the
    balance vouches for the total alone. Returns how many transfers that are."""
    groups, off = [], 0
    for mv in moves:
        if "d" not in mv or not groups:
            groups.append([])
        groups[-1].append(mv)
    for total, *parts in groups:
        parts = [p for p in parts if p["pay"]]
        if parts and sum(_dec(p["amount"]) for p in parts) != _dec(total["amount"]):
            off += 1
            for p in parts:
                p["off"] = True
    return off


def _statement(st, stated):
    """The record of one statement, with what the recomputation found."""
    problems, notes, moves = [], [], []
    debit = credit = Decimal(0)
    last = None
    for mv in st["moves"]:
        if mv["d"] == 0:
            debit, credit = debit - min(mv["amount"], 0), credit + max(mv["amount"], 0)
        step = (mv["n"], mv["d"])
        if last is None:
            right = step == (1, 0)
        else:
            right = step in ((last[0], last[1] + 1), ((last[0] + 1) % 10000, 0))
        if not right and not any(p.startswith("order") for p in problems):
            problems.append(f"order: movement {mv['n']:04d}.{mv['d']:04d} does not follow "
                            + ("the opening balance" if last is None else f"{last[0]:04d}.{last[1]:04d}"))
        last = step
        ref, text, note = _reference(mv["kind"], mv["comm"])
        if note and not any(n.startswith("reference") for n in notes):
            notes.append("reference: a structured communication has wrong check digits and is kept as text")
        row = {"n": mv["n"], "amount": _number(mv["amount"]), "date": mv["date"], "code": mv["code"]}
        if mv["d"]:
            row["d"] = mv["d"]
        if mv["value"]:
            row["value"] = mv["value"]
        if mv["bank"]:
            row["bank"] = mv["bank"] if _IDENT.fullmatch(mv["bank"]) else _outside(mv["bank"])
        if ref:
            row["ref"] = ref
        if text:
            row["text"] = text
        for name in ("iban", "name"):
            if mv.get(name):
                row[name] = mv[name]
        if mv.get("back"):
            row["back"] = True
        row["pay"] = mv["code"][0] in _PAYMENT_TYPES
        moves.append(row)
    off = _parts_off(moves)
    if off:
        notes.append(f"parts: {off} collective transfers do not equal the sum of their parts; none of these is settled")
    if st["old"] + credit - debit != st["new"]:
        problems.append(f"balance: {_show(st['old'])} + {_show(credit)} - {_show(debit)} is "
                        f"{_show(st['old'] + credit - debit)}, not {_show(st['new'])}")
    if (debit, credit) != stated[1:]:
        problems.append(f"totals: the movements give {_show(debit)} out and {_show(credit)} in, the last line says "
                        f"{_show(stated[1])} and {_show(stated[2])}")
    if st["records"] != stated[0]:
        problems.append(f"lines: the file holds {st['records']} lines, its last line says {stated[0]}")
    if not isinstance(st["account"], str):
        problems.append("account: the account of the statement is not a valid IBAN")
    if st["duplicate"]:
        notes.append("duplicate: the bank marked this file as a second copy")
    rec = {"account": st["account"], "nr": st["nr"], "date": st["date"], "old": _number(st["old"]),
           "new": _number(st["new"]), "out": _number(debit), "in": _number(credit),
           "count": sum(1 for m in moves if "d" not in m)}
    if st["cur"]:
        rec["cur"] = st["cur"]
    if st["holder"]:
        rec["holder"] = st["holder"]
    if st["bic"] and _BIC.fullmatch(st["bic"]):
        rec["bic"] = st["bic"]
    ident = "\x1f".join(str(_plain(rec[k])) for k in ("account", "nr", "date", "old", "new")) + "\x1f" + str(len(moves))
    rec["key"] = "st-" + hashlib.blake2s(ident.encode(), digest_size=10).hexdigest()
    rec.update(ok=not problems, problems=problems, notes=notes, moves=moves)
    return rec


# ---- settling ---------------------------------------------------------------------------------

def _same(a, b):
    try:
        return _dec(a) == _dec(b)
    except (ArithmeticError, TypeError, ValueError):
        return False


def _line(st, mv):
    """The proof that a movement gives: where it stands, when it was and how much."""
    proof = {"account": st["account"], "statement": f"{st['date'][:4]}-{st['nr']:03d}",
             "line": f"{mv['n']:04d}" + (f".{mv['d']:04d}" if "d" in mv else ""), "date": mv["date"],
             "amount": -mv["amount"]}
    if isinstance(mv.get("iban"), str):
        proof["to"] = mv["iban"]
    return proof


def _asked(data):
    """The valid accounts an invoice asks to be paid on."""
    return {a for a in _accounts(data) if iban_ok(a)}


def settle(statements, work, state="paid", expect="booked", accounts=None, who=None):
    """Match the payments of checked statements to the items of a Worklist and move each paid
    invoice from `expect` to `state`, with the line of the statement as proof.

    An item is an invoice record under "data" (ref, payable, iban), as inv.list gives it. The
    same statement read again changes nothing. Returns counts and the payments a person must
    look at; raises BankError when a statement does not add up or is of another account."""
    for st in statements:
        if not st["ok"]:
            raise BankError("a statement does not add up; nothing was settled")
        if accounts is not None and st["account"] not in accounts:
            raise BankError("a statement is of an account this door does not keep; nothing was settled")
    by_ref = work.index("ref")
    paid_to = {}        # (account, amount) -> an item that was paid there: to recognise money that came back
    drawn = {}          # the statement that settled an item in this call
    res = {"statements": len(statements), "paid": 0, "sum": Decimal(0), "known": 0, "unknown": 0, "free": 0,
           "in": 0, "flagged": []}

    def flag(st, mv, problem, key=None):
        row = {"statement": st["key"], "n": mv["n"], "amount": mv["amount"], "problem": problem}
        if "d" in mv:
            row["d"] = mv["d"]
        if key:
            row["key"] = key
        res["flagged"].append(row)

    def paid(item, proof):
        if "to" in proof and "amount" in proof:
            paid_to.setdefault((proof["to"], str(proof["amount"])), item["key"])

    for item in (i for items in by_ref.values() for i in items):
        for proof in item["proofs"]:
            paid(item, proof)

    for st in statements:
        for mv in st["moves"]:
            if not mv["pay"]:
                continue
            ref, items = mv.get("ref"), None
            if ref:
                items = by_ref.get(ref)
            if mv["amount"] > 0:
                res["in"] += 1
                before = paid_to.get((_plain(mv.get("iban")), str(mv["amount"])))
                if items:
                    flag(st, mv, "returned: the bank shows money coming in under the reference of this invoice",
                         items[0]["key"])
                elif mv.get("back"):
                    flag(st, mv, "returned: the bank sent a payment back", before)
                elif before:
                    flag(st, mv, "returned: the amount of a paid invoice came back from the account it was paid to",
                         before)
                continue
            if mv.get("back"):
                flag(st, mv, "returned: the bank marks this movement as a return or a correction",
                     items[0]["key"] if items else None)
                continue
            if not ref:
                res["free"] += 1
                continue
            if not items:
                res["unknown"] += 1
                continue
            if len(items) > 1:
                flag(st, mv, "reference: several invoices on the list carry this payment reference")
                continue
            item = items[0]
            data, key = item["data"] or {}, item["key"]
            proof = _line(st, mv)
            if any(all(had.get(k) == proof[k] for k in ("account", "statement", "line", "date", "amount"))
                   for had in item["proofs"]) and drawn.get(key, st["key"]) == st["key"]:
                res["known"] += 1
                continue
            if item.get("proof") is not None:
                flag(st, mv, "twice: this invoice was already paid by another line of a statement", key)
                continue
            asked, cur = _asked(data), _plain(data.get("cur"))
            if item["state"] != expect:
                flag(st, mv, f"state: the bank paid this invoice while it is '{item['state']}', not '{expect}'", key)
            elif data.get("kind") == "credit":
                flag(st, mv, "kind: the bank paid a credit note, which asks for no payment", key)
            elif mv.get("off"):
                flag(st, mv, "parts: the parts of this collective transfer do not add up to its total", key)
            elif cur and st.get("cur") and cur != st["cur"]:
                flag(st, mv, "currency: the account is kept in another currency than the invoice", key)
            elif not _same(data.get("payable"), -mv["amount"]):
                flag(st, mv, "amount: the bank paid another amount than the invoice asks", key)
            elif "to" not in proof or not asked:
                flag(st, mv, "account: " + ("the statement" if asked else "the invoice")
                     + " gives no valid account, so where the money went cannot be compared", key)
            elif proof["to"] not in asked:
                flag(st, mv, "account: the money went to another account than the one on the checked invoice", key)
            else:
                try:
                    work.step(key, state, expect=expect, proof=proof, who=who)
                except ValueError as e:
                    flag(st, mv, "list: " + str(e), key)
                    continue
                item["proof"] = proof       # for a second line of the same statement
                item["proofs"].append(proof)
                item["state"], drawn[key] = state, st["key"]
                paid(item, proof)
                res["paid"] += 1
                res["sum"] += -Decimal(str(mv["amount"]))
    res["sum"] = _number(res["sum"])
    res["for_a_person"] = len(res["flagged"])
    res["flagged"] = res["flagged"][:MAX_FLAGGED]
    return res


# ---- tools for a door -------------------------------------------------------------------------

def _names(folder):
    try:
        names = sorted(n for n in os.listdir(folder) if _FILE.fullmatch(n) and n.lower().endswith((".cod", ".coda")))
    except OSError:
        raise BankError("the statements folder cannot be read") from None
    return names


def _file(folder, name):
    path = os.path.join(folder, name)
    try:
        info = os.lstat(path)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_CODA:
            raise BankError("not a regular file of a statement's size")
        with open(path, "rb") as f:
            return f.read(MAX_CODA + 1)
    except OSError:
        raise BankError("the file cannot be read") from None


def _read_file(folder, name):
    """The statements of one file. Whatever is wrong with it, only this file is held back."""
    try:
        return read_coda(_file(folder, name))
    except BankError:
        raise
    except (ValueError, ArithmeticError, IndexError):
        raise BankError("a value in it cannot be read") from None


def _summary(st, moves):
    row = {k: v for k, v in st.items() if k != "moves"}
    if moves:
        row["moves"] = st["moves"][:MAX_MOVES]
        row["more"] = len(st["moves"]) > MAX_MOVES
    return row


def add_bank_tools(host, folder=None, work=None, prefix="bank.", state="paid", expect="booked", accounts=None):
    """Give a ToolHost the bank tools.

    <prefix>read    a CODA file sent in the call, recomputed (never settled: a caller's bytes
                    are not the bank's word)
    <prefix>list    with a statements folder: the statements waiting there, recomputed
    <prefix>settle  with a folder and a followup.Worklist: the payments of the folder's
                    statements matched to the list; each paid invoice moves from `expect` to
                    `state` with the statement line as proof

    accounts: the IBANs this door keeps; a statement of another account is refused. A file name
    is never a path: only regular .cod or .coda files directly in the folder are read. Nothing
    is moved or deleted."""
    from .bridge import ToolFailure, _AxlValue

    def tool(fn):
        def run(a, caller=None):
            try:
                return _AxlValue(_axl(fn(a, caller)))
            except BankError as e:
                raise ToolFailure(str(e)) from None
        return run

    def read(a, _):
        try:
            raw = base64.urlsafe_b64decode(a["coda"] + "=" * (-len(a["coda"]) % 4))
        except ValueError:
            raise BankError("coda is not bytes") from None
        return {"statements": [_summary(st, a.get("moves", False)) for st in read_coda(raw)]}

    def files(a):
        names = _names(folder)
        if a.get("file"):
            if a["file"] not in names:
                raise BankError("there is no such statement file")
            return [a["file"]]
        if a.get("after"):
            names = [n for n in names if n > a["after"]]
        return names

    def listed(a, _):
        out, limit, last = [], a.get("limit", 20), None
        names = files(a)
        for name in names:
            if len(out) >= limit:
                break
            last = name
            try:
                out.extend({"file": name, **_summary(st, a.get("moves", False))} for st in _read_file(folder, name))
            except BankError as e:
                out.append({"file": name, "ok": False, "problems": ["file: " + str(e)], "notes": []})
        res = {"items": out, "count": len(out), "more": bool(names) and last != names[-1]}
        if last:
            res["last"] = last
        return res

    def settled(a, caller):
        sts, unread, names, size, last = [], [], files(a), 0, None
        for name in names:
            try:
                size += os.lstat(os.path.join(folder, name)).st_size
            except OSError:
                pass                    # reported below, as a file that cannot be read
            if last and size > MAX_READ:
                break
            last = name
            try:
                found = _read_file(folder, name)
            except BankError:
                unread.append(name)
                continue
            good = [s for s in found if s["ok"] and (accounts is None or s["account"] in accounts)]
            if len(good) != len(found):
                unread.append(name)
            else:
                sts.extend(good)
        try:
            res = settle(sts, work, state, expect, accounts, caller)
        except FollowupError as e:
            raise BankError(str(e)) from None
        if last and last != names[-1]:
            res.update(more=True, last=last)    # not every file was read: go on with after
        res["held_back"] = unread        # files that do not add up or are of another account: nothing taken from them
        res["mark"] = work.mark()
        return res

    host.add_tool(prefix + "read", "Read one bank statement file (CODA) and recompute its balance, totals and line "
                  "count. moves: also the movements.", "{coda: bytes, moves?: bool}", tool(read), caller=True)
    if folder is not None:
        host.add_tool(prefix + "list", "The bank statements waiting in the folder, recomputed.",
                      "{limit?: int<1..50>, after?: text<1..128>, file?: text<1..128>, moves?: bool}", tool(listed),
                      caller=True)
        if work is not None:
            host.add_tool(prefix + "settle", f"Match the payments on the statements to the follow-up list. An "
                          f"invoice moves from '{expect}' to '{state}' when its reference, amount and account are "
                          "on a statement that adds up; the same statement twice changes nothing. flagged: payments "
                          "for a person. more: go on with after.", "{file?: text<1..128>, after?: text<1..128>}",
                          tool(settled), caller=True)


# ---- an example file, for demos and tests -----------------------------------------------------

def example_coda(moves=(("-598.07", 909337554, "BE68539007547034", "Groothandel Peeters bv"),),
                 account="BE35310123456737", old="12500.00", date="2026-12-15", nr=24, holder="Buurtwinkel Janssens bv",
                 off="0", parts=()):
    """A small CODA file as bytes, with sums that are right. moves: (amount, reference or free
    text, counterparty account, name); a whole number as reference becomes a structured
    communication. parts: indexes of moves that are one collective transfer, shown as a total
    with its parts. off adds an error to the closing balance. Not a statement writer."""
    day = datetime.date.fromisoformat(date).strftime("%d%m%y")

    def amount(d):
        return ("1" if d < 0 else "0") + f"{int(abs(d) * 1000):015d}"

    def acct(iban, cur="EUR"):
        return f"{iban:<34}{cur}"

    rows = [f"00000{day}31005 {'':7}{'':10}{holder[:26]:<26}{'BBRUBEBB':<11}00456789034 00000{'':16}{'':16}{'':7}2"]
    old = Decimal(old)
    rows.append(f"12{nr:03d}{acct(account)}{amount(old)}{day}{holder[:26]:<26}{'Zichtrekening':<35}{nr:03d}")
    total, seq, out, cin, lines = old, 0, Decimal(0), Decimal(0), []

    def move(seq, det, d, what, iban, name, kind):
        if isinstance(what, int):
            comm, ctype = f"101{what:010d}{what % 97 or 97:02d}", "1"
        elif isinstance(what, str) and what.startswith("RF"):
            comm, ctype = "100" + what, "1"
        else:
            comm, ctype = str(what or ""), "0"
        more = "1" if iban else "0"
        lines.append(f"21{seq:04d}{det:04d}{'EXMPL' + f'{seq:04d}{det:04d}':<21}{amount(d)}{day}{kind}0101000{ctype}"
                     f"{comm[:53]:<53}{day}{nr:03d}0{more} 0")
        if iban:
            lines.append(f"23{seq:04d}{det:04d}{acct(iban)}{(name or '')[:35]:<35}{'':43}0 0")

    for i, (value, what, iban, name) in enumerate(moves):
        if i in parts and i != parts[0]:
            continue                    # written with the first part, under the total
        seq += 1
        group = [moves[j] for j in parts] if i in parts else []
        d = sum(Decimal(str(g[0])) for g in group) if group else Decimal(str(value))
        if group:
            move(seq, 0, d, "Verzamelopdracht", None, None, "1")
            for det, g in enumerate(group, 1):
                move(seq, det, Decimal(str(g[0])), g[1], g[2], g[3], "5")
        else:
            move(seq, 0, d, what, iban, name, "0")
        total += d
        out, cin = out - min(d, 0), cin + max(d, 0)
    rows += lines
    rows.append(f"8{nr:03d}{acct(account)}{amount(total + Decimal(off))}{day}{'':64}0")
    rows.append(f"9{'':15}{len(lines) + 2:06d}{amount(out)[1:]}{amount(cin)[1:]}{'':75}2")
    assert all(len(r) == LINE for r in rows), [len(r) for r in rows]
    return ("\r\n".join(rows) + "\r\n").encode("latin-1")
