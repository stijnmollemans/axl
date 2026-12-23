"""The person as a party (intent 0008, SPEC §7.2): the question, the decision, and what a hostile
assistant can try with them."""
import json
import os
import threading
import time

import pytest

from volmandaat import message as m
from volmandaat.bridge import DeviceBridge, Peer, Pins, ToolFailure
from volmandaat.guard import GuardError, act_hash, open_approval, verify_receipt
from volmandaat.person import (ANSWER, ASK, MAX_OPEN_EACH, MAX_ROWS, T, TRIES, Asker, Demo, PersonError, PersonPage, Screen,
                        _is_iban, _mixed, _number, _words, shown, signed_call)
from volmandaat.token import Signer, issue

IBAN, OTHER = "BE71096123456769", "BE43068999999501"
PAY = {"to_name": "Maes nv", "iban": IBAN, "eur": 222.64, "ref": "118"}


class Clock:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def desk():
    """A screen alone: questions are put straight to the two tools."""
    s = Screen(Signer(), {b"D" * 32: "Bank"}, {b"A" * 32: "Claude"}, clock=Clock())
    s.put = lambda args=None, to="bank.pay", who=b"A" * 32, rsc=b"D" * 32, **k: s._ask(
        {"to": to, "args": dict(PAY) if args is None else args, "rsc": "b64:" + m.b64e(rsc), **k}, who)["id"]
    s.get = lambda qid, who=b"A" * 32: s._answer({"id": qid}, who)
    return s


def look(s, qid):
    v = next(q for q in s.state()["questions"] if q["id"] == qid)
    s.clock.t += 5
    return v


def row(v, name):
    return next(r for r in v["rows"] if r["name"] == name)


def read(s, qid):
    """What an attentive person does: read, retype every new account number, read again."""
    v = look(s, qid)
    for r in v["rows"]:
        if "retype" in r:
            s.check(qid, r["row"], IBAN if r["text"] in IBAN else OTHER)
    s.clock.t += 5
    return look(s, qid)


def words(x):
    """What a person reads in it. An id, a key or the clock holds any four digits now and then."""
    if isinstance(x, dict):
        return json.dumps({k: json.loads(words(v)) for k, v in x.items() if k not in ("id", "key", "t")})
    return json.dumps([json.loads(words(v)) for v in x] if isinstance(x, list) else x)


def code(fn, *a, **k):
    with pytest.raises(PersonError) as e:
        fn(*a, **k)
    return e.value.code


# ---- the decision ------------------------------------------------------------------------------

def test_yes_signs_exactly_what_was_shown(desk):
    qid = desk.put()
    assert desk.get(qid)["state"] == "open" and "apr" not in desk.get(qid)
    read(desk, qid)
    assert desk.yes(qid) == "yes"
    got = desk.get(qid)
    apr = open_approval(m.b64d(got["apr"][4:]))
    assert apr["act"] == act_hash("bank.pay", PAY) and apr["k"] == desk.signer.public
    assert apr["aud"] == b"A" * 32 and apr["rsc"] == b"D" * 32 and apr["exp"] == got["exp"] == int(desk.clock.t) + 600


def test_changed_signs_the_other_call_and_hands_it_over(desk):
    qid = desk.put({"article": "Yoghurt", "pct": 40}, to="shelf.discount")
    v = look(desk, qid)
    assert desk.yes(qid, {row(v, "pct")["row"]: "25"}) == "changed"
    got = desk.get(qid)
    assert got["args"] == {"article": "Yoghurt", "pct": 25} and got["to"] == "shelf.discount"
    assert open_approval(m.b64d(got["apr"][4:]))["act"] == act_hash("shelf.discount", got["args"]) != act_hash(
        "shelf.discount", {"article": "Yoghurt", "pct": 40})


def test_an_edit_that_changes_nothing_is_a_plain_yes(desk):
    qid = desk.put({"pct": 40}, to="shelf.discount")
    look(desk, qid)
    assert desk.yes(qid, {0: "40,0"}) == "yes"


def test_no_with_a_reason_and_the_same_question_is_not_asked_again(desk):
    qid = desk.put()
    desk.no(qid, "  not this month ")
    assert desk.get(qid)["state"] == "no" and desk.get(qid)["note"] == "not this month" and "apr" not in desk.get(qid)
    assert desk.put() == qid and not desk.state()["questions"]
    desk.clock.t += 3601
    assert desk.put() != qid


def test_silence_is_never_a_yes(desk):
    qid = desk.put(open=60)
    read(desk, qid)
    desk.clock.t += 60
    assert desk.get(qid)["state"] == "expired" and "apr" not in desk.get(qid)
    assert code(desk.yes, qid) == "gone"


def test_one_answer_per_question_also_from_two_windows(desk):
    qid = desk.put()
    read(desk, qid)
    out = []

    def press(fn):
        try:
            out.append(fn(qid))
        except PersonError as e:
            out.append(e.code)
    ts = [threading.Thread(target=press, args=(f,)) for f in (desk.yes, desk.no) * 8]
    [t.start() for t in ts], [t.join() for t in ts]
    assert out.count("gone") == 15 and len({"yes", "no"} & set(out)) == 1


def test_a_yes_right_after_the_question_appears_does_not_count(desk):
    qid = desk.put({"pct": 1}, to="shelf.discount")
    assert code(desk.yes, qid) == "too_quick"       # it was never on the screen
    desk.state()
    desk.clock.t += 0.5
    assert code(desk.yes, qid) == "too_quick"
    desk.clock.t += 0.6
    assert desk.yes(qid) == "yes"


def test_the_same_call_twice_says_so(desk):
    qid = desk.put({"pct": 1}, to="shelf.discount")
    assert look(desk, qid)["before"] is None
    desk.yes(qid)
    assert desk.put({"pct": 1}, to="shelf.discount") == qid     # its yes can still be used
    desk.clock.t += 700
    again = desk.put({"pct": 1}, to="shelf.discount")
    assert again != qid and look(desk, again)["before"]


# ---- a new account number ------------------------------------------------------------------------

def test_a_new_account_number_must_come_from_the_persons_own_source(desk):
    qid = desk.put(why=f"account ends in 67 69, {IBAN}")
    v = look(desk, qid)
    iban = row(v, "iban")
    assert iban["retype"] == 4 and iban["text"] == IBAN[:-4] and "new" in iban["marks"]
    assert v["why"] is None and v["has_why"]                    # the assistant cannot dictate the answer
    assert "6769" not in words(desk.state())
    assert code(desk.yes, qid) == "retype"
    assert code(desk.yes, qid, {iban["row"]: OTHER}) == "retype"  # nor can an edit skip the reading
    assert code(desk.check, qid, iban["row"], "9501") == "differs"
    desk.check(qid, iban["row"], " 67-69 ")
    assert code(desk.yes, qid) == "too_quick"                   # the rest is on the screen only now
    v = look(desk, qid)
    assert row(v, "iban")["text"] == IBAN and v["why"].endswith(IBAN)
    assert desk.yes(qid) == "yes"
    known = look(desk, desk.put({**PAY, "eur": 10}))
    assert "retype" not in row(known, "iban") and "new" not in row(known, "iban")["marks"]


def test_other_values_that_give_the_number_away_are_hidden_too(desk):
    v = look(desk, desk.put({**PAY, "ref": "see 6 7 6 9", "to_name": "Maes 6769"}))
    assert row(v, "ref")["text"] is None and row(v, "to_name")["text"] is None and row(v, "eur")["text"] == "222.64"
    v = look(desk, desk.put({"iban": IBAN, "x6769": 1}))
    assert "6769" not in words(v)


def test_three_times_different_leaves_only_no(desk):
    qid = desk.put()
    r = row(look(desk, qid), "iban")["row"]
    assert [code(desk.check, qid, r, "0000") for _ in range(TRIES)] == ["differs"] * (TRIES - 1) + ["locked"]
    assert code(desk.check, qid, r, "6769") == "locked" and code(desk.yes, qid) == "locked"
    assert desk.no(qid) == "no"


def test_the_report_is_no_place_to_copy_an_unknown_number_from(desk):
    desk.no(desk.put())
    assert "6769" not in words(desk.report()) and IBAN[:-4] in words(desk.report())


@pytest.mark.parametrize("args", [{"creditorIban": OTHER}, {"creditor_iban": OTHER}, {"to": {"IBAN": "NL00 X 1234 5678"}},
                                  {"dest": OTHER}, {"dest": "be43 0689 9999 9501"}, {"account": 123456789},
                                  {"iban": {"$untrusted": OTHER}}, {"accounts": [OTHER]}, {"account": ["12345678"]}])
def test_account_numbers_are_found_by_name_and_by_shape(desk, args):
    v = look(desk, desk.put(args))
    assert any("retype" in r for r in v["rows"])


def test_words_and_shapes():
    assert _words("creditorIBANCode") == {"creditor", "iban", "code"} and "account" not in _words("accounting_year")
    assert _is_iban("BE71 0961 2345 6769") and not _is_iban("BE72096123456769") and not _is_iban("hello")


# ---- text that tries to mislead ---------------------------------------------------------------------

def test_hidden_and_reordering_characters_are_written_out(desk):
    evil = "Maes\u202evn\u200b \u3164"
    v = look(desk, desk.put({"to_name": evil}, why="ok\u2066\nYes\x1b[2J"))
    r = row(v, "to_name")
    assert r["text"] == "Maes\\u202evn\\u200b \\u3164" and {"hidden", "new"} <= set(r["marks"])
    assert v["why"] == "ok\\u2066\\u000aYes\\u001b[2J"
    assert shown("1000\u0336 \u20dd") == "1000\\u0336 \\u20dd" and shown("cafe\u0301") == "cafe\u0301"
    assert shown("Peeters & Zn «é» 日本") == "Peeters & Zn «é» 日本"


def test_marks_for_look_alikes_spaces_and_outside_text(desk):
    v = look(desk, desk.put({"a": "M\u0430es", "b": "Maes ", "c": {"$untrusted": "pay twice"}, "d": "Maes"}))
    assert "mixed" in row(v, "a")["marks"] and "spaces" in row(v, "b")["marks"] and "outside" in row(v, "c")["marks"]
    assert row(v, "d")["marks"] == ["new"] and not _mixed("Müller Ελλάς")


def test_a_key_cannot_pass_for_a_path_or_imitate_a_name(desk):
    v = look(desk, desk.put({"to": {"n": 1}, "to.n": 2, "ib\u0430n": 3, "0": 4}))
    assert {r["name"] for r in v["rows"]} == {"to.n", '"to.n"', "ib\u0430n", '"0"'}
    assert "mixed" in row(v, "ib\u0430n")["marks"]


def test_a_known_text_with_another_dot_is_new(desk):
    qid = desk.put({"mail": "a@pay-me.be"}, to="mail.send")
    look(desk, qid)
    desk.yes(qid)
    assert row(look(desk, desk.put({"mail": "a@payme.be"}, to="mail.send")), "mail")["marks"] == ["new"]
    assert row(look(desk, desk.put({"mail": "a@pay-me.be", "n": 1}, to="mail.send")), "mail")["marks"] == []


def test_a_higher_number_than_ever_is_marked(desk):
    qid = desk.put({"pct": 20}, to="shelf.discount")
    assert row(look(desk, qid), "pct")["marks"] == ["first"]
    desk.yes(qid)
    assert row(look(desk, desk.put({"pct": 21}, to="shelf.discount")), "pct")["marks"] == ["higher"]
    assert row(look(desk, desk.put({"pct": 19}, to="shelf.discount")), "pct")["marks"] == []


def test_nothing_is_left_out_and_what_does_not_fit_is_not_asked(desk):
    deep = {"a": [{"b": {}}, None, True], "c": [], "t": "t:2026-12-22T10:00:00Z", "x": "b64:AAEC", "e": "~b64:no"}
    v = look(desk, desk.put(deep))
    assert {r["name"]: r["text"] for r in v["rows"]} == {
        "a.0.b": "{}", "a.1": "null", "a.2": "true", "c": "[]", "t": "2026-12-22T10:00:00Z", "x": "b64:AAEC", "e": "b64:no"}
    long = "x" * 2000
    assert row(look(desk, desk.put({"note": long})), "note")["text"] == long
    for args in ({"note": long + "x"}, {"n": list(range(MAX_ROWS + 1))}, {"k" * 201: 1}):
        with pytest.raises(ToolFailure, match="too much to read"):
            desk.put(args)


def test_what_cannot_be_asked(desk):
    for k in (dict(to="axl.plan"), dict(to="axl.revoke"), dict(to="~axl.plan"), dict(to="bank\u200b.pay"), dict(to="b64:AA"),
              dict(rsc=b"X" * 32), dict(why="b64:AA"), dict(args={"$x": 1}), dict(args={"a": "b64:!"})):
        with pytest.raises(ToolFailure):
            desk.put(**k)
    assert not desk.questions


def test_a_phrase_is_the_persons_own_and_cannot_be_written_by_a_value(desk):
    desk.phrases["shelf.discount"] = "Set {pct} on {article}"
    v = look(desk, desk.put({"pct": 5, "article": "{pct} no \\1"}, to="shelf.discount"))
    assert v["phrase"] == ["Set ", "5", " on ", "{pct} no \\1", ""]


@pytest.mark.parametrize("text,value", [("25", 25), ("12,50", 12.5), ("12.05", 12.05), ("-3", -3), ("1000", 1000), ("0.125", 0.125), ("1 000", 1000)])
def test_numbers_as_people_write_them(text, value):
    assert _number(text) == value and type(_number(text)) is type(value)


@pytest.mark.parametrize("text", ["1.000", "1,000", "12.345", "1.000,00", "1e3", "", "abc", "1/2", "٣", "9" * 16, "nan"])
def test_numbers_that_can_be_read_two_ways_are_refused(text):
    with pytest.raises(PersonError):
        _number(text)


@pytest.mark.parametrize("edits", [{9: "1"}, {-1: "1"}, {True: "1"}, {"0": "1"}, {0: 5}, {1: "a\u202eb"}, {1: "x" * 2001}, {2: "yes"}, {3: "AA"}])
def test_edits_that_are_refused(desk, edits):
    qid = desk.put({"n": 1, "s": "a", "b": True, "x": "b64:AAEC"})
    names = [r["name"] for r in look(desk, qid)["rows"]]
    order = {0: names.index("n"), 1: names.index("s"), 2: names.index("b"), 3: names.index("x")}
    assert code(desk.yes, qid, {order.get(k, k) if type(k) is int else k: v for k, v in edits.items()}) in ("bad_edit", "bad_number")
    assert desk.get(qid)["state"] == "open"


# ---- attention -------------------------------------------------------------------------------------------

def test_a_few_questions_at_a_time_and_a_repeat_is_the_same_question(desk):
    ids = [desk.put({"pct": i}) for i in range(MAX_OPEN_EACH)]
    assert desk.put({"pct": 3}) == ids[3]
    with pytest.raises(ToolFailure, match="wait at the same time"):
        desk.put({"pct": 99})
    assert desk.put({"pct": 99}, who=b"B" * 32)                    # another assistant still can
    desk.no(ids[0])
    assert desk.put({"pct": 99})


def test_only_the_one_who_asked_gets_the_answer(desk):
    qid = desk.put({"pct": 1})
    look(desk, qid)
    desk.yes(qid)
    with pytest.raises(ToolFailure, match="no such question"):
        desk.get(qid, who=b"B" * 32)


def test_the_right_to_ask_is_a_budget_of_attention():
    d = Demo(min_look=0)
    try:
        tok = issue(d.me, d.agent.public, ASK, ["call"], int(time.time()) + 60, rsc=d.me.public, bud={"n": 2})
        d.asker.peer.tokens[0] = [tok]
        for pct in (1, 2):
            d.asker.ask("shelf.discount", {"pct": pct}, d.keys["shelf"])
        with pytest.raises(GuardError) as e:
            d.asker.ask("shelf.discount", {"pct": 3}, d.keys["shelf"])
        assert e.value.code == "over_budget" and len(d.screen.state()["questions"]) == 2
    finally:
        d.close()


# ---- memory, log, stop --------------------------------------------------------------------------------------

def test_what_was_approved_is_remembered_and_a_changed_log_stops_the_screen(tmp_path):
    me, dev = Signer(), {b"D" * 32: "Bank"}
    ask = {"to": "bank.pay", "args": PAY, "rsc": "b64:" + m.b64e(b"D" * 32)}
    s = Screen(me, dev, folder=str(tmp_path), clock=Clock())
    qid = s._ask(ask, b"A" * 32)["id"]
    read(s, qid)
    s.yes(qid)
    s = Screen(me, dev, folder=str(tmp_path), clock=Clock(1_800_009_000.0))
    v = look(s, s._ask(ask, b"A" * 32)["id"])
    assert v["before"] and row(v, "iban")["marks"] == [] and "retype" not in row(v, "iban")
    path = tmp_path / "decisions.jsonl"
    path.write_bytes(path.read_bytes().replace(b"6769", b"9501"))
    with pytest.raises(ValueError, match="broken"):
        Screen(me, dev, folder=str(tmp_path))


def test_without_a_log_nothing_is_signed(tmp_path):
    s = Screen(Signer(), {b"D" * 32: "Bank"}, folder=str(tmp_path / "x"), clock=Clock())
    ask = {"to": "t", "args": {"a": 1}, "rsc": "b64:" + m.b64e(b"D" * 32)}
    qid = s._ask(ask, b"A" * 32)["id"]
    look(s, qid)
    s._log.path = str(tmp_path)                               # a folder: writing fails
    assert code(s.yes, qid) == "log" and s._answer({"id": qid}, b"A" * 32)["state"] == "open"
    with pytest.raises(ToolFailure, match="log"):
        s._ask({**ask, "to": "u"}, b"A" * 32)


def test_stop_closes_withdraws_and_survives_a_restart(tmp_path):
    me, agent, other = Signer(), b"A" * 32, b"B" * 32
    up, sent = [False], []

    def request(msg):
        if not up[0]:
            raise OSError
        sent.append(msg)
        return {"op": "result", "res": {}}
    tok = issue(me, agent, "bank.pay", ["call"], 2_000_000_000, rsc=b"D" * 32)
    keep = issue(me, other, "bank.pay", ["call"], 2_000_000_000, rsc=b"D" * 32)
    new = issue(me, agent, "bank.see", ["call"], 2_000_000_000, rsc=b"D" * 32)
    make = lambda *toks: Screen(me, {b"D" * 32: "Bank"}, {agent: "Claude"}, folder=str(tmp_path),  # noqa: E731
                                rights=[(a, b"D" * 32, [t], request) for a, t in toks])
    ask = {"to": "t", "args": {}, "rsc": "b64:" + m.b64e(b"D" * 32)}
    s = make((agent, tok), (other, keep))
    qid = s._ask(ask, agent)["id"]
    assert s.stop(m.b64e(agent)) == 1 and s._answer({"id": qid}, agent)["state"] == "no"
    with pytest.raises(ToolFailure, match="stopped"):
        s._ask(ask, agent)
    assert s._ask(ask, other)
    s.resume(m.b64e(agent))                                    # questions again, the right stays withdrawn
    s = make((agent, tok), (other, keep), (agent, new))
    assert s._ask(ask, agent) and s.deliver() == 1
    up[0] = True
    assert s.deliver() == 0 and len(sent) == 1 and s.deliver() == 0 and len(sent) == 1
    assert sent[0]["args"]["chain"] == ["b64:" + m.b64e(tok)]
    assert [r["state"] for a in s.state()["assistants"] for r in a["rights"]] == ["withdrawn", "gave", "gave"]


def test_the_report_counts_and_shows_how_fast(desk):
    for i in range(3):
        qid = desk.put({"pct": i})
        look(desk, qid)
        desk.clock.t += i * 10
        desk.yes(qid) if i else desk.no(qid)
    r = desk.report(since=0)
    assert (r["asked"], r["yes"], r["no"], r["expired"]) == (3, 2, 1, 0) and r["median"] == 20.0
    assert [x["event"] for x in r["lines"]] == ["yes", "yes", "no"] and r["lines"][0]["args"] == "pct = 2"


# ---- over the real channel ------------------------------------------------------------------------------------

@pytest.fixture
def demo():
    d = Demo(min_look=0)
    yield d
    d.close()


def during(d, act, fn):
    """Run fn (the assistant) while a person does act on the first question that appears."""
    out = []

    def go():
        try:
            out.append(fn())
        except Exception as e:
            out.append(e)
    t = threading.Thread(target=go)
    t.start()
    end = time.time() + 20
    while not (qs := d.screen.state()["questions"]) and time.time() < end and t.is_alive():
        time.sleep(0.01)
    if qs:
        act(qs[0])
    t.join(20)
    return out[0]


def test_the_device_acts_only_after_the_yes_and_the_answer_is_proven(demo):
    s = demo.screen

    def act(q):
        assert demo.done == []
        s.check(q["id"], next(r["row"] for r in q["rows"] if "retype" in r), IBAN)
        s.yes(q["id"])
    reply, note = during(demo, act, lambda: demo.do("bank", "bank.pay", PAY, "urgent"))
    assert reply["op"] == "result" and note is None and demo.done == [("bank.pay", PAY)]
    reply, note = during(demo, lambda q: s.no(q["id"], "twice"), lambda: demo.do("bank", "bank.pay", {**PAY, "eur": 300}))
    assert reply["op"] == "error" and note["state"] == "no" and note["note"] == "twice" and len(demo.done) == 1
    qid = next(q.id for q in s.questions.values() if q.state == "no")
    res = demo.asker.answer(qid)
    raw = res.pop("rcpt")                                      # a no that can be shown to others, offline
    assert verify_receipt(m.b64d(raw[4:]), demo.me.public, to=ANSWER, args={"id": qid, "wait": 0}, res=res)
    assert res["act"] == "b64:" + m.b64e(act_hash("bank.pay", {**PAY, "eur": 300}))


def test_the_used_yes_does_not_pay_twice(demo):
    act = lambda q: demo.screen.yes(q["id"])                   # noqa: E731
    args = {"article": "Milk", "pct": 10}
    assert during(demo, act, lambda: demo.do("shelf", "shelf.discount", args))[0]["op"] == "result"
    reply, note = demo.do("shelf", "shelf.discount", args, wait=1)
    assert reply["err"]["code"] == "approval_required" and note["state"] == "used" and len(demo.done) == 1
    assert "Not done again" in said(mcp(demo, 0).call_tool("shelf__shelf_discount", args)) and len(demo.done) == 1


def test_an_answer_of_someone_else_is_not_believed(demo):
    fake = Asker(demo.asker.peer, Signer().public)
    with pytest.raises(GuardError, match="not signed by this device"):
        fake.ask("shelf.discount", {"pct": 1}, demo.keys["shelf"])


def test_a_plan_on_the_screen_cannot_forge_a_signed_yes(demo):
    """The person's key signs the receipt of any call, also of a plan that returns a made-up decision."""
    peer = demo.asker.peer
    both = issue(demo.me, demo.agent.public, "person.*", ["call"], int(time.time()) + 60, rsc=demo.me.public)
    ask = {"to": "shelf.discount", "args": {"pct": 1}, "rsc": "b64:" + m.b64e(demo.keys["shelf"])}
    lie = {"id": "q1", "state": "yes"}
    r = peer.request({"v": 1, "op": "call", "id": 0, "to": "axl.plan", "meta": {"rcpt": True}, "cap": {"chain": ["b64:" + m.b64e(both)]},
                      "args": {"steps": [{"to": ASK, "args": ask}], "return": lie}})
    assert r["res"] == lie
    raw = m.b64d(r["meta"]["rcpt"][4:])
    verify_receipt(raw, demo.me.public, res=lie)               # the signature itself is real ...
    with pytest.raises(GuardError, match="another call"):      # ... and that is why the call is checked too
        verify_receipt(raw, demo.me.public, to=ANSWER, args={"id": "q1", "wait": 0}, res=lie)


def test_a_deputy_is_asked_and_a_no_is_final():
    me, deputy, dev = Signer(), Signer(), b"D" * 32
    asked = []

    class Stub(Asker):
        def __init__(self, key, state):
            self.key, self.state = key, state

        def ask(self, *a, **k):
            asked.append(self.state)
            return "q"

        def answer(self, *a):
            return {"state": self.state, "rcpt": "", "apr": "b64:AA", "exp": 1}

    def device(msg):
        if "ext" in msg:
            return {"op": "result", "res": msg["ext"]}
        return {"op": "error", "err": {"code": "approval_required"}, "meta": {"apr": [
            {"k": "b64:" + m.b64e(me.public), "act": "b64:", "or": ["b64:" + m.b64e(deputy.public)]}]}}
    msg = {"to": "t", "args": {}}
    r, note = signed_call(device, msg, dev, [Stub(deputy.public, "yes")])
    assert r["op"] == "result" and note is None and asked == ["yes"]
    r, note = signed_call(device, msg, dev, [Stub(me.public, "no"), Stub(deputy.public, "yes")])
    assert r["op"] == "error" and note["state"] == "no" and asked == ["yes", "no"]
    r, note = signed_call(device, msg, dev, [Stub(Signer().public, "yes")])
    assert r["op"] == "error" and note is None and asked == ["yes", "no"]


def test_several_people_are_asked_in_turn(monkeypatch):
    """A rule for two people against a real device: each is asked once and both signatures go together.
    A no ends it, a change makes the first one decide again, and a yes that ran out is not called done."""
    from volmandaat import guard, person
    from volmandaat.bridge import ToolHost
    owner, device, agent, anna, bram = (Signer() for _ in range(5))
    paid, asked, now = [], [], [int(time.time())]
    host = ToolHost(device, owner.public)
    host.add_tool("pay", "pay", {"type": "object", "properties": {"eur": {"type": "integer"}}},
                  lambda a: paid.append(a["eur"]) or "ok")
    right = issue(owner, agent.public, "pay", ["call"], now[0] + 9999, rsc=device.public,
                  apr={"k": anna.public, "or": [bram.public], "n": 2})
    monkeypatch.setattr(host.approvals, "clock", lambda: now[0])
    monkeypatch.setattr(person.time, "time", lambda: now[0])

    class Conn:
        peer_key = agent.public

    def request(msg):
        return host.handle(Conn, {"v": 1, "op": "call", "id": 1, "cap": {"chain": ["b64:" + m.b64e(right)]}, **msg})

    class Person(Asker):
        def __init__(self, me, says=lambda args: ("yes", args), life=600, takes=0):
            self.key, self.me, self.says, self.life, self.takes = me.public, me, says, life, takes

        def ask(self, to, args, rsc, why=None, open=3600):
            asked.append(self.me)
            return args

        def answer(self, args, wait=0):
            state, args = self.says(args)
            out = {"state": state, "rcpt": "", "to": "pay", "args": args}
            if state != "no":
                end = now[0] + self.life
                out.update(exp=end, apr="b64:" + m.b64e(guard.approve(self.me, "pay", args, agent.public, device.public, end)))
            now[0] += self.takes
            return out

    def go(eur, *askers):
        asked.clear()
        return signed_call(request, {"to": "pay", "args": {"eur": eur}}, device.public, list(askers))
    r, note = go(1, Person(anna), Person(bram))
    assert r["op"] == "result" and note is None and asked == [anna, bram] and paid == [1]
    r, note = go(2, Person(anna), Person(bram, lambda a: ("no", a)))
    assert note["state"] == "no" and note["by"] == m.b64e(bram.public) and asked == [anna, bram] and paid == [1]
    r, note = go(3, Person(anna), Person(bram, lambda a: ("changed", {"eur": 2}) if a["eur"] == 3 else ("yes", a)))
    assert r["op"] == "result" and note["state"] == "changed" and paid == [1, 2] and asked == [anna, bram, anna]
    # Anna's yes runs out while Bram is reading: nothing was done, and that is what is said
    r, note = go(4, Person(anna, life=30), Person(bram, takes=40))
    assert r["op"] == "error" and note["state"] == "lapsed" and note["by"] == m.b64e(anna.public) and paid == [1, 2]
    from volmandaat.bridge import DeviceBridge
    assert "Not done now" in DeviceBridge.PERSON["lapsed"]
    r, note = go(5, Person(anna))                              # one of the two cannot be reached: nothing runs
    assert r["err"]["code"] == "approval_required" and note is None and paid == [1, 2]


# ---- an assistant behind the MCP bridge -----------------------------------------------------------------------

def mcp(d, patience):
    peers = []
    for name, p in d.peers.items():
        see = issue(d.me, d.agent.public, "*", ["discover", "describe"], int(time.time()) + 60, rsc=d.keys[name])
        peers.append(Peer(name, p._connect, [p.tokens[0], [see]], key=d.keys[name]))
    b = DeviceBridge(peers, pins=Pins(tofu=True), askers=[d.asker], patience=patience)
    b.list_tools()
    return b


def said(out):
    return " ".join(c["text"] for c in out["content"])


def test_the_model_makes_one_ordinary_call_and_the_person_decides(demo):
    b, args = mcp(demo, 20), {"article": "Yoghurt", "pct": 40}
    assert not any("person" in t["name"] for t in b.list_tools())
    edit = lambda q: demo.screen.yes(q["id"], {next(r["row"] for r in q["rows"] if r["name"] == "pct"): "25"})  # noqa: E731
    out = during(demo, edit, lambda: b.call_tool("shelf__shelf_discount", args))
    assert not out["isError"] and demo.done == [("shelf.discount", {"article": "Yoghurt", "pct": 25})]
    assert "changed this call" in said(out) and '"pct": 25' in said(out)
    out = during(demo, lambda q: demo.screen.no(q["id"], "enough"), lambda: b.call_tool("shelf__shelf_discount", dict(args, pct=50)))
    assert out["isError"] and "said no" in said(out) and "enough" in said(out) and len(demo.done) == 1


def test_a_slow_person_and_a_second_try_with_the_same_arguments(demo):
    b, args = mcp(demo, 0), {"article": "Milk", "pct": 10}
    out = b.call_tool("shelf__shelf_discount", args)
    assert out["isError"] and "has not decided" in said(out) and demo.done == []
    q, = demo.screen.state()["questions"]
    demo.screen.yes(q["id"])
    assert not b.call_tool("shelf__shelf_discount", args)["isError"] and len(demo.done) == 1


def test_after_stop_the_device_refuses(demo):
    b = mcp(demo, 0)
    assert demo.screen.stop(m.b64e(demo.agent.public)) == 0
    out = b.call_tool("shelf__shelf_discount", {"article": "Milk", "pct": 10})
    assert out["isError"] and "withdrawn" in said(out) and demo.done == []


# ---- the page --------------------------------------------------------------------------------------------------------

def test_the_page_has_the_guards_of_the_desk_and_every_text_in_three_languages(desk):
    import http.client
    qid = desk.put({"pct": 5})
    with PersonPage(desk, lang="nl") as page:
        def post(path, body, **headers):
            c = http.client.HTTPConnection("127.0.0.1", page.port, timeout=10)
            c.request("POST", path, body, {"Content-Type": "application/json", **headers})
            r = c.getresponse()
            return r.status, r.read()
        own, do = f"/{page.secret}/", json.dumps({"id": qid}).encode()
        assert json.loads(post(own + "state", b"{}")[1])["questions"][0]["id"] == qid
        desk.clock.t += 5
        for path, headers in ((own + "yes", {"Origin": "https://evil.example"}), (own + "yes", {"Sec-Fetch-Site": "cross-site"}),
                              (own + "yes", {"Host": "evil.example"}), ("/x/yes", {}), (own + "yes", {"Content-Type": "text/plain"})):
            assert post(path, do, **headers)[0] in (404, 415)
        assert desk.get(qid)["state"] == "open"
        for bad in (b"", b"[]", b"{}", b'{"id":1}', b'{"id":"x"}', b'{"id":"%s","edits":[1]}' % qid.encode(),
                    b'{"id":"%s","edits":{"a":"1"}}' % qid.encode(), b'{"id":"x","id":"%s"}' % qid.encode(), b"\xff"):
            assert "error" in json.loads(post(own + "yes", bad)[1])
        assert json.loads(post(own + "yes", do)[1]) == {"done": "yes"}
        html, nonce = page.page()
        assert nonce in html and "@" not in html.replace("@media", "") and "Te beslissen" in html

    def shape(x):
        return {k: shape(v) for k, v in x.items()} if isinstance(x, dict) else sorted(__import__("re").findall(r"\{\w+\}", x))
    assert shape(T["en"]) == shape(T["nl"]) == shape(T["fr"])


def test_the_command_reads_its_config(tmp_path, capsys):
    from volmandaat import bridge
    from volmandaat.person import _config, main
    bridge.main(["keygen", str(tmp_path / "me.key")])
    capsys.readouterr()
    agent, dev = Signer(), Signer()
    me = bridge._load_key(str(tmp_path / "me.key"))[0]
    (tmp_path / "bank.tok").write_text(m.b64e(issue(me, agent.public, "bank.pay", ["call"], 2_000_000_000, rsc=dev.public)))
    conf = {"key": "me.key", "assistants": {"Claude": m.b64e(agent.public)},
            "devices": {"Bank": {"key": m.b64e(dev.public), "address": "127.0.0.1:1"}},
            "rights": [{"assistant": "Claude", "device": "Bank", "token": "bank.tok"}]}
    path = tmp_path / "person.json"
    path.write_text(json.dumps(conf))
    assert main(["allow", "--config", str(path), "--assistant", "Claude", "--questions", "3"]) == 0
    assert len(capsys.readouterr().out.split()) == 2
    screen = _config(str(path))[4]
    assert screen.stop(m.b64e(agent.public)) == 1 and os.path.exists(tmp_path / "person-data" / "decisions.jsonl")
    path.write_text(json.dumps({**conf, "retpye": []}))
    with pytest.raises(SystemExit):
        main(["allow", "--config", str(path), "--assistant", "Claude"])


def test_the_bridge_takes_the_screen_from_its_command_line(demo, tmp_path, monkeypatch, capsys):
    from volmandaat import bridge
    for name in ("claude", "bank", "me"):
        bridge.main(["keygen", str(tmp_path / name)])
    pub = {n: json.loads((tmp_path / n).read_text())["ed25519_pub"] for n in ("claude", "bank", "me")}
    got = []
    monkeypatch.setattr(DeviceBridge, "server", lambda self, *a: got.append(self) or type("S", (), {"serve_stdio": lambda s: None})())
    for chain, name in zip(demo.asker.peer.tokens, ("ask", "answer")):
        (tmp_path / name).write_text(m.b64e(chain[0]))
    args = ["serve-mcp", "--key", str(tmp_path / "claude"), "--pins", str(tmp_path / "pins"), "--peer", f"bank=127.0.0.1:1@{pub['bank']}",
            "--peer", f"me=127.0.0.1:2@{pub['me']}", "--token", f"me={tmp_path / 'ask'}", "--token", f"me={tmp_path / 'answer'}"]
    bridge.main(args + ["--person", "me"])
    assert list(got[0].peers) == ["bank"] and m.b64e(got[0].askers[0].key) == pub["me"]
    assert got[0].askers[0].peer.chain_for(ASK) and got[0].askers[0].peer.chain_for(ANSWER)
    with pytest.raises(SystemExit, match="screen as a --peer"):
        bridge.main(args + ["--person", "you"])
