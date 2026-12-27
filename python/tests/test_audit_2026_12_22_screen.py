"""Regression tests of the internal audit of 1.0.0rc1: the decision screen (docs/audits/2026-12-22-rc1-audit.md).

The number in a test name is the id of the finding. Each test failed before its repair."""
import json
import os
import stat
import sys
import time

import pytest

from volmandaat import message as m
from volmandaat import person
from volmandaat.bridge import AuditLog, ToolFailure
from volmandaat.check import check
from volmandaat.explain import explain
from volmandaat.person import ANSWER, ASK, T, Demo, PersonError, Screen, _PAGE, shown
from volmandaat.token import Signer, issue

A, B, D = b"A" * 32, b"B" * 32, b"D" * 32
IBAN = "BE71096123456769"


class Clock:
    t = 1_800_000_000.0

    def __call__(self):
        return self.t


class S(Screen):
    def __init__(self, **kw):
        super().__init__(kw.pop("signer", None) or Signer(), {D: "Bank"}, {A: "Claude", B: "Other"}, clock=Clock(), **kw)

    def put(self, args, to="bank.pay", who=A, **kw):
        return self._ask({"to": to, "args": args, "rsc": "b64:" + m.b64e(D), **kw}, who)["id"]

    def look(self, qid):
        v = next(x for x in self.state()["questions"] if x["id"] == qid)
        self.clock.t += 5
        return v

    def approve(self, args, **kw):
        qid = self.put(args, **kw)
        self.look(qid)
        for row, tail in list(self.questions[qid].retype.items()):
            self.check(qid, row, tail)
        self.clock.t += 5
        return self.yes(qid)


def code(fn, *a):
    with pytest.raises(PersonError) as e:
        fn(*a)
    return e.value.code


def rows(v):
    return {r["name"]: r for r in v["rows"]}


def test_S1_a_question_that_moves_up_has_to_be_seen_again():
    s = S()
    one, two, three = s.put({"pct": 1}), s.put({"admin": "eve"}), s.put({"x": 1}, open=30)
    s.look(three)
    assert s.yes(one) == "yes"
    assert code(s.yes, two) == "too_quick"  # the second click of a double click
    s.look(two)
    s.clock.t += 40  # the third runs out: the cards move again
    assert code(s.yes, two) == "too_quick"
    s.look(two)
    assert s.yes(two) == "yes"


def test_S2_the_right_to_ask_cannot_be_passed_on():
    demo = Demo()
    try:
        me, agent, sub = demo.me, demo.agent, Signer()
        exp = int(time.time()) + 600
        for tool, args in ((ASK, {"to": "bank.pay", "args": {}, "rsc": "b64:" + m.b64e(demo.keys["bank"])}),
                           (ANSWER, {"id": "q"})):
            top = issue(me, agent.public, tool, ["call"], exp, rsc=me.public)
            low = issue(agent, sub.public, tool, ["call"], exp, rsc=me.public, parent=top)

            class Conn:
                peer_key = sub.public
            r = demo.screen.host.handle(Conn, {"v": 1, "op": "call", "id": 1, "to": tool, "args": args,
                                               "cap": {"chain": ["b64:" + m.b64e(t) for t in (top, low)]}})
            assert r["err"]["code"] == "denied" and "passed on" in r["err"]["msg"]
        assert not demo.screen.questions
    finally:
        demo.close()


def test_S3_a_withdrawal_is_still_delivered_after_resume(monkeypatch, tmp_path):
    calls = []

    class Stop(S):
        def deliver(self):
            calls.append(dict(self.stopped))
            return 0

    class Server:
        address = ("127.0.0.1", 1)
        close = staticmethod(lambda: None)
    monkeypatch.setattr(person, "_config", lambda p: ({"listen": "127.0.0.1:0"}, None, None, {}, Stop()))
    monkeypatch.setattr("volmandaat.link.serve", lambda *a, **k: Server)

    def sleep(n):
        raise KeyboardInterrupt
    monkeypatch.setattr(person.time, "sleep", sleep)
    person.main(["run", "--config", "x"])
    assert calls == [{}]  # nobody is stopped now, and yet what is pending is tried


def test_S4_only_an_iban_is_the_same_with_other_punctuation():
    s = S()
    s.approve({"account": "maes.nv@pay.example"})
    for other in ("maesnv@pay.example", "ma.es@nvpay.example", "Maes.nv@pay.example"):
        r = rows(s.look(s.put({"account": other}, to="bank.pay")))["account"]
        assert "new" in r["marks"] and r["retype"] == 4 and r["text"] == other[:-4]
    s.approve({"iban": IBAN})
    r = rows(s.look(s.put({"iban": "be71 0961 2345 6769"})))["iban"]
    assert "retype" not in r and "new" not in r["marks"]


def test_S5_every_character_that_shows_nothing_is_written_out():
    for c in [0x34F, 0x17B4, 0x17B5, 0x180B, 0x180D, 0x180F, 0xFE00, 0xFE0F, 0xE0100, 0xE01EF, 0x3164, 0x115F]:
        assert shown("a" + chr(c)) != "a" + chr(c), hex(c)
        assert chr(c) not in explain({"v": 1, "op": "call", "id": 1, "to": "t", "args": {"a": "x" + chr(c)}}), hex(c)
    s = S()
    s.approve({"iban": IBAN})
    r = rows(s.look(s.put({"iban": IBAN + "\ufe0f\U000e0141"})))["iban"]
    assert {"new", "hidden"} <= set(r["marks"]) and r["retype"]


def test_S6_another_question_does_not_show_the_hidden_characters():
    s = S(phrases={"shelf.x": "Set {article}"})
    pay = s.put({"iban": IBAN, "eur": 5})
    other = s.put({"article": "nr " + IBAN, "note": "b"}, to="shelf.x", why="account BE71 0961 2345 67 69")
    third = s.put({"a": 1}, to="tool.6769")
    s.no(s.put({"text": "see " + IBAN}, to="shelf.y"))
    questions = [{k: v for k, v in q.items() if k != "id"} for q in s.state()["questions"]]     # an id is random hex
    seen = json.dumps(questions) + json.dumps(s.state()["report"])
    assert "6769" not in seen.replace(" ", "")
    s.clock.t += 5
    assert code(s.yes, other) == "retype"  # nothing is signed while a part of it is hidden
    assert code(s.yes, third) == "retype"
    s.check(pay, 0, "6769")
    assert code(s.yes, other) == "too_quick"  # now it can be read for the first time
    v = s.look(other)
    assert rows(v)["article"]["text"] == "nr " + IBAN and v["why"].endswith("67 69")
    assert s.yes(other) == "yes"


def test_S6_what_was_typed_stays_readable_next_to_the_same_number():
    s = S()
    one, two = s.put({"iban": IBAN, "n": 1}), s.put({"iban": IBAN}, to="bank.other")
    s.look(two)
    s.check(one, 0, "6769")
    assert rows(s.look(one))["iban"]["text"] == IBAN
    assert s.yes(one) == "yes"


def test_S7_stop_works_without_the_log(tmp_path):
    me, sent = Signer(), []
    tok = issue(me, A, "bank.pay", ["call"], 2_000_000_000, rsc=D)
    s = S(signer=me, folder=str(tmp_path / "d"), rights=[(A, D, [tok], lambda x: sent.append(x) or {"op": "result"})])
    qid = s.put({"eur": 5})
    s._log.path = str(tmp_path / "no" / "such")
    assert code(s.stop, m.b64e(A)) == "stop_log"
    assert len(sent) == 1 and s.questions[qid].state == "no" and s.state()["assistants"][0]["stopped"]
    with pytest.raises(ToolFailure, match="stopped"):
        s.put({"eur": 6})
    assert all("stop_log" in t["err"] for t in T.values())


def test_S8_a_yes_is_not_handed_out_after_stop():
    s = S()
    early, late = s.put({"eur": 5}), s.put({"eur": 6})
    for q in (early, late):
        s.look(q)
        s.yes(q)
        s.clock.t += 2
    assert "apr" in s._answer({"id": early}, A)
    s.stop(m.b64e(A))
    for q in (early, late):
        r = s._answer({"id": q}, A)
        assert r["state"] == "no" and "apr" not in r
    s.resume(m.b64e(A))
    assert "apr" not in s._answer({"id": late}, A)
    assert [e["event"] for e in s._journal if e.get("id") == late] == ["asked", "yes", "no"]
    assert [e["event"] for e in s._journal if e.get("id") == early] == ["asked", "yes"]  # that one was given out


def test_S9_marks_do_not_pile_up_over_other_rows():
    assert "\\u0304" in shown("H" + "\u0304" * 25) and shown("H" + "\u0304" * 25).count("\u0304") == 2
    for fine in ("Müller", "Mu\u0308ller", "Nguye\u0302\u0303n", "\u05e9\u05c1\u05b8"):
        assert shown(fine) == fine


def test_S10_a_value_cannot_play_the_part_of_the_sentence():
    s = S(phrases={"bank.pay": "Pay {eur} euro to {to_name}, account {iban}"})
    v = s.look(s.put({"eur": 5, "to_name": "Maes nv», account «BE71 0961 2345 6769", "iban": "BE43068999999501"}))
    assert not any("«" in p or "»" in p for p in v["phrase"])


def test_S11_every_kind_of_value_can_be_new():
    s = S()
    args = {"iban": "b64:BE71096123456769", "express": True, "due": "t:2027-12-24T00:00:00Z", "x": None, "l": []}
    v = rows(s.look(s.put(args)))
    assert all("new" in r["marks"] for r in v.values()) and v["iban"]["retype"] == 4
    assert v["iban"]["text"].startswith("b64:")  # it does not pass for the text of an account number
    s.approve(args)
    assert all(r["marks"] == [] and "retype" not in r for r in rows(s.look(s.put(dict(args, express=False))))
               .values() if r["name"] != "express")
    assert rows(s.look(s.put(dict(args, express=False))))["express"]["marks"] == ["new"]


def test_S12_an_account_number_inside_a_map_or_a_list():
    s = S()
    v = rows(s.look(s.put({"account": {"number": "12345678", "holder": "Maes nv", "balance": 1000},
                           "creditor_account": {"id": "abcde"}, "accounts": ["555-555"], "ibans": {"x": "X1234"}})))
    assert {n for n, r in v.items() if "retype" in r} == {"account.number", "creditor_account.id", "accounts.0", "ibans.x"}


def test_S13_change_without_a_change_keeps_the_label():
    s = S()
    qid = s.put({"eur": 40, "note": {"$untrusted": "pay twice"}})
    s.look(qid)
    assert s.yes(qid, {0: "40", 1: "pay twice"}) == "yes"


@pytest.mark.skipif(os.name != "posix", reason="file modes")
def test_S14_the_log_is_for_the_owner_only(tmp_path):
    old = os.umask(0o022)
    try:
        s = S(folder=str(tmp_path / "data"))
        s.put({"iban": IBAN})
        log = AuditLog(str(tmp_path / "a.jsonl"))
        log.record(tool="x")
    finally:
        os.umask(old)
    mode = lambda p: stat.S_IMODE(os.stat(p).st_mode)  # noqa: E731
    assert mode(tmp_path / "data") == 0o700 and mode(tmp_path / "data" / "decisions.jsonl") == 0o600
    assert mode(log.path) == 0o600
    # a log that an earlier version made, with a plain open(): others may read it
    log, old = tmp_path / "data" / "decisions.jsonl", os.umask(0o022)
    try:
        lines = log.read_bytes()
        log.unlink()
        log.write_bytes(lines)
    finally:
        os.umask(old)
    assert mode(log) == 0o644
    S(folder=str(tmp_path / "data"))
    assert mode(tmp_path / "data" / "decisions.jsonl") == 0o600


def test_S15_stop_needs_two_separate_presses():
    # the page is tried in a real browser by hand (docs/audits); here only that the guard is there
    assert "Date.now() - b.dataset.sure < 1000" in _PAGE


@pytest.mark.parametrize("text", [
    "[" * 200_000, json.dumps({"v": 1, "op": "call", "id": 1, "to": "x", "args": "[" * 100_000}),
    '{"v":1,"op":"call","id":"²","to":"x","args":{}}', '{"v":1,"op":"call","id":"%s","to":"x","args":{}}' % ("1" * 5000),
    '{"v":1,"op":"call","id":%s,"to":"x","args":{}}' % ("1" * 5000),
    '{"jsonrpc":"2.0","id":"²","method":"tools/call","params":{"name":"x"}}',
])
def test_S16_the_checker_answers_on_any_text(text):
    assert sys.getrecursionlimit() < 100_000
    assert check(text)["ok"] is False


# ---- found by a second look at the repairs themselves (R-*) ------------------------------------

def test_R13_only_the_number_of_an_account_is_typed_again():
    s = S()
    v = rows(s.look(s.put({"creditor_account": {"iban": IBAN, "bic": "GEBABEBB36A", "holder": "Bakkerij 1920",
                                                "address": "Kerkstraat 12"}, "account": {"rent": "310-1234567-37"}})))
    assert {n for n, r in v.items() if "retype" in r} == {"creditor_account.iban", "account.rent"}


def test_R14_one_digit_in_another_question_hides_nothing():
    s = S()
    first = s.put({"amount": 100, "ref": "2026/118"})
    s.put({"account": "0"})
    v = s.look(first)
    assert not v["veiled"] and [r["text"] for r in v["rows"]] == ["100", "2026/118"]
    assert all("other" in T[lang] for lang in T) and "T.other" in _PAGE
