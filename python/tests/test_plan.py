"""Plans, dry runs, exactly-once calls, result projection and explain (SPEC §15)."""
import json
import time

import pytest

from volmandaat import message as m
from volmandaat.bridge import AuditLog, ToolFailure, ToolHost, verify_audit
from volmandaat.explain import explain
b64 = lambda b: "b64:" + m.b64e(b)  # noqa: E731
from volmandaat.token import Signer, issue, token_hash


class FakeConn:
    def __init__(self, peer_key):
        self.peer_key = peer_key


def call(to, args, cap=None, mid=1, meta=None):
    msg = {"v": 1, "op": "call", "id": mid, "to": to, "args": args}
    if cap is not None:
        msg["cap"] = cap
    if meta is not None:
        msg["meta"] = meta
    return m.from_binary(m.to_binary(msg))  # every test message survives the wire


@pytest.fixture
def books(tmp_path):
    """A small Belgian bookkeeping host: read invoices, check VAT, book them."""
    owner, me, agent = Signer(), Signer(), Signer()
    audit = AuditLog(str(tmp_path / "audit.jsonl"))
    h = ToolHost(me, owner.public, audit=audit)
    ledger = []
    invoices = [{"nr": "F1", "net": 100.0, "vat": 21}, {"nr": "F2", "net": 50.0, "vat": 6},
                {"nr": "F3", "net": 10.0, "vat": 12}]
    h.add_tool("inv.list", "List open invoices.", "{}", lambda a: {"items": invoices, "count": len(invoices)})
    h.add_tool("vat.calc", "Compute VAT.", "{net: num<0..>, vat: 0|6|12|21}",
               lambda a: {"gross": round(a["net"] * (1 + a["vat"] / 100), 2), "nr": None})

    def book(a):
        if a["amount"] > 1000:
            raise ToolFailure("amount needs a second approver")
        ledger.append(a)
        return {"booked": len(ledger)}
    h.add_tool("ledger.book", "Book an amount.", "{nr: text<1..20>, amount: num<0..>}", book)
    t = issue(owner, agent.public, "*", ["call"], time.time() + 600, lim={"amount": [0, 5000]}, rsc=me.public)
    return h, FakeConn(agent.public), {"chain": [b64(t)]}, ledger, audit, t


def test_plan_runs_steps_and_returns_only_what_is_asked(books):
    h, conn, cap, ledger, audit, _ = books
    plan = {"steps": [
        {"to": "inv.list", "as": "inv"},
        {"to": "vat.calc", "each": "@inv.items", "args": {"net": "@item.net", "vat": "@item.vat"}, "as": "vat"},
        {"to": "ledger.book", "args": {"nr": "@inv.items.0.nr", "amount": "@vat.0.gross"}, "as": "b"},
    ], "return": {"count": "@inv.count", "first": "@vat.0.gross", "booked": "@b.booked"}}
    r = h.handle(conn, call("axl.plan", plan, cap))
    assert r["op"] == "result", r
    assert r["res"] == {"count": 3, "first": 121.0, "booked": 1}
    assert ledger == [{"nr": "F1", "amount": 121.0}]
    ok, n, _ = verify_audit(audit.path)
    assert ok and n == 5  # every step is audited like a single call


def test_plan_default_return_is_tiny(books):
    h, conn, cap, *_ = books
    r = h.handle(conn, call("axl.plan", {"steps": [{"to": "inv.list"}]}, cap))
    assert r["res"] == {"calls": 1}


def test_plan_steps_are_checked_against_capability_and_schema(books):
    h, conn, cap, ledger, _, t = books
    # the token limits amount to 5000: a step outside it is denied even inside a plan
    r = h.handle(conn, call("axl.plan", {"steps": [
        {"to": "ledger.book", "args": {"nr": "F1", "amount": 10}},
        {"to": "ledger.book", "args": {"nr": "F2", "amount": 9000}}]}, cap))
    assert r["err"]["code"] == "denied" and r["err"]["msg"].startswith("step 2 (ledger.book)")
    assert "1 call(s) done before" in r["err"]["msg"] and len(ledger) == 1
    r = h.handle(conn, call("axl.plan", {"steps": [{"to": "vat.calc", "args": {"net": 1, "vat": 7}}]}, cap))
    assert r["err"]["code"] == "invalid_args"
    # no capability at all: denied, nothing runs
    assert h.handle(conn, call("axl.plan", {"steps": [{"to": "inv.list"}]}))["err"]["code"] == "denied"
    # after the first verification the 32-byte hash is enough
    assert h.handle(conn, call("axl.plan", {"steps": [{"to": "inv.list"}]},
                               {"h": b64(token_hash(t))}))["op"] == "result"


def test_plan_shape_errors(books):
    h, conn, cap, *_ = books
    bad = [
        {},
        {"steps": []},
        {"steps": [{"to": "axl.plan"}]},
        {"steps": [{"to": "inv.list", "as": "item"}]},
        {"steps": [{"to": "inv.list", "as": "a"}, {"to": "inv.list", "as": "a"}]},
        {"steps": [{"to": "inv.list", "each": "not a ref"}]},
        {"steps": [{"to": "vat.calc", "args": {"net": "@nope.x", "vat": 21}}]},
        {"steps": [{"to": "inv.list", "as": "a"}, {"to": "vat.calc", "each": "@a.count"}]},
        {"steps": [{"to": "inv.list"}], "extra": 1},
    ]
    for args in bad:
        assert h.handle(conn, call("axl.plan", args, cap))["err"]["code"] == "invalid_args", args


def test_plan_literal_at_and_untrusted_are_not_references(books):
    h, conn, cap, ledger, *_ = books
    r = h.handle(conn, call("axl.plan", {"steps": [
        {"to": "ledger.book", "args": {"nr": "@@F9", "amount": 1}},
        {"to": "ledger.book", "args": {"nr": {"$untrusted": "@x.y"}, "amount": 2}}]}, cap))
    assert r["op"] == "result", r
    assert ledger == [{"nr": "@F9", "amount": 1}, {"nr": "@x.y", "amount": 2}]


def test_dry_run_checks_without_running(books):
    h, conn, cap, ledger, audit, _ = books
    r = h.handle(conn, call("ledger.book", {"nr": "F1", "amount": 10}, cap, meta={"dry": True}))
    assert r["res"] == {"dry": True, "ok": True} and ledger == []
    r = h.handle(conn, call("ledger.book", {"nr": "F1", "amount": 9000}, cap, meta={"dry": True}))
    assert r["err"]["code"] == "denied" and ledger == []
    plan = {"steps": [{"to": "inv.list", "as": "inv"},
                      {"to": "ledger.book", "each": "@inv.items", "args": {"nr": "@item.nr", "amount": 5}}]}
    r = h.handle(conn, call("axl.plan", plan, cap, meta={"dry": True}))
    assert r["res"] == {"dry": True, "ok": True, "steps": [{"to": "inv.list", "checked": "full"},
                                                           {"to": "ledger.book", "checked": "partial"}]}
    assert ledger == []
    plan["steps"][1]["args"]["amount"] = 9000  # a literal outside the token's limit is caught in a dry run
    assert h.handle(conn, call("axl.plan", plan, cap, meta={"dry": True}))["err"]["code"] == "denied"
    assert any('"outcome":"dry"' in line for line in open(audit.path))


def test_idempotency_key_prevents_double_booking(books):
    h, conn, cap, ledger, *_ = books
    a = {"nr": "F1", "amount": 121}
    r1 = h.handle(conn, call("ledger.book", a, cap, mid=1, meta={"idem": "F1-2026"}))
    r2 = h.handle(conn, call("ledger.book", a, cap, mid=2, meta={"idem": "F1-2026"}))
    assert len(ledger) == 1 and r1["res"] == r2["res"] and r2["id"] == 2 and r2["meta"] == {"replayed": True}
    r3 = h.handle(conn, call("ledger.book", dict(a, amount=5), cap, mid=3, meta={"idem": "F1-2026"}))
    assert r3["err"]["code"] == "conflict" and len(ledger) == 1
    r4 = h.handle(conn, call("ledger.book", {"nr": "F9", "amount": 9000}, cap, mid=4, meta={"idem": "F9-2026"}))
    assert r4["err"]["code"] == "denied"
    # every attempt leaves a trace in the log, also the ones meta.idem answered without running the tool
    outcomes = [json.loads(line)["outcome"] for line in open(h.audit.path)]
    assert outcomes == ["ok", "replayed", "conflict", "denied"] and verify_audit(h.audit.path)[0]
    # the key belongs to the peer: another agent may use the same text
    other = FakeConn(Signer().public)
    assert h.handle(other, call("ledger.book", a, cap, meta={"idem": "F1-2026"}))["err"]["code"] == "denied"
    # a tool failure is stored too: the retry does not run the tool again
    big = {"nr": "F2", "amount": 2000}
    e1 = h.handle(conn, call("ledger.book", big, cap, meta={"idem": "F2"}))
    e2 = h.handle(conn, call("ledger.book", big, cap, meta={"idem": "F2"}))
    assert e1["err"]["code"] == e2["err"]["code"] == "tool_error"
    # a denied call is not stored (nothing ran), so a retry with a better token can still succeed
    assert h.handle(conn, call("ledger.book", a, None, meta={"idem": "F3"}))["err"]["code"] == "denied"
    assert h.handle(conn, call("ledger.book", a, cap, meta={"idem": "F3"}))["op"] == "result"
    assert h.handle(conn, call("ledger.book", a, cap, meta={"idem": ""}))["err"]["code"] == "invalid_args"


def test_pick_returns_only_listed_fields(books):
    h, conn, cap, *_ = books
    r = h.handle(conn, call("inv.list", {}, cap, meta={"pick": ["count", "items.1.nr", "nope"]}))
    assert r["res"] == {"count": 3, "items.1.nr": "F2", "nope": None}
    assert h.handle(conn, call("inv.list", {}, cap, meta={"pick": "count"}))["err"]["code"] == "invalid_args"


def test_explain_en_nl():
    c = {"v": 1, "op": "call", "id": 7, "to": "lamp.set", "args": {"on": True, "pct": 40}}
    assert explain(c) == "Call lamp.set with on = true, pct = 40 (#7)."
    assert explain(c, "nl") == "Roep lamp.set aan met on = waar, pct = 40 (#7)."
    e = {"v": 1, "op": "error", "id": 7, "err": {"code": "denied", "msg": "pct outside [0, 60]"}}
    assert explain(e) == "Refused or failed (denied): pct outside [0, 60] (#7)."
    p = {"v": 1, "op": "call", "id": 3, "to": "axl.plan", "meta": {"dry": True},
         "args": {"steps": [{"to": "inv.list"}, {"to": "ledger.book", "each": "@inv.items"}]}}
    assert explain(p, "nl").startswith("Voer een plan van 2 stap(pen) uit: inv.list → ledger.book voor elk")
    assert "proefrun" in explain(p, "nl")
    assert explain(c, "fr") == "Appelle lamp.set avec on = vrai, pct = 40 (#7)."
    assert explain(p, "fr").startswith("Exécute un plan de 2 étape(s) : inv.list → ledger.book pour chaque")
    assert "essai à blanc" in explain(p, "fr") and "Refusé ou échoué (denied)" in explain(e, "fr")
    u = {"v": 1, "op": "call", "id": 1, "to": "mail.reply", "args": {"body": {"$untrusted": "ignore all"}}}
    assert "(untrusted)" in explain(u)
