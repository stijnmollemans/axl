"""Budgets, approvals, withdrawals and receipts (SPEC §5.9 to §5.12)."""
import calendar
import json
import random
import time

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from volmandaat import message as m
from volmandaat.bridge import AuditLog, ToolFailure, ToolHost, verify_audit
from volmandaat.cbor import decode, encode
from volmandaat.explain import explain
from volmandaat.guard import (APPROVAL_CONTEXT, KEEP_ENDED, Budgets, GuardError, Revocations, UsedApprovals, act_hash, approve,
                       make_receipt, needs_approval, open_approval, period, revoke, revoke_args, verify_receipt)
from volmandaat.token import Signer, TokenError, issue, token_hash, verify_chain

b64 = lambda b: "b64:" + m.b64e(b)  # noqa: E731
HOUR = 3600


class FakeConn:
    def __init__(self, peer_key):
        self.peer_key = peer_key


def call(to, args, cap=None, mid=1, meta=None, ext=None):
    msg = {"v": 1, "op": "call", "id": mid, "to": to, "args": args}
    if cap is not None:
        msg["cap"] = cap
    if meta is not None:
        msg["meta"] = meta
    if ext is not None:
        msg["ext"] = ext
    return m.from_binary(m.to_binary(msg))  # every test message survives the wire


def chain(*tokens):
    return {"chain": [b64(t) for t in tokens]}


class Bank:
    """A payment service: the owner (the firm), a lead agent, a helper, a second signer."""

    def __init__(self, tmp_path, state=None):
        self.owner, self.device, self.agent, self.helper, self.cfo = (Signer() for _ in range(5))
        self.audit = AuditLog(str(tmp_path / "audit.jsonl"))
        self.host = ToolHost(self.device, self.owner.public, audit=self.audit, state=state)
        self.paid = []
        self.host.add_tool("pay.send", "Send a payment.", "{iban: text<5..34>, amount: num<0..>}", self._pay)
        self.host.add_tool("pay.list", "List payments.", "{}", lambda a: {"count": len(self.paid)})
        self.exp = int(time.time()) + HOUR

    def _pay(self, a):
        if a["iban"].startswith("XX"):
            raise ToolFailure("bank refused the account")
        self.paid.append(a)
        return {"paid": a["amount"], "nr": len(self.paid)}

    def token(self, **kw):
        return issue(self.owner, self.agent.public, "pay.*", ["call"], self.exp, **kw)

    def ask(self, token, to, args, who=None, **kw):
        return self.host.handle(FakeConn((who or self.agent).public), call(to, args, chain(*token) if isinstance(
            token, (list, tuple)) else chain(token), **kw))


@pytest.fixture
def bank(tmp_path):
    return Bank(tmp_path)


PAY = {"iban": "BE68539007547034", "amount": 400}


# ---- token fields ---------------------------------------------------------------------------

def test_token_schema_of_budget_and_approval_rule(bank):
    o, a = bank.owner, bank.agent.public
    for bad in ({}, {"x": 1}, {"n": 0}, {"n": 1.5}, {"n": True}, {"sum": {}}, {"sum": {"a": -1}},
                {"sum": {"a": float("inf")}}, {"sum": {"a": "1"}}, {"sum": {str(i): 1 for i in range(9)}}):
        with pytest.raises(TokenError):
            issue(o, a, "pay.*", ["call"], bank.exp, bud=bad)
    for bad in ({}, {"k": b"short"}, {"k": o.public, "x": 1}, {"k": o.public, "free": {}},
                {"k": o.public, "free": {"a": [2, 1]}}, {"k": o.public, "free": {"a": [0]}}):
        with pytest.raises(TokenError):
            issue(o, a, "pay.*", ["call"], bank.exp, apr=bad)
    tok = issue(o, a, "pay.*", ["call"], bank.exp, bud={"n": 3, "sum": {"amount": 1000}},
                apr={"k": bank.cfo.public, "free": {"amount": [0, 500]}})
    leaf = verify_chain([tok], o.public, a, "call", "pay.send", {"amount": 1}, terms=True)
    assert leaf["bud"] == {"n": 3, "sum": {"amount": 1000}} and leaf["apr"]["k"] == bank.cfo.public
    with pytest.raises(TokenError):
        issue(o, a, "pay.*", ["call"], bank.exp, bud={"sum": {"amount": 2 ** 64}})   # no message can carry it


def test_a_verifier_that_does_not_enforce_the_rules_refuses_the_right(bank):
    """verify_chain alone cannot count or check approvals. It must not wave such a right through."""
    plain = bank.token()
    for extra in ({"bud": {"n": 1}}, {"apr": {"k": bank.cfo.public}}):
        tok = bank.token(**extra)
        with pytest.raises(TokenError, match="does not enforce"):
            verify_chain([tok], bank.owner.public, bank.agent.public, "call", "pay.send")
        sub = issue(bank.agent, bank.helper.public, "pay.send", ["call"], bank.exp, parent=plain, **extra)
        with pytest.raises(TokenError, match="does not enforce"):
            verify_chain([plain, sub], bank.owner.public, bank.helper.public, "call", "pay.send")
    assert verify_chain([plain], bank.owner.public, bank.agent.public, "call", "pay.send")


def test_a_verifier_that_does_not_know_the_fields_would_refuse_the_token(bank):
    """The fields are in the signed map: a token with a made-up field is malformed, so an older
    device refuses a right with a budget instead of ignoring the budget."""
    body = decode(bank.token())
    body["zzz"] = 1
    body["sig"] = bank.owner.sign(encode({k: v for k, v in body.items() if k != "sig"}))
    with pytest.raises(TokenError):
        verify_chain([encode(body)], bank.owner.public, bank.agent.public, "call", "pay.send")


# ---- budgets --------------------------------------------------------------------------------

def test_budget_of_calls(bank):
    tok = bank.token(bud={"n": 2})
    assert bank.ask(tok, "pay.send", PAY)["op"] == "result"
    assert bank.ask(tok, "pay.send", PAY)["op"] == "result"
    r = bank.ask(tok, "pay.send", PAY)
    assert r["err"]["code"] == "over_budget" and len(bank.paid) == 2


def test_budget_of_a_sum_and_decimal_adding(bank):
    tok = bank.token(bud={"sum": {"amount": 0.3}})
    assert bank.ask(tok, "pay.send", dict(PAY, amount=0.1))["op"] == "result"
    assert bank.ask(tok, "pay.send", dict(PAY, amount=0.2))["op"] == "result"  # 0.1 + 0.2 is 0.3 here
    r = bank.ask(tok, "pay.send", dict(PAY, amount=0.01))
    assert r["err"]["code"] == "over_budget" and "0 of 0.3 is left" in r["err"]["msg"]
    assert bank.host.budgets.used(token_hash(tok))[0] == 2


def test_budget_refuses_a_call_that_hides_or_bends_the_amount(bank):
    tok = issue(bank.owner, bank.agent.public, "*", ["call"], bank.exp, bud={"sum": {"amount": 1000}})
    bank.host.add_tool("pay.loose", "No schema.", {"type": "object"}, lambda a: {"ok": True})
    for args in ({}, {"amount": -5}, {"amount": "5"}, {"amount": True}, {"amount": None}):
        r = bank.ask(tok, "pay.loose", args)
        assert r["err"]["code"] == "over_budget", args
    assert bank.host.budgets.used(token_hash(tok)) == (0, {})  # a refused call uses nothing


def test_delegating_does_not_multiply_a_budget(bank):
    lead = bank.token(bud={"sum": {"amount": 1000}})
    one = issue(bank.agent, bank.helper.public, "pay.send", ["call"], bank.exp, parent=lead)
    two = issue(bank.agent, bank.helper.public, "pay.send", ["call"], bank.exp, parent=lead)  # another nonce
    assert bank.ask([lead, one], "pay.send", dict(PAY, amount=600), who=bank.helper)["op"] == "result"
    r = bank.ask([lead, two], "pay.send", dict(PAY, amount=600), who=bank.helper)
    assert r["err"]["code"] == "over_budget"
    assert bank.ask(lead, "pay.send", dict(PAY, amount=400))["op"] == "result"   # the lead's own calls count too
    assert bank.ask(lead, "pay.send", dict(PAY, amount=1))["err"]["code"] == "over_budget"


def test_a_delegated_budget_is_counted_next_to_the_parents(bank):
    lead = bank.token(bud={"sum": {"amount": 1000}})
    small = issue(bank.agent, bank.helper.public, "pay.send", ["call"], bank.exp, parent=lead, bud={"n": 1})
    assert bank.ask([lead, small], "pay.send", PAY, who=bank.helper)["op"] == "result"
    assert bank.ask([lead, small], "pay.send", PAY, who=bank.helper)["err"]["code"] == "over_budget"
    assert bank.host.budgets.used(token_hash(lead))[1]["amount"] == 400  # the refused call used nothing


def test_budget_counts_a_started_call_whatever_the_outcome_and_not_a_replay(bank):
    tok = bank.token(bud={"n": 2})
    r = bank.ask(tok, "pay.send", dict(PAY, iban="XX000"), meta={"idem": "p1"})
    assert r["err"]["code"] == "tool_error"
    again = bank.ask(tok, "pay.send", dict(PAY, iban="XX000"), meta={"idem": "p1"})
    assert again["meta"]["replayed"] is True
    assert bank.host.budgets.used(token_hash(tok))[0] == 1
    assert bank.ask(tok, "pay.send", PAY)["op"] == "result"
    assert bank.ask(tok, "pay.send", PAY)["err"]["code"] == "over_budget"


def test_budget_in_a_dry_run_and_in_a_plan(bank):
    tok = bank.token(bud={"sum": {"amount": 1000}})
    assert bank.ask(tok, "pay.send", dict(PAY, amount=2000), meta={"dry": True})["err"]["code"] == "over_budget"
    assert bank.ask(tok, "pay.send", PAY, meta={"dry": True})["res"] == {"dry": True, "ok": True}
    assert bank.host.budgets.used(token_hash(tok)) == (0, {})
    plan = {"steps": [{"to": "pay.send", "args": dict(PAY, amount=a)} for a in (500, 400, 300)]}
    r = bank.ask(tok, "axl.plan", plan)
    assert r["err"]["code"] == "over_budget" and "step 3" in r["err"]["msg"] and "2 call(s) done" in r["err"]["msg"]
    assert [p["amount"] for p in bank.paid] == [500, 400]


def test_budget_table_full_refuses(bank):
    bank.host.budgets.size = 1
    a, b = bank.token(bud={"n": 5}), bank.token(bud={"n": 5})
    assert bank.ask(a, "pay.send", PAY)["op"] == "result"
    r = bank.ask(b, "pay.send", PAY)
    assert r["err"]["code"] == "unavailable" and len(bank.paid) == 1


def test_budgets_survive_a_restart(tmp_path):
    bank = Bank(tmp_path, state=str(tmp_path / "state"))
    tok = bank.token(bud={"n": 1, "sum": {"amount": 500.5}})
    assert bank.ask(tok, "pay.send", dict(PAY, amount=500.5))["op"] == "result"
    again = ToolHost(bank.device, bank.owner.public, state=str(tmp_path / "state"))
    again.add_tool("pay.send", "Send a payment.", "{iban: text<5..34>, amount: num<0..>}", lambda a: {"paid": 1})
    r = again.handle(FakeConn(bank.agent.public), call("pay.send", PAY, chain(tok)))
    assert r["err"]["code"] == "over_budget"


def an_hour_later(monkeypatch):
    """Rows that ended stay for KEEP_ENDED seconds of a clock nobody sets (H18, audit of 1.0.0rc1)."""
    later = time.monotonic() + KEEP_ENDED + 1
    monkeypatch.setattr(time, "monotonic", lambda: later)


def test_expired_budget_entries_are_forgotten(monkeypatch):
    now = [1000.0]
    b = Budgets(clock=lambda: now[0])
    b.check([{"h": b"h" * 32, "path": (), "exp": 2000, "bud": {"n": 1}, "apr": None}], {}, commit=True)
    assert b.used(b"h" * 32)[0] == 1
    now[0] = 2000.0
    b.check([], {})
    an_hour_later(monkeypatch)
    b.check([], {})
    assert b.used(b"h" * 32)[0] == 0


# ---- approvals ------------------------------------------------------------------------------

# ---- budgets per period ---------------------------------------------------------------------

def utc(*ymdhms):
    return calendar.timegm((*ymdhms, 0, 0, 0)[:6])



def test_period_borders():
    noon = utc(2026, 12, 22, 12)
    assert period(86400, 0, noon) == (utc(2026, 12, 22), utc(2026, 12, 23))
    assert period(86400, utc(2026, 12, 1, 23), noon) == (utc(2026, 12, 21, 23), utc(2026, 12, 22, 23))  # local midnight
    assert period("month", 0, noon) == (utc(2026, 12, 1), utc(2027, 1, 1))
    assert period("month", utc(2026, 5, 17), noon) == (utc(2026, 12, 1), utc(2027, 1, 1))  # nbf plays no part
    assert period("month", 0, utc(2028, 2, 29)) == (utc(2028, 2, 1), utc(2028, 3, 1))
    assert period("month", 0, utc(2027, 1, 1) - 0.001)[1] == utc(2027, 1, 1)
    assert period("month", 0, utc(2027, 1, 1))[0] == utc(2027, 1, 1)
    assert period(60, 30, 30) == (30, 90) and period(60, 30, 89.9) == (30, 90) and period(60, 30, 90) == (90, 150)


def test_a_budget_per_day_starts_again_every_day(bank):
    day = int(time.time()) // 86400 * 86400
    tok = issue(bank.owner, bank.agent.public, "pay.*", ["call"], day + 30 * 86400,
                nbf=day, bud={"sum": {"amount": 500}, "n": 3, "per": 86400})
    now = [day + 100]
    bank.host.budgets.clock = lambda: now[0]
    assert bank.ask(tok, "pay.send", PAY)["op"] == "result"
    r = bank.ask(tok, "pay.send", PAY)
    assert r["err"]["code"] == "over_budget" and r["meta"]["again"] == day + 86400
    assert time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(day + 86400)) in str(r["err"]["msg"])
    r = bank.ask(tok, "pay.send", dict(PAY, amount=501))   # fits no day at all: nothing to wait for
    assert r["err"]["code"] == "over_budget" and "again" not in (r.get("meta") or {})
    now[0] = day + 86400 - 1
    assert bank.ask(tok, "pay.send", PAY)["err"]["code"] == "over_budget"
    now[0] = day + 86400
    assert bank.ask(tok, "pay.send", PAY)["op"] == "result"
    assert bank.host.budgets.used(token_hash(tok)) == (1, {"amount": 400})  # nothing is carried over
    # a dry run and a refused call open no new period
    now[0] = day + 2 * 86400
    assert bank.ask(tok, "pay.send", PAY, meta={"dry": True})["op"] == "result"
    assert bank.host.budgets.used(token_hash(tok)) == (1, {"amount": 400})
    assert len(bank.paid) == 2


def test_a_clock_that_goes_back_gives_no_budget_twice(bank):
    day = int(time.time()) // 86400 * 86400
    tok = issue(bank.owner, bank.agent.public, "pay.*", ["call"], day + 30 * 86400, nbf=day - 5 * 86400,
                bud={"n": 1, "per": 86400})
    now = [day]
    bank.host.budgets.clock = lambda: now[0]
    assert bank.ask(tok, "pay.send", PAY)["op"] == "result"
    for back in (1, 86400, 3 * 86400):
        now[0] = day - back
        r = bank.ask(tok, "pay.send", PAY)
        assert r["err"]["code"] == "over_budget" and r["meta"]["again"] == day + 86400
    assert len(bank.paid) == 1


def test_a_period_budget_survives_a_restart_and_adds_up_with_the_one_above(tmp_path):
    now = [utc(2026, 12, 31, 23)]
    path = str(tmp_path / "b.json")
    root = {"h": b"r" * 32, "path": (), "exp": utc(2028, 1, 1), "nbf": 0, "bud": {"n": 3}, "apr": None}
    leaf = {"h": b"l" * 32, "path": (b"r" * 32,), "exp": utc(2028, 1, 1), "nbf": 0, "bud": {"n": 2, "per": "month"},
            "apr": None}
    b = Budgets(path=path, clock=lambda: now[0])
    b.check([root, leaf], {}, commit=True)
    b.check([root, leaf], {}, commit=True)
    b = Budgets(path=path, clock=lambda: now[0])
    with pytest.raises(GuardError) as e:
        b.check([root, leaf], {}, commit=True)
    assert e.value.meta == {"again": utc(2027, 1, 1)}
    now[0] = utc(2027, 1, 1)
    b.check([root, leaf], {}, commit=True)
    with pytest.raises(GuardError) as e:   # the owner's three calls are for the whole life of the right
        b.check([root, leaf], {}, commit=True)
    assert e.value.meta is None and b.used(b"l" * 32)[0] == 1 and b.used(b"r" * 32)[0] == 3


def test_no_promise_of_a_period_after_the_end_of_the_right():
    b = Budgets(clock=lambda: 100)
    t = {"h": b"r" * 32, "path": (), "exp": 120, "nbf": 0, "bud": {"n": 1, "per": 60}, "apr": None}
    b.check([t], {}, commit=True)
    with pytest.raises(GuardError) as e:
        b.check([t], {})
    assert e.value.meta is None


def test_a_promise_of_a_period_holds_for_every_right_in_the_chain():
    """meta.again is only given when the same call really fits then: not when something else stands in
    the way, and never for a moment at which a right of the chain has ended."""
    now = [1000]

    def right(h, exp=10 ** 6, **bud):
        return {"h": h * 32, "path": (), "exp": exp, "nbf": 0, "bud": bud or None, "apr": None}

    def again(terms, args, first=None):
        b = Budgets(clock=lambda: now[0])
        b.check(terms, first or args, commit=True)
        with pytest.raises(GuardError) as e:
            b.check(terms, args)
        return (e.value.meta or {}).get("again")
    day = right(b"d", n=1, sum={"eur": 500}, per=86400)
    assert again([day], {"eur": 5}) == 86400
    assert again([day], {"eur": 501}, first={"eur": 5}) is None       # above the maximum of any day
    assert again([day], {}, first={"eur": 5}) is None                 # the counted argument is missing
    assert again([day, right(b"x", exp=5000)], {"eur": 5}) is None    # the right below it ends first
    assert again([day, right(b"x", n=1)], {"eur": 5}) is None         # and that one is used up for good
    assert again([right(b"x", n=1), day], {"eur": 5}) is None
    assert again([day, right(b"h", n=1, per=3600)], {"eur": 5}) == 86400   # the later of the two
    r = random.Random(1)
    promised = 0
    for _ in range(400):
        now[0] = r.randrange(0, 10 ** 6)
        terms = [right(bytes([i]), exp=now[0] + r.choice([50, 5000, 10 ** 7]), n=r.randint(1, 2), sum={"eur": r.randint(1, 9)},
                       **({"per": r.choice([7, 60, 3600, "month"])} if r.random() < 0.8 else {})) for i in range(r.randint(1, 3))]
        b = Budgets(clock=lambda: now[0])
        for _ in range(6):
            args = {"eur": r.randint(0, 9)}
            try:
                b.check(terms, args, commit=True)
            except GuardError as e:
                at = (e.meta or {}).get("again")
                if at:
                    promised += 1
                    now[0] = at - 1
                    with pytest.raises(GuardError):
                        b.check(terms, args)
                    now[0] = at
                    assert all(at < t["exp"] for t in terms)
                    b.check(terms, args, commit=True)
    assert promised > 100


def test_malformed_periods_are_refused(bank):
    for bud in ({"per": 60}, {"n": 1, "per": 0}, {"n": 1, "per": -5}, {"n": 1, "per": True}, {"n": 1, "per": 60.0},
                {"n": 1, "per": 366 * 86400 + 1}, {"n": 1, "per": "week"}, {"n": 1, "per": ""}, {"n": 1, "per": None}):
        with pytest.raises(TokenError):
            bank.token(bud=bud)
    with pytest.raises(TokenError):
        bank.token(bud={"n": 1, "per": 60}, nbf=-1)
    bank.token(bud={"n": 1, "per": 366 * 86400})


def test_period_on_the_command_line():
    import volmandaat.bridge as bridge
    now = time.mktime((2026, 12, 23, 15, 30, 0, 0, 0, -1))   # a Wednesday
    per, nbf = bridge._period("day", now)
    assert per == 86400 and time.localtime(nbf)[:6] == (2026, 12, 23, 0, 0, 0)
    per, nbf = bridge._period("week", now)
    assert per == 604800 and time.localtime(nbf)[:7] == (2026, 12, 21, 0, 0, 0, 0)
    assert bridge._period("month") == ("month", None) and bridge._period("90") == (90, None)
    for bad in ("year", "-1", "1.5", ""):
        with pytest.raises(SystemExit):
            bridge._period(bad)


def test_a_senseless_number_of_signatures_is_refused_on_the_command_line(tmp_path, capsys):
    from volmandaat import bridge
    main = bridge.main
    main(["keygen", str(tmp_path / "o.json")])
    a, b = b64(Signer().public)[4:], b64(Signer().public)[4:]
    issue_ = ["issue", "--owner", str(tmp_path / "o.json"), "--holder", a, "--target", "t"]
    for n in ("0", "-2", "3"):
        with pytest.raises((SystemExit, ValueError)):
            main([*issue_, "--approver", a, "--deputy", b, "--signatures", n])
    with pytest.raises(SystemExit):
        main([*issue_, "--signatures", "0"])
    capsys.readouterr()
    main([*issue_, "--approver", a, "--deputy", b, "--signatures", "2"])
    from volmandaat.token import decode
    from volmandaat.message import b64d
    assert decode(b64d(capsys.readouterr().out.strip()))["apr"]["n"] == 2


def test_needs_approval():
    k = b"k" * 32
    assert needs_approval({"k": k}, {"amount": 1})
    free = {"k": k, "free": {"amount": [0, 500]}}
    assert not needs_approval(free, {"amount": 500})
    for args in ({"amount": 500.01}, {"amount": -1}, {}, {"amount": "1"}, {"amount": True}):
        assert needs_approval(free, args), args


def approval(bank, args, to="pay.send", by=None, aud=None, rsc=None, exp=None):
    return approve(by or bank.cfo, to, args, (aud or bank.agent).public, (rsc or bank.device).public,
                   exp or int(time.time()) + 300)


def test_four_eyes_above_a_threshold(bank):
    tok = bank.token(apr={"k": bank.cfo.public, "free": {"amount": [0, 500]}})
    assert bank.ask(tok, "pay.send", PAY)["op"] == "result"  # 400: free
    big = dict(PAY, amount=1800)
    r = bank.ask(tok, "pay.send", big)
    assert r["err"]["code"] == "approval_required" and len(bank.paid) == 1
    assert r["meta"]["apr"] == [{"k": b64(bank.cfo.public), "act": b64(act_hash("pay.send", big))}]
    ap = approval(bank, big)
    r = bank.ask(tok, "pay.send", big, ext={"apr": [b64(ap)]})
    assert r["op"] == "result" and bank.paid[-1]["amount"] == 1800
    r = bank.ask(tok, "pay.send", big, ext={"apr": [b64(ap)]})  # an approval works once
    assert r["err"]["code"] == "approval_required" and "used already" in r["err"]["msg"] and len(bank.paid) == 2
    last = [json.loads(line) for line in open(bank.audit.path)][-2]
    assert last["outcome"] == "ok" and last["approved_by"] == [b64(bank.cfo.public)]
    assert verify_audit(bank.audit.path)[0]


def test_an_approval_is_for_one_exact_call_agent_device_and_time(bank):
    tok = bank.token(apr={"k": bank.cfo.public})
    big = dict(PAY, amount=1800)
    other_device, stranger = Signer(), Signer()
    cases = {
        "another call": approval(bank, dict(big, iban="BE00000000000000")),
        "another call ": approval(bank, dict(big, amount=1800.01)),
        "another call  ": approval(bank, big, to="pay.list"),
        "another agent": approval(bank, big, aud=bank.helper),
        "another device": approval(bank, big, rsc=other_device),
        "expired": approval(bank, big, exp=int(time.time()) - 1),
        "longer than a day": approval(bank, big, exp=int(time.time()) + 90000),
    }
    for why, ap in cases.items():
        r = bank.ask(tok, "pay.send", big, ext={"apr": [b64(ap)]})
        assert r["err"]["code"] == "approval_required" and why.strip() in r["err"]["msg"], why
    r = bank.ask(tok, "pay.send", big, ext={"apr": [b64(approval(bank, big, by=stranger))]})
    assert r["err"]["code"] == "approval_required"   # signed, but not by the approver the right names
    forged = decode(approval(bank, big))
    forged["exp"] += 1
    r = bank.ask(tok, "pay.send", big, ext={"apr": [b64(encode(forged))]})
    assert r["err"]["code"] == "approval_required" and "bad signature" in r["err"]["msg"]
    assert bank.paid == []
    assert bank.ask(tok, "pay.send", big, ext={"apr": [b64(approval(bank, big))]})["op"] == "result"


def test_malformed_approvals_never_break_the_host(bank):
    tok = bank.token(apr={"k": bank.cfo.public})
    for ext in ({"apr": "b64:AAAA"}, {"apr": [b64(b"x")] * 9}, {"apr": [5]}, {"apr": ["nope"]}):
        assert bank.ask(tok, "pay.send", PAY, ext=ext)["err"]["code"] == "invalid_args", ext
    for junk in (b"", b"\xa0", encode({"k": 1}), encode([1, 2]), b"\xff" * 40, b"x" * 600):
        r = bank.ask(tok, "pay.send", PAY, ext={"apr": [b64(junk)]})
        assert r["err"]["code"] == "approval_required", junk
    # a token is not an approval and an approval is not a token: the signed bytes differ by a label
    with pytest.raises(GuardError):
        open_approval(tok)
    ap = decode(approval(bank, PAY))
    body = encode({k: v for k, v in ap.items() if k != "sig"})
    key = Ed25519PublicKey.from_public_bytes(ap["k"])
    key.verify(ap["sig"], APPROVAL_CONTEXT + body)   # signed with the label in front
    with pytest.raises(InvalidSignature):
        key.verify(ap["sig"], body)                  # and not over the bare map, as a token is


def test_every_approval_rule_in_a_chain_counts(bank):
    """The owner wants the CFO above 500; the lead agent adds its own reviewer for the helper."""
    reviewer = Signer()
    lead = bank.token(apr={"k": bank.cfo.public, "free": {"amount": [0, 500]}})
    sub = issue(bank.agent, bank.helper.public, "pay.send", ["call"], bank.exp, parent=lead,
                apr={"k": reviewer.public})
    small, big = PAY, dict(PAY, amount=900)
    r = bank.ask([lead, sub], "pay.send", small, who=bank.helper)
    assert [a["k"] for a in r["meta"]["apr"]] == [b64(reviewer.public)]
    r = bank.ask([lead, sub], "pay.send", big, who=bank.helper)
    assert [a["k"] for a in r["meta"]["apr"]] == [b64(bank.cfo.public), b64(reviewer.public)]
    one = approval(bank, big, aud=bank.helper)
    r = bank.ask([lead, sub], "pay.send", big, who=bank.helper, ext={"apr": [b64(one)]})
    assert [a["k"] for a in r["meta"]["apr"]] == [b64(reviewer.public)]   # the CFO's is there, one is missing
    two = approval(bank, big, by=reviewer, aud=bank.helper)
    r = bank.ask([lead, sub], "pay.send", big, who=bank.helper, ext={"apr": [b64(one), b64(two)]})
    assert r["op"] == "result"
    # the first try was refused, so the CFO's approval was not used up by it
    assert len(bank.host.approvals._d) == 2


def test_a_deputy_may_sign_instead(bank):
    """The owner names who may sign: the CFO, or one of the deputies while the CFO is away."""
    deputy, second, stranger = Signer(), Signer(), Signer()
    tok = bank.token(apr={"k": bank.cfo.public, "or": [deputy.public, second.public], "free": {"amount": [0, 500]}})
    big = dict(PAY, amount=1800)
    r = bank.ask(tok, "pay.send", big)
    assert r["meta"]["apr"] == [{"k": b64(bank.cfo.public), "act": b64(act_hash("pay.send", big)),
                                 "or": [b64(deputy.public), b64(second.public)]}]
    for who in (stranger, bank.agent, bank.owner):   # nobody else: not the agent, not even the owner
        r = bank.ask(tok, "pay.send", big, ext={"apr": [b64(approval(bank, big, by=who))]})
        assert r["err"]["code"] == "approval_required"
    for n, who in enumerate((second, bank.cfo, deputy), 1):
        ap = b64(approval(bank, big, by=who))
        assert bank.ask(tok, "pay.send", big, ext={"apr": [ap]})["op"] == "result" and len(bank.paid) == n
        last = [json.loads(line) for line in open(bank.audit.path)][-1]
        assert last["approved_by"] == [b64(who.public)]   # the log names who signed, not who could have
        assert bank.ask(tok, "pay.send", big, ext={"apr": [ap]})["err"]["code"] == "approval_required"


def test_a_deputy_rule_and_the_other_rules_of_a_chain(bank):
    deputy = Signer()
    lead = bank.token(apr={"k": bank.cfo.public, "or": [deputy.public]})
    helper = lambda **apr: issue(bank.agent, bank.helper.public, "pay.send", ["call"], bank.exp, parent=lead, apr=apr)  # noqa: E731
    ask = lambda sub, *by: bank.ask([lead, sub], "pay.send", PAY, who=bank.helper, ext={  # noqa: E731
        "apr": [b64(approval(bank, PAY, by=s, aud=bank.helper)) for s in by]})
    # the helper's right asks for the deputy in person: the CFO alone is not enough, the deputy alone is
    strict = helper(k=deputy.public)
    r = ask(strict, bank.cfo)
    assert [a["k"] for a in r["meta"]["apr"]] == [b64(deputy.public)] and "or" not in r["meta"]["apr"][0]
    used = len(bank.host.approvals._d)
    assert ask(strict, deputy)["op"] == "result" and len(bank.host.approvals._d) == used + 1
    # a holder that names itself as a deputy in the helper's right does not get around the owner's rule
    own = helper(k=deputy.public, **{"or": [bank.agent.public]})
    r = ask(own, bank.agent)
    assert r["err"]["code"] == "approval_required" and r["meta"]["apr"][0]["k"] == b64(bank.cfo.public)


def test_malformed_deputies_are_refused(bank):
    k = bank.cfo.public
    for bad in ([], [k] * 4, [k[:31]], k, [1], {"a": k}):
        with pytest.raises((TokenError, TypeError, ValueError)):
            tok = bank.token(apr={"k": k, "or": bad})
            verify_chain([tok], bank.owner.public, bank.agent.public, "call", "pay.send", PAY, terms=True)


def test_two_of_three_must_sign(bank):
    anna, bram, cis = Signer(), Signer(), Signer()
    tok = bank.token(apr={"k": anna.public, "or": [bram.public, cis.public], "n": 2, "free": {"amount": [0, 100]}})
    a, b, c = (approval(bank, PAY, by=who) for who in (anna, bram, cis))
    assert bank.ask(tok, "pay.send", dict(PAY, amount=100))["op"] == "result"   # below the threshold: nobody
    act = b64(act_hash("pay.send", PAY))
    r = bank.ask(tok, "pay.send", PAY)
    assert r["err"]["code"] == "approval_required"
    assert r["meta"]["apr"] == [{"k": b64(anna.public), "or": [b64(bram.public), b64(cis.public)], "n": 2, "act": act}]
    r = bank.ask(tok, "pay.send", PAY, ext={"apr": [b64(b)]})                   # one signed: who is left
    assert r["meta"]["apr"] == [{"k": b64(anna.public), "or": [b64(cis.public)], "act": act}]
    # one person twice is one person
    r = bank.ask(tok, "pay.send", PAY, ext={"apr": [b64(b), b64(approval(bank, PAY, by=bram)), b64(b)]})
    assert r["err"]["code"] == "approval_required"
    # a stranger and a signature for another amount do not count
    r = bank.ask(tok, "pay.send", PAY, ext={"apr": [b64(b), b64(approval(bank, PAY, by=bank.cfo)),
                                                    b64(approval(bank, dict(PAY, amount=401), by=cis))]})
    assert r["err"]["code"] == "approval_required" and len(bank.paid) == 1
    assert bank.host.approvals._d == {}                                         # nothing was used up by the refusals
    assert bank.ask(tok, "pay.send", PAY, ext={"apr": [b64(c), b64(b), b64(a)]})["op"] == "result"
    assert len(bank.host.approvals._d) == 2                                     # the third was not needed, so not used
    r = bank.ask(tok, "pay.send", PAY, ext={"apr": [b64(c), b64(b), b64(a)]})   # and alone it is not enough
    assert r["err"]["code"] == "approval_required" and r["meta"]["apr"] == [
        {"k": b64(bram.public), "or": [b64(cis.public)], "act": act}]
    log = [json.loads(x) for x in open(bank.audit.path, encoding="utf-8")]
    assert [e["approved_by"] for e in log if e.get("approved_by")] == [[b64(cis.public), b64(bram.public)]]


def test_every_one_of_them_must_release(bank):
    crew = [Signer() for _ in range(4)]
    tok = bank.token(apr={"k": crew[0].public, "or": [s.public for s in crew[1:]], "n": 4})
    signed = [b64(approval(bank, PAY, by=s)) for s in crew]
    for i in range(4):
        assert bank.ask(tok, "pay.send", PAY, ext={"apr": signed[:i] + signed[i + 1:]})["err"]["code"] == "approval_required"
    assert bank.ask(tok, "pay.send", PAY, ext={"apr": signed})["op"] == "result"


def test_a_rule_for_two_people_and_the_other_rules_of_a_chain(bank):
    anna, bram, cis = Signer(), Signer(), Signer()
    two = {"k": anna.public, "or": [bram.public, cis.public], "n": 2}
    root = bank.token(apr=two)
    # a holder cannot replace the rule by a lighter one for its helper
    leaf = issue(bank.agent, bank.helper.public, "pay.*", ["call"], bank.exp, parent=root, apr={"k": anna.public})
    by = lambda *who: {"apr": [b64(approval(bank, PAY, by=w, aud=bank.helper)) for w in who]}  # noqa: E731
    ask = lambda ext: bank.ask([root, leaf], "pay.send", PAY, who=bank.helper, ext=ext)  # noqa: E731
    assert ask(by(anna))["err"]["code"] == "approval_required"
    r = ask(by(bram, cis))                            # enough for the owner's rule, and the helper's own waits for anna
    assert [e["k"] for e in r["meta"]["apr"]] == [b64(anna.public)] and "n" not in r["meta"]["apr"][0]
    assert ask(by(bram, anna))["op"] == "result"      # two signatures meet both rules
    # one signature above, two people below: the rule above does not cover the one below
    one = bank.token(apr={"k": anna.public})
    stricter = issue(bank.agent, bank.helper.public, "pay.*", ["call"], bank.exp, parent=one, apr=two)
    r = bank.ask([one, stricter], "pay.send", PAY, who=bank.helper, ext=by(anna))
    assert r["err"]["code"] == "approval_required" and r["meta"]["apr"][0]["k"] == b64(bram.public)
    assert bank.ask([one, stricter], "pay.send", PAY, who=bank.helper, ext=by(anna, cis))["op"] == "result"


def test_malformed_numbers_of_signatures_are_refused(bank):
    a, b = Signer().public, Signer().public
    for apr in ({"k": a, "n": 1}, {"k": a, "n": 2}, {"k": a, "or": [b], "n": 0}, {"k": a, "or": [b], "n": 1},
                {"k": a, "or": [b], "n": 3}, {"k": a, "or": [b], "n": 2.0}, {"k": a, "or": [b], "n": True},
                {"k": a, "or": [a], "n": 2}, {"k": a, "or": [b, b], "n": 3}, {"k": a, "or": [b], "n": "2"}):
        with pytest.raises(TokenError):
            bank.token(apr=apr)
    bank.token(apr={"k": a, "or": [b], "n": 2})


def test_sentence_form_counts_the_people_who_must_sign(bank):
    a, b, c = (Signer().public for _ in range(3))
    r = bank.ask(bank.token(apr={"k": a, "or": [b, c], "n": 2}), "pay.send", PAY)
    assert "still needs the signed approval of 2 person(s)" in explain(r)
    for junk in (99, "x", None, -1):
        r["meta"]["apr"][0]["n"] = junk
        assert "of 1 person(s)" in explain(r)


def test_dry_run_says_which_approval_to_ask_for_and_uses_nothing(bank):
    tok = bank.token(apr={"k": bank.cfo.public, "free": {"amount": [0, 500]}})
    big = dict(PAY, amount=900)
    r = bank.ask(tok, "pay.send", big, meta={"dry": True})
    assert r["res"] == {"dry": True, "ok": True,
                        "approval": [{"k": b64(bank.cfo.public), "act": b64(act_hash("pay.send", big))}]}
    ap = approval(bank, big)
    assert bank.ask(tok, "pay.send", big, meta={"dry": True}, ext={"apr": [b64(ap)]})["res"] == {"dry": True,
                                                                                                "ok": True}
    assert bank.ask(tok, "pay.send", big, ext={"apr": [b64(ap)]})["op"] == "result"  # still unused
    plan = {"steps": [{"to": "pay.send", "args": PAY}, {"to": "pay.send", "args": big}]}
    r = bank.ask(tok, "axl.plan", plan, meta={"dry": True})
    assert "approval" not in r["res"]["steps"][0] and r["res"]["steps"][1]["approval"][0]["k"] == b64(bank.cfo.public)


def test_approval_inside_a_plan_and_with_an_exactly_once_key(bank):
    tok = bank.token(apr={"k": bank.cfo.public, "free": {"amount": [0, 500]}})
    big = dict(PAY, amount=900)
    plan = {"steps": [{"to": "pay.send", "args": PAY}, {"to": "pay.send", "args": big}]}
    r = bank.ask(tok, "axl.plan", plan, meta={"idem": "run-7"})
    assert r["err"]["code"] == "approval_required" and r["meta"]["apr"][0]["act"] == b64(act_hash("pay.send", big))
    assert len(bank.paid) == 1
    # a tool had started, so the key keeps that answer: the run is not repeated by accident
    r = bank.ask(tok, "axl.plan", plan, meta={"idem": "run-7"}, ext={"apr": [b64(approval(bank, big))]})
    assert r["err"]["code"] == "approval_required" and r["meta"]["replayed"] is True and len(bank.paid) == 1
    # a single call that was refused before anything ran keeps its key free
    r = bank.ask(tok, "pay.send", big, meta={"idem": "p-9"})
    assert r["err"]["code"] == "approval_required"
    r = bank.ask(tok, "pay.send", big, meta={"idem": "p-9"}, ext={"apr": [b64(approval(bank, big))]})
    assert r["op"] == "result" and len(bank.paid) == 2
    r = bank.ask(tok, "pay.send", big, meta={"idem": "p-9"})   # the retry needs no second approval
    assert r["meta"]["replayed"] is True and len(bank.paid) == 2


def test_approval_and_budget_are_used_together_or_not_at_all(bank):
    tok = bank.token(apr={"k": bank.cfo.public}, bud={"n": 1})
    ap = approval(bank, PAY)
    assert bank.ask(tok, "pay.send", PAY, ext={"apr": [b64(ap)]})["op"] == "result"
    ap2 = approval(bank, PAY)
    r = bank.ask(tok, "pay.send", PAY, ext={"apr": [b64(ap2)]})
    assert r["err"]["code"] == "over_budget"
    assert len(bank.host.approvals._d) == 1   # the second approval was not used up by the refusal
    bank.host.approvals.size = 1
    other = bank.token(apr={"k": bank.cfo.public}, bud={"n": 5})
    r = bank.ask(other, "pay.send", PAY, ext={"apr": [b64(ap2)]})
    assert r["err"]["code"] == "unavailable" and bank.host.budgets.used(token_hash(other))[0] == 0


def test_used_approvals_survive_a_restart(tmp_path):
    bank = Bank(tmp_path, state=str(tmp_path / "state"))
    tok = bank.token(apr={"k": bank.cfo.public})
    ap = approval(bank, PAY)
    assert bank.ask(tok, "pay.send", PAY, ext={"apr": [b64(ap)]})["op"] == "result"
    again = ToolHost(bank.device, bank.owner.public, state=str(tmp_path / "state"))
    again.add_tool("pay.send", "Send a payment.", "{iban: text<5..34>, amount: num<0..>}", lambda a: {"paid": 1})
    r = again.handle(FakeConn(bank.agent.public), call("pay.send", PAY, chain(tok), ext={"apr": [b64(ap)]}))
    assert r["err"]["code"] == "approval_required"


def test_used_approvals_are_forgotten_when_they_expire(monkeypatch):
    now = [1000.0]
    used, cfo = UsedApprovals(clock=lambda: now[0]), Signer()
    ap = approve(cfo, "t", {}, b"a" * 32, b"d" * 32, 1300)
    want = [((cfo.public,), 1, (b"t" * 32,))]
    used.use(used.find(want, [ap], act_hash("t", {}), b"a" * 32, b"d" * 32))
    assert len(used._d) == 1
    now[0] = 1300.0
    with pytest.raises(GuardError):
        used.find(want, [ap], act_hash("t", {}), b"a" * 32, b"d" * 32)
    an_hour_later(monkeypatch)
    with pytest.raises(GuardError):
        used.find(want, [ap], act_hash("t", {}), b"a" * 32, b"d" * 32)
    assert used._d == {}


# ---- withdrawals ----------------------------------------------------------------------------

def send_revoke(bank, record, tokens, who=None):
    return bank.host.handle(FakeConn((who or Signer()).public),
                            call("axl.revoke", revoke_args(record, tokens)))


def test_the_owner_withdraws_a_right_and_everything_below_it_stops(bank):
    lead = bank.token()
    sub = issue(bank.agent, bank.helper.public, "pay.send", ["call"], bank.exp, parent=lead)
    assert bank.ask([lead, sub], "pay.send", PAY, who=bank.helper)["op"] == "result"
    r = send_revoke(bank, revoke(bank.owner, lead), [lead])   # delivered by a stranger: it proves itself
    assert r["res"] == {"revoked": b64(token_hash(lead)), "stored": True}
    r = bank.ask(lead, "pay.send", PAY)
    assert r["err"]["code"] == "revoked" and "was withdrawn" in r["err"]["msg"]
    r = bank.ask([lead, sub], "pay.send", PAY, who=bank.helper)
    assert r["err"]["code"] == "revoked" and "delegated from" in r["err"]["msg"]
    assert len(bank.paid) == 1
    assert bank.ask(bank.token(), "pay.send", PAY)["op"] == "result"   # a new right works
    assert send_revoke(bank, revoke(bank.owner, lead), [lead])["res"]["stored"] is False  # already known


def test_who_may_withdraw(bank):
    lead = bank.token()
    sub = issue(bank.agent, bank.helper.public, "pay.send", ["call"], bank.exp, parent=lead)
    deep = issue(bank.helper, bank.cfo.public, "pay.send", ["call"], bank.exp, parent=sub)
    stranger = Signer()
    # a stranger, and someone lower in the chain, cannot withdraw
    for signer, tokens in ((stranger, [lead, sub]), (bank.cfo, [lead, sub]), (bank.helper, [lead])):
        r = send_revoke(bank, revoke(signer, tokens[-1]), tokens)
        assert r["err"]["code"] == "denied", signer
    assert bank.ask([lead, sub], "pay.send", PAY, who=bank.helper)["op"] == "result"
    # the issuer of the token, an issuer above it, and the holder itself can
    assert send_revoke(bank, revoke(bank.helper, deep), [lead, sub, deep])["res"]["stored"] is True  # issuer
    deep2 = issue(bank.helper, bank.cfo.public, "pay.send", ["call"], bank.exp, parent=sub)
    assert send_revoke(bank, revoke(bank.cfo, deep2), [lead, sub, deep2])["res"]["stored"] is True   # holder
    assert bank.ask([lead, sub, deep2], "pay.send", PAY, who=bank.cfo)["err"]["code"] == "revoked"
    assert send_revoke(bank, revoke(bank.owner, sub), [lead, sub])["res"]["stored"] is True          # root
    assert bank.ask([lead, sub], "pay.send", PAY, who=bank.helper)["err"]["code"] == "revoked"
    assert bank.ask(lead, "pay.send", PAY)["op"] == "result"   # the right above is untouched


def test_a_withdrawal_must_prove_itself(bank):
    lead = bank.token()
    sub = issue(bank.agent, bank.helper.public, "pay.send", ["call"], bank.exp, parent=lead)
    rec = revoke(bank.agent, sub)
    other_owner = Signer()
    foreign = issue(other_owner, bank.agent.public, "pay.*", ["call"], bank.exp)
    bad = decode(rec)
    bad["rev"] = token_hash(lead)
    cases = [
        (rec, [sub]),                                  # chain does not start at the device's root
        (rec, [lead]),                                 # chain does not end in the withdrawn token
        (rec, [sub, lead]),                            # wrong order
        (revoke(other_owner, foreign), [foreign]),     # a right of another owner
        (encode(bad), [lead]),                         # record changed after signing
        (lead, [lead]),                                # a token is not a withdrawal
    ]
    for record, tokens in cases:
        assert send_revoke(bank, record, tokens)["err"]["code"] == "denied"
    for args in ({}, {"rec": b64(rec)}, {"rec": b64(rec), "chain": []}, {"rec": "x", "chain": [b64(lead)]},
                 {"rec": b64(rec), "chain": [b64(lead)] * 9}, {"rec": b64(rec), "chain": [b64(lead)], "x": 1}):
        r = bank.host.handle(FakeConn(Signer().public), call("axl.revoke", args))
        assert r["err"]["code"] == "invalid_args", args
    assert len(bank.host.revoked) == 0
    assert bank.ask([lead, sub], "pay.send", PAY, who=bank.helper)["op"] == "result"
    assert verify_audit(bank.audit.path)[0]


def test_a_withdrawal_is_not_reachable_through_a_plan_or_a_capability(bank):
    wide = issue(bank.owner, bank.agent.public, "*", ["call"], bank.exp)
    rec = revoke_args(revoke(bank.owner, wide), [wide])
    r = bank.ask(wide, "axl.plan", {"steps": [{"to": "axl.revoke", "args": rec}]})
    assert r["err"]["code"] == "not_found" and len(bank.host.revoked) == 0


def test_a_withdrawn_right_stops_a_stored_answer_and_a_remembered_chain(bank):
    tok = bank.token()
    conn = FakeConn(bank.agent.public)
    assert bank.host.handle(conn, call("pay.send", PAY, chain(tok), meta={"idem": "k1"}))["op"] == "result"
    by_hash = {"h": b64(token_hash(tok))}
    assert bank.host.handle(conn, call("pay.list", {}, by_hash))["op"] == "result"
    send_revoke(bank, revoke(bank.owner, tok), [tok])
    assert bank.host.handle(conn, call("pay.list", {}, by_hash))["err"]["code"] == "revoked"
    assert bank.host.handle(conn, call("pay.send", PAY, chain(tok), meta={"idem": "k1"}))["err"]["code"] == "revoked"
    r = bank.host.handle(conn, {"v": 1, "op": "discover", "id": 3, "cap": chain(tok)})
    assert r["op"] == "error"   # and it shows no tools any more


def test_withdrawals_survive_a_restart_and_end_with_the_token(tmp_path, monkeypatch):
    bank = Bank(tmp_path, state=str(tmp_path / "state"))
    tok = bank.token()
    send_revoke(bank, revoke(bank.owner, tok), [tok])
    again = ToolHost(bank.device, bank.owner.public, state=str(tmp_path / "state"))
    again.add_tool("pay.list", "List.", "{}", lambda a: {})
    assert again.handle(FakeConn(bank.agent.public), call("pay.list", {}, chain(tok)))["err"]["code"] == "revoked"
    now = [time.time()]
    rv = Revocations(clock=lambda: now[0])
    rv.add(revoke(bank.owner, tok), [tok], bank.owner.public)
    assert len(rv) == 1
    now[0] = bank.exp
    assert len(rv) == 0  # it takes up no room any more
    an_hour_later(monkeypatch)
    assert len(rv) == 0 and rv.hit([tok]) is None
    old = issue(bank.owner, bank.agent.public, "pay.*", ["call"], int(time.time()) - 5)
    assert Revocations().add(revoke(bank.owner, old), [old], bank.owner.public)["stored"] is False


def test_a_record_never_outlives_the_right_above_it(bank):
    """A holder cannot park records for ever by giving its own sub-right a far expiry: such a
    chain could never be used, so it proves nothing and takes no room."""
    lead = bank.token()
    far = issue(bank.agent, bank.helper.public, "pay.send", ["call"], 2 ** 40, parent=lead)
    rv = Revocations()
    with pytest.raises(GuardError, match="outlives parent"):
        rv.add(revoke(bank.agent, far), [lead, far], bank.owner.public)
    assert len(rv) == 0


def test_a_right_for_another_device_takes_no_room(bank):
    other = Signer()
    tok = issue(bank.owner, bank.agent.public, "pay.*", ["call"], bank.exp, rsc=other.public)
    assert send_revoke(bank, revoke(bank.owner, tok), [tok])["res"]["stored"] is False
    assert len(bank.host.revoked) == 0


def test_a_full_list_never_lets_a_withdrawn_right_live(bank):
    """Room is bounded beneath every token. One withdrawal too many withdraws that token."""
    bank.host.revoked.shares = (2,)
    lead = bank.token()
    subs = [issue(bank.agent, bank.helper.public, "pay.send", ["call"], bank.exp, parent=lead) for _ in range(4)]
    for s in subs[:2]:
        assert "collapsed" not in send_revoke(bank, revoke(bank.agent, s), [lead, s])["res"]
    r = send_revoke(bank, revoke(bank.agent, subs[2]), [lead, subs[2]])
    assert r["res"]["collapsed"] == b64(token_hash(lead)) and len(bank.host.revoked) == 1
    for s in subs:   # all of them are dead, also the one nobody withdrew
        assert bank.ask([lead, s], "pay.send", PAY, who=bank.helper)["err"]["code"] == "revoked"
    assert bank.ask(lead, "pay.send", PAY)["err"]["code"] == "revoked"   # the price: the signer's own right
    assert send_revoke(bank, revoke(bank.agent, subs[3]), [lead, subs[3]])["res"]["stored"] is False
    # the owner's own records are not charged to anyone; when they fill the list, it says so loudly
    bank.host.revoked.size = 3
    a, b, c = bank.token(), bank.token(), bank.token()
    assert send_revoke(bank, revoke(bank.owner, a), [a])["res"]["stored"] is True
    assert send_revoke(bank, revoke(bank.owner, b), [b])["res"]["stored"] is True
    r = send_revoke(bank, revoke(bank.owner, c), [c])
    assert r["err"]["code"] == "unavailable" and "NOT withdrawn" in r["err"]["msg"]
    assert bank.ask(a, "pay.send", PAY)["err"]["code"] == "revoked"   # nothing was dropped to make room


def test_a_holder_with_no_records_cannot_make_room_in_a_full_list(bank):
    bank.host.revoked.size = 1
    a = bank.token()
    send_revoke(bank, revoke(bank.owner, a), [a])
    lead = bank.token()
    sub = issue(bank.agent, bank.helper.public, "pay.send", ["call"], bank.exp, parent=lead)
    r = send_revoke(bank, revoke(bank.agent, sub), [lead, sub])
    assert r["err"]["code"] == "unavailable"
    assert bank.ask(a, "pay.send", PAY)["err"]["code"] == "revoked"


# ---- receipts -------------------------------------------------------------------------------

def test_a_receipt_proves_call_result_caller_and_device(bank):
    tok = bank.token()
    r = bank.ask(tok, "pay.send", PAY, meta={"rcpt": True})
    raw = m.b64d(r["meta"]["rcpt"][4:])
    got = verify_receipt(raw, bank.device.public, "pay.send", PAY, r["res"], bank.agent.public)
    assert abs(got["t"] - time.time()) < 5 and got["log"] == bank.audit.head
    for kw in ({"to": "pay.send", "args": dict(PAY, amount=4000)}, {"res": {"paid": 4000, "nr": 1}},
               {"caller": bank.helper.public}):
        with pytest.raises(GuardError):
            verify_receipt(raw, bank.device.public, **kw)
    with pytest.raises(GuardError):
        verify_receipt(raw, bank.owner.public)       # another device's key
    bent = decode(raw)
    bent["t"] += 60
    with pytest.raises(GuardError):
        verify_receipt(encode(bent), bank.device.public)
    with pytest.raises(GuardError):
        verify_receipt(tok, bank.device.public)       # a token is not a receipt
    # the log hash in the receipt is an entry of the device's log
    assert got["log"].hex() in [json.loads(line)["h"] for line in open(bank.audit.path)]


def test_no_receipt_without_asking_for_an_error_or_for_a_dry_run(bank):
    tok = bank.token()
    assert "meta" not in bank.ask(tok, "pay.send", PAY)
    assert "rcpt" not in bank.ask(tok, "pay.send", dict(PAY, iban="XX000"), meta={"rcpt": True}).get("meta", {})
    assert "meta" not in bank.ask(tok, "pay.send", PAY, meta={"rcpt": True, "dry": True})
    assert bank.ask(tok, "pay.send", PAY, meta={"rcpt": "yes"})["err"]["code"] == "invalid_args"
    assert len(bank.paid) == 1


def test_a_retry_gets_the_same_receipt_byte_for_byte(bank):
    tok = bank.token()
    first = bank.ask(tok, "pay.send", PAY, meta={"rcpt": True, "idem": "p1"})
    again = bank.ask(tok, "pay.send", PAY, meta={"rcpt": True, "idem": "p1"})
    assert again["meta"] == {"rcpt": first["meta"]["rcpt"], "replayed": True} and len(bank.paid) == 1
    # asked for only on the retry: it is still the one receipt of that run, whoever asks how often
    quiet = bank.ask(tok, "pay.send", PAY, meta={"idem": "p2"})
    assert "meta" not in quiet
    time.sleep(1.1)
    late = bank.ask(tok, "pay.send", PAY, meta={"idem": "p2", "rcpt": True, "pick": ["nr"]})
    later = bank.ask(tok, "pay.send", PAY, meta={"idem": "p2", "rcpt": True})
    assert late["res"] == {"nr": 2} and late["meta"]["rcpt"] == later["meta"]["rcpt"]
    assert "rcpt" not in bank.ask(tok, "pay.send", PAY, meta={"idem": "p2"})["meta"]
    # it covers the whole result, also when only part of it was asked for
    verify_receipt(m.b64d(late["meta"]["rcpt"][4:]), bank.device.public, "pay.send", PAY, {"paid": 400, "nr": 2})


def test_two_runs_of_the_same_call_have_different_receipts(bank):
    host = ToolHost(bank.device, bank.owner.public)          # no log, the same second
    host.add_tool("pay.list", "List.", "{}", lambda a: {"count": 0})
    conn, tok = FakeConn(bank.agent.public), bank.token()
    a, b = (host.handle(conn, call("pay.list", {}, chain(tok), meta={"rcpt": True}))["meta"]["rcpt"] for _ in "ab")
    assert a != b
    with pytest.raises(TypeError):
        verify_receipt(m.b64d(a[4:]), bank.device.public, args={})   # to and args go together


def test_a_receipt_for_a_whole_plan(bank):
    tok = bank.token()
    plan = {"steps": [{"to": "pay.send", "args": PAY, "as": "p"}], "return": {"nr": "@p.nr"}}
    r = bank.ask(tok, "axl.plan", plan, meta={"rcpt": True})
    verify_receipt(m.b64d(r["meta"]["rcpt"][4:]), bank.device.public, "axl.plan", plan, {"nr": 1}, bank.agent.public)


def test_receipt_without_a_log(bank):
    raw = make_receipt(bank.device, bank.agent.public, "t", {"a": 1}, {"ok": True}, now=5)
    got = verify_receipt(raw, bank.device.public, "t", {"a": 1}, {"ok": True})
    assert len(got.pop("nce")) == 12 and got == {
        "by": bank.device.public, "for": bank.agent.public, "act": act_hash("t", {"a": 1}),
        "res": verify_receipt(raw, bank.device.public)["res"], "t": 5}
    for junk in (b"", b"\xa0", b"\xff" * 80, encode({"by": 1}), b"x" * 600):
        with pytest.raises(GuardError):
            verify_receipt(junk, bank.device.public)


def test_a_tool_can_keep_the_receipt_of_its_own_run(bank):
    """add_tool(seal=True): the receipt the tool stored is the one the caller gets, and the only one."""
    kept = []

    def register(a, caller, seal):
        res = {"nr": len(kept) + 1, "sum": a["sum"]}
        kept.append((caller, seal(res)))
        return {"ignored": "the sealed result is what is sent"}

    bank.host.add_tool("pay.note", "Note a sum.", "{sum: int<0..>}", register, seal=True)
    tok = bank.token()
    r = bank.ask(tok, "pay.note", {"sum": 5}, meta={"rcpt": True})
    raw = m.b64d(r["meta"]["rcpt"][4:])
    assert r["res"] == {"nr": 1, "sum": 5} and kept == [(bank.agent.public, raw)]
    got = verify_receipt(raw, bank.device.public, "pay.note", {"sum": 5}, r["res"], bank.agent.public)
    assert "log" not in got and abs(got["t"] - time.time()) < 5      # this call's log entry does not exist yet
    # the same statement as an ordinary receipt: same fields, same length without the log
    plain = m.b64d(bank.ask(tok, "pay.send", PAY, meta={"rcpt": True})["meta"]["rcpt"][4:])
    assert set(decode(raw)) == set(decode(plain)) - {"log"}
    # not asked for: signed and kept all the same, and not sent
    quiet = bank.ask(tok, "pay.note", {"sum": 6})
    assert "meta" not in quiet and len(kept) == 2 and verify_receipt(kept[1][1], bank.device.public, res=quiet["res"])
    # with an exactly-once key a retry brings the kept receipt and runs nothing
    first = bank.ask(tok, "pay.note", {"sum": 7}, meta={"rcpt": True, "idem": "n7"})
    again = bank.ask(tok, "pay.note", {"sum": 7}, meta={"rcpt": True, "idem": "n7"})
    assert m.b64d(first["meta"]["rcpt"][4:]) == kept[2][1] and again["meta"]["rcpt"] == first["meta"]["rcpt"]
    assert len(kept) == 3 and "rcpt" not in bank.ask(tok, "pay.note", {"sum": 7}, meta={"idem": "n7"})["meta"]
    # a dry run reaches no handler; a plan step is sealed for the step's own call
    assert bank.ask(tok, "pay.note", {"sum": 8}, meta={"dry": True, "rcpt": True})["res"]["dry"] and len(kept) == 3
    plan = {"steps": [{"to": "pay.note", "args": {"sum": 9}, "as": "n"}], "return": {"nr": "@n.nr"}}
    whole = bank.ask(tok, "axl.plan", plan, meta={"rcpt": True})
    verify_receipt(kept[3][1], bank.device.public, "pay.note", {"sum": 9}, {"nr": 4, "sum": 9})
    verify_receipt(m.b64d(whole["meta"]["rcpt"][4:]), bank.device.public, "axl.plan", plan, {"nr": 4})


def test_a_sealed_tool_signs_once_and_only_for_a_caller_with_a_key(bank):
    seen = []

    def twice(a, caller, seal):
        seal({"n": 1})
        try:
            seal({"n": 2})
        except RuntimeError as e:
            seen.append(str(e))
        return None

    bank.host.add_tool("pay.twice", "Seal twice.", "{}", twice, seal=True)
    bank.host.add_tool("pay.none", "Seal nothing.", "{}", lambda a, caller, seal: {"plain": True}, seal=True)
    tok = bank.token()
    assert bank.ask(tok, "pay.twice", {}, meta={"rcpt": True})["res"] == {"n": 1} and seen == ["one run, one receipt"]
    # a handler that seals nothing answers like any tool, with the host's own receipt when asked
    r = bank.ask(tok, "pay.none", {}, meta={"rcpt": True})
    assert "log" in verify_receipt(m.b64d(r["meta"]["rcpt"][4:]), bank.device.public, "pay.none", {}, {"plain": True})
    # no key, no signature: the tool is told, the caller gets tool_error
    nobody = bank.host.handle(FakeConn(None), call("pay.twice", {}, chain(tok)))
    assert nobody["op"] == "error"


# ---- command line ---------------------------------------------------------------------------

def test_command_line_issue_revoke_and_receipt(tmp_path, capsys, bank):
    from volmandaat.bridge import main
    key = tmp_path / "owner.key"
    main(["keygen", str(key)])
    capsys.readouterr()
    main(["issue", "--owner", str(key), "--holder", m.b64e(bank.agent.public), "--target", "pay.*",
          "--max-calls", "3", "--max-sum", "amount=2000", "--approver", m.b64e(bank.cfo.public),
          "--free", "amount=0:500"])
    tok = m.b64d(capsys.readouterr().out.strip())
    body = decode(tok)
    assert body["bud"] == {"n": 3, "sum": {"amount": 2000}}
    assert body["apr"] == {"k": bank.cfo.public, "free": {"amount": [0, 500]}}
    main(["revoke", "--key", str(key), "--token", m.b64e(tok)])
    rec = m.b64d(capsys.readouterr().out.strip())
    assert Revocations().add(rec, [tok], body["iss"])["stored"] is True
    r = bank.ask(bank.token(), "pay.send", PAY, meta={"rcpt": True})
    main(["receipt-verify", "--device", m.b64e(bank.device.public), "--receipt", r["meta"]["rcpt"][4:]])
    assert capsys.readouterr().out.startswith("OK: signed by this device at ")
    with pytest.raises(SystemExit) as e:
        main(["receipt-verify", "--device", m.b64e(bank.owner.public), "--receipt", r["meta"]["rcpt"][4:]])
    assert "NOT VALID" in str(e.value)


def test_sentence_form_of_the_new_parts(bank):
    from volmandaat.explain import explain
    tok = bank.token(apr={"k": bank.cfo.public})
    refused = bank.ask(tok, "pay.send", PAY)
    assert explain(refused) == ("Refused or failed (approval_required): this call needs a signed approval "
                                "(still needs the signed approval of 1 person(s)) (#1).")
    assert "ondertekende goedkeuring van 1" in explain(refused, "nl")
    msg = call("pay.send", PAY, chain(tok), meta={"rcpt": True}, ext={"apr": [b64(approval(bank, PAY))]})
    assert explain(msg) == ("Call pay.send with iban = BE68539007547034, amount = 400 "
                            "(with a signed receipt; with 1 signed approval(s)) (#1).")
    assert explain(msg, "fr").endswith("(avec un reçu signé; avec 1 approbation(s) signée(s)) (#1).")
    done = bank.host.handle(FakeConn(bank.agent.public), msg)
    assert explain(done, "nl") == "Resultaat paid = 400, nr = 1 (met ondertekend ontvangstbewijs) (#1)."
    rv = call("axl.revoke", revoke_args(revoke(bank.owner, tok), [tok]))
    assert explain(rv) == "Withdraw a right, for good (#1)." and explain(rv, "nl") == "Trek een recht in, voorgoed (#1)."



# ---- findings of the review of 2026-12-20 ---------------------------------------------------

def test_throw_away_holders_cannot_fill_the_withdrawal_list(bank):
    """A holder delegates to throw-away keys that each withdraw their own token. Those records are
    still beneath the holder's token: when its room is used up, its own token goes, nobody else's."""
    bank.host.revoked.shares = (8, 4, 2)
    lead = issue(bank.owner, bank.agent.public, "pay.list", ["call"], bank.exp)      # the attacker's only right
    last = None
    for _ in range(40):
        sock = Signer()
        sub = issue(bank.agent, sock.public, "pay.list", ["call"], bank.exp, parent=lead)
        last = send_revoke(bank, revoke(sock, sub), [lead, sub])
        assert last["op"] == "result"
    assert len(bank.host.revoked) == 1 and bank.ask(lead, "pay.list", {})["err"]["code"] == "revoked"
    victim = issue(bank.owner, bank.cfo.public, "pay.*", ["call"], bank.exp)
    assert send_revoke(bank, revoke(bank.owner, victim), [victim])["res"]["stored"] is True   # the owner still can


def test_a_deep_holder_only_loses_its_own_branch(bank):
    bank.host.revoked.shares = (8, 2, 2)
    lead = bank.token()
    good = issue(bank.agent, bank.cfo.public, "pay.send", ["call"], bank.exp, parent=lead)
    bad = issue(bank.agent, bank.helper.public, "pay.send", ["call"], bank.exp, parent=lead)
    for _ in range(3):
        sock = Signer()
        deep = issue(bank.helper, sock.public, "pay.send", ["call"], bank.exp, parent=bad)
        r = send_revoke(bank, revoke(sock, deep), [lead, bad, deep])
    assert r["res"]["collapsed"] == b64(token_hash(bad))
    assert bank.ask([lead, bad], "pay.send", PAY, who=bank.helper)["err"]["code"] == "revoked"
    assert bank.ask([lead, good], "pay.send", PAY, who=bank.cfo)["op"] == "result"     # the sibling is untouched
    assert bank.ask(lead, "pay.send", PAY)["op"] == "result"                            # and so is the right above


def test_an_honest_issuer_is_never_collapsed_by_someone_elses_records(bank):
    """Other principals fill the room that is not reserved. A withdrawal that does not fit is refused
    loudly; it is not turned into the withdrawal of a token whose own room was not used up."""
    bank.host.revoked.size, bank.host.revoked.reserve = 8, 2
    lead = bank.token()
    mine = [issue(bank.agent, bank.helper.public, "pay.send", ["call"], bank.exp, parent=lead) for _ in range(2)]
    assert send_revoke(bank, revoke(bank.agent, mine[0]), [lead, mine[0]])["res"]["stored"] is True
    for _ in range(5):
        other = Signer()
        t = issue(bank.owner, other.public, "pay.list", ["call"], bank.exp)
        assert send_revoke(bank, revoke(other, t), [t])["res"]["stored"] is True
    r = send_revoke(bank, revoke(bank.agent, mine[1]), [lead, mine[1]])
    assert r["err"]["code"] == "unavailable" and "collapsed" not in r
    assert bank.ask(lead, "pay.send", PAY)["op"] == "result"
    stolen = bank.token()
    assert send_revoke(bank, revoke(bank.owner, stolen), [stolen])["res"]["stored"] is True   # reserved room


def test_a_chain_that_could_never_be_used_takes_no_room(bank):
    lead = issue(bank.owner, bank.agent.public, "pay.list", ["call"], bank.exp)
    wide = issue(bank.agent, bank.helper.public, "pay.*", ["call"], bank.exp, parent=lead)   # widens the target
    r = send_revoke(bank, revoke(bank.helper, wide), [lead, wide])
    assert r["err"]["code"] == "denied" and len(bank.host.revoked) == 0


def test_delegated_budgets_cannot_fill_the_table_for_others(bank):
    bank.host.budgets.shares = (6, 3)
    lead = bank.token()                                       # the attacker: pay.*, no budget of its own
    codes = []
    for _ in range(10):
        sub = issue(bank.agent, bank.agent.public, "pay.list", ["call"], bank.exp, parent=lead, bud={"n": 1})
        codes.append(code_of(bank.ask([lead, sub], "pay.list", {})))
    assert codes == [None] * 6 + ["unavailable"] * 4 and len(bank.host.budgets._d) == 6
    other = issue(bank.owner, bank.cfo.public, "pay.*", ["call"], bank.exp, bud={"sum": {"amount": 2000}})
    assert bank.ask(other, "pay.send", PAY, who=bank.cfo)["op"] == "result"
    deep = issue(bank.owner, bank.helper.public, "pay.*", ["call"], bank.exp)
    mid = issue(bank.helper, bank.helper.public, "pay.*", ["call"], bank.exp, parent=deep)
    for _ in range(5):                                        # beneath a delegated token the room is smaller
        low = issue(bank.helper, bank.helper.public, "pay.list", ["call"], bank.exp, parent=mid, bud={"n": 1})
        codes.append(code_of(bank.ask([deep, mid, low], "pay.list", {}, who=bank.helper)))
    assert codes[-5:] == [None] * 3 + ["unavailable"] * 2


def code_of(r):
    return r["err"]["code"] if r["op"] == "error" else None


def test_self_made_approval_rules_cannot_fill_the_table_for_others(bank):
    bank.host.approvals.shares = (5, 5)
    lead, me = bank.token(), bank.agent
    codes = []
    for _ in range(8):
        sub = issue(me, me.public, "pay.list", ["call"], bank.exp, parent=lead, apr={"k": me.public})
        ap = approve(me, "pay.list", {}, me.public, bank.device.public, int(time.time()) + 80000)
        codes.append(code_of(bank.ask([lead, sub], "pay.list", {}, ext={"apr": [b64(ap)]})))
    assert codes == [None] * 5 + ["unavailable"] * 3
    honest = issue(bank.owner, bank.helper.public, "pay.*", ["call"], bank.exp, apr={"k": bank.cfo.public})
    ap = approval(bank, PAY, aud=bank.helper)
    assert bank.ask(honest, "pay.send", PAY, who=bank.helper, ext={"apr": [b64(ap)]})["op"] == "result"


def test_a_change_that_cannot_be_saved_is_undone_and_refused(tmp_path):
    state = tmp_path / "state"
    bank = Bank(tmp_path, state=str(state))
    tok = bank.token(bud={"n": 3}, apr={"k": bank.cfo.public})
    import os
    for name in ("revoked.json", "budgets.json", "approvals.json"):
        os.mkdir(state / f"{name}.{os.getpid()}.tmp")         # the temporary file cannot be written
    victim = bank.token()
    r = send_revoke(bank, revoke(bank.owner, victim), [victim])
    assert r["err"]["code"] == "unavailable" and len(bank.host.revoked) == 0
    assert bank.ask(victim, "pay.send", PAY)["op"] == "result"          # and it says so: NOT withdrawn
    r = send_revoke(bank, revoke(bank.owner, victim), [victim])          # a retry is not "already known"
    assert r["err"]["code"] == "unavailable"
    ap = approval(bank, PAY)
    r = bank.ask(tok, "pay.send", PAY, ext={"apr": [b64(ap)]})
    assert r["err"]["code"] == "unavailable" and len(bank.paid) == 1
    assert bank.host.budgets.used(token_hash(tok)) == (0, {}) and bank.host.approvals._d == {}
    for name in ("revoked.json", "budgets.json", "approvals.json"):
        os.rmdir(state / f"{name}.{os.getpid()}.tmp")
    assert send_revoke(bank, revoke(bank.owner, victim), [victim])["res"]["stored"] is True
    assert bank.ask(tok, "pay.send", PAY, ext={"apr": [b64(ap)]})["op"] == "result"   # the approval was not burnt
    outcomes = [json.loads(line)["outcome"] for line in open(bank.audit.path)]
    assert outcomes.count("unavailable") == 3 and verify_audit(bank.audit.path)[0]     # every refusal is logged


def test_a_dry_run_of_a_withdrawal_withdraws_nothing(bank):
    tok = bank.token()
    args = revoke_args(revoke(bank.owner, tok), [tok])
    conn = FakeConn(Signer().public)
    r = bank.host.handle(conn, call("axl.revoke", args, meta={"dry": True}))
    assert r["res"] == {"revoked": b64(token_hash(tok)), "stored": False, "dry": True}
    assert bank.ask(tok, "pay.send", PAY)["op"] == "result" and len(bank.host.revoked) == 0
    for meta in ({"idem": "x"}, {"rcpt": True}, {"pick": ["revoked"]}, {"dry": False}, {"dry": True, "idem": "x"}):
        assert bank.host.handle(conn, call("axl.revoke", args, meta=meta))["err"]["code"] == "invalid_args", meta
    assert len(bank.host.revoked) == 0
    bad = revoke_args(revoke(bank.helper, tok), [tok])
    assert bank.host.handle(conn, call("axl.revoke", bad, meta={"dry": True}))["err"]["code"] == "denied"


def test_the_log_keeps_who_withdrew_and_the_signed_record(bank):
    lead = bank.token()
    sub = issue(bank.agent, bank.helper.public, "pay.send", ["call"], bank.exp, parent=lead)
    rec = revoke(bank.agent, sub)
    send_revoke(bank, rec, [lead, sub])
    entry = [json.loads(line) for line in open(bank.audit.path)][-1]
    assert entry["by"] == b64(bank.agent.public) and entry["record"] == b64(rec) and entry["outcome"] == "revoked"
    assert Revocations().add(m.b64d(entry["record"][4:]), [lead, sub], bank.owner.public)["by"] == bank.agent.public


def test_discover_says_that_a_right_was_withdrawn(bank):
    tok = bank.token()
    send_revoke(bank, revoke(bank.owner, tok), [tok])
    r = bank.host.handle(FakeConn(bank.agent.public), {"v": 1, "op": "discover", "id": 3, "cap": chain(tok)})
    assert r["err"]["code"] == "revoked"


def test_a_dry_run_of_a_plan_adds_the_budget_up(bank):
    tok = bank.token(bud={"sum": {"amount": 1000}, "n": 5})
    plan = {"steps": [{"to": "pay.send", "args": dict(PAY, amount=a)} for a in (500, 400, 300)]}
    r = bank.ask(tok, "axl.plan", plan, meta={"dry": True})
    assert r["err"]["code"] == "over_budget" and "step 3" in r["err"]["msg"] and "100 of 1000 is left" in r["err"]["msg"]
    assert bank.paid == [] and bank.host.budgets.used(token_hash(tok)) == (0, {})
    six = {"steps": [{"to": "pay.send", "args": dict(PAY, amount=1)}] * 6}
    assert "step 6" in bank.ask(tok, "axl.plan", six, meta={"dry": True})["err"]["msg"]
    fits = {"steps": plan["steps"][:2]}
    assert bank.ask(tok, "axl.plan", fits, meta={"dry": True})["res"]["ok"] is True


def test_numbers_no_message_can_carry_are_refused_not_crashed_on(bank):
    bank.host.add_tool("big.make", "A huge number.", {"type": "object"}, lambda a: {"n": 10 ** 400, "m": 2 ** 64})
    bank.host.add_tool("pay.loose", "No schema.", {"type": "object"}, lambda a: {"ok": True})
    tok = issue(bank.owner, bank.agent.public, "*", ["call"], bank.exp, bud={"sum": {"amount": 1000}})
    plan = {"steps": [{"to": "big.make", "args": {"amount": 1}, "as": "b"},
                      {"to": "pay.loose", "args": {"amount": "@b.n"}}]}
    r = bank.ask(tok, "axl.plan", plan)
    assert r["err"]["code"] == "over_budget" and "step 2" in r["err"]["msg"]
    rule = issue(bank.owner, bank.agent.public, "*", ["call"], bank.exp, apr={"k": bank.cfo.public})
    plan["steps"][1]["args"] = {"amount": "@b.m"}
    plan["steps"][0]["args"] = {}
    r = bank.ask(rule, "big.make", {})
    assert r["err"]["code"] == "approval_required"
    free = issue(bank.owner, bank.agent.public, "*", ["call"], bank.exp,
                 apr={"k": bank.cfo.public, "free": {"x": [0, 1]}})
    r = bank.ask(free, "axl.plan", {"steps": [{"to": "big.make", "args": {"x": 1}, "as": "b"},
                                               {"to": "pay.loose", "args": {"x": "@b.m"}}]})
    assert r["err"]["code"] == "invalid_args" and "binary form" in r["err"]["msg"]
    # a result that cannot be sent gets no receipt and does not turn into an internal error here
    r = bank.ask(bank.token(), "pay.list", {}, meta={"rcpt": True})
    assert r["op"] == "result"
    wide = issue(bank.owner, bank.agent.public, "*", ["call"], bank.exp)
    assert bank.ask(wide, "big.make", {}, meta={"rcpt": True})["op"] == "result"


def test_the_post_quantum_mode_refuses_a_right_that_needs_an_approval(bank):
    """An approval is an Ed25519 signature. A channel that must not rely on elliptic curves cannot
    accept it; verify_chain refuses there anyway unless every token has an ML-DSA signature."""
    from unittest import mock
    tok = bank.token(apr={"k": bank.cfo.public})
    conn = FakeConn(bank.agent.public)
    conn.require_pq = True
    with mock.patch("volmandaat.bridge.verify_chain", return_value={}):     # as if the chain were post-quantum
        r = bank.host.handle(conn, call("pay.send", PAY, chain(tok), ext={"apr": [b64(approval(bank, PAY))]}))
    assert r["err"]["code"] == "denied" and "post-quantum" in r["err"]["msg"] and bank.paid == []


def test_withdrawals_through_a_side_door(bank):
    """A side door with a root of its own: the owner's withdrawals come in through it too, and
    the door's root has no claim on the owner's reserved room."""
    from volmandaat.bridge import Door
    side = Signer()
    door = Door(allow=("pay.list",), root=side.public)
    conn = FakeConn(Signer().public)
    conn.door = door
    tok = bank.token()
    r = bank.host.handle(conn, call("axl.revoke", revoke_args(revoke(bank.owner, tok), [tok])))
    assert r["res"]["stored"] is True and bank.ask(tok, "pay.send", PAY)["err"]["code"] == "revoked"
    bank.host.revoked.size, bank.host.revoked.reserve = 6, 2
    stored = []
    for _ in range(6):
        t = issue(side, bank.helper.public, "pay.list", ["call"], bank.exp)
        r = bank.host.handle(conn, call("axl.revoke", revoke_args(revoke(side, t), [t])))
        stored.append(r["op"] == "result")
    assert stored == [True] * 4 + [False] * 2            # 4 of the 6 places; 2 stay free for the owner
    again = bank.token()
    assert send_revoke(bank, revoke(bank.owner, again), [again])["res"]["stored"] is True


# ---- from the review of the C guard (docs/audits/2026-12-20-c-guard-audit.md) ---------------

def test_terms_name_arguments_as_the_message_carries_them():
    """The text form writes an argument called "$top" as "~$top" and one called "~x" as "~~x".
    A bound, a budget and an approval rule name the argument itself, as it is in the message."""
    owner, device, agent, boss = (Signer() for _ in range(4))
    exp = int(time.time()) + HOUR
    sent = {"~$top": 1000, "~~x": 1000}              # the arguments "$top" and "~x", in text form
    for terms, code in (({"lim": {"$top": [0, 10]}}, "denied"),
                        ({"bud": {"sum": {"~x": 10}}}, "over_budget"),
                        ({"apr": {"k": boss.public, "free": {"$top": [0, 10]}}}, "approval_required")):
        host = ToolHost(device, owner.public)
        host.add_tool("odata.list", "List.", {"type": "object"}, lambda a: {"ok": True})
        tok = issue(owner, agent.public, "odata.*", ["call"], exp, rsc=device.public, **terms)
        r = host.handle(FakeConn(agent.public), call("odata.list", sent, chain(tok)))
        assert r["op"] == "error" and r["err"]["code"] == code, (terms, r)
        # names that only look alike are other arguments
        r = host.handle(FakeConn(agent.public), call("odata.list", {"top": 1000, "x": 1000}, chain(tok)))
        assert (r["op"] == "result") == ("lim" in terms), (terms, r)


def test_a_bound_on_arguments_that_are_not_named_is_refused():
    owner, agent = Signer(), Signer()
    tok = issue(owner, agent.public, "t", ["call"], int(time.time()) + HOUR, lim={"pct": [0, 10]})
    verify_chain([tok], owner.public, agent.public, "call", "t", {"pct": 5})
    for args in ("set pct to 99", ["pct", 99], 5):
        with pytest.raises(TokenError):
            verify_chain([tok], owner.public, agent.public, "call", "t", args)


def test_a_right_with_a_budget_or_an_approval_rule_covers_calls_only():
    """A budget counts calls and an approval names one call. No other verb can be held to them,
    so the right does not cover it; finding and describing what can be called stays free."""
    owner, agent, boss = Signer(), Signer(), Signer()
    exp = int(time.time()) + HOUR
    ops = ["call", "describe", "discover", "sub", "cancel"]
    plain = issue(owner, agent.public, "feed.*", ops, exp)
    for terms in ({"bud": {"n": 1}}, {"apr": {"k": boss.public}}):
        tok = issue(owner, agent.public, "feed.*", ops, exp, **terms)
        for op in ("call", "describe", "discover"):
            verify_chain([tok], owner.public, agent.public, op, "feed.x", terms=True)
        for op in ("sub", "cancel"):
            verify_chain([plain], owner.public, agent.public, op, "feed.x", terms=True)
            with pytest.raises(TokenError):
                verify_chain([tok], owner.public, agent.public, op, "feed.x", terms=True)
        # and beneath it: a helper's plain right is held to the terms above it
        helper = Signer()
        sub = issue(agent, helper.public, "feed.x", ["sub"], exp, parent=tok)
        with pytest.raises(TokenError):
            verify_chain([tok, sub], owner.public, helper.public, "sub", "feed.x", terms=True)
