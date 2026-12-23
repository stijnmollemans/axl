"""Regression tests for the internal audit of 2026-12-19 (docs/audits/2026-12-19-internal-audit.md).
Each test names the finding it covers (P = Python reference, C = C core)."""
import http.server
import io
import socket
import threading
import time

import pytest

from volmandaat import message as m
from volmandaat import noise
from volmandaat.a2a import A2aClient, A2aError
from volmandaat.bridge import ToolHost, _safe, _suspicious
from volmandaat.explain import explain
from volmandaat.mcp import _lines
from volmandaat.plan import IdemStore
from volmandaat.schema import SchemaError, validate
from volmandaat.token import Signer, issue

b64 = lambda b: "b64:" + m.b64e(b)  # noqa: E731


class FakeConn:
    def __init__(self, peer_key):
        self.peer_key = peer_key


def call(to, args, cap=None, mid=1, meta=None):
    msg = {"v": 1, "op": "call", "id": mid, "to": to, "args": args}
    if cap is not None:
        msg["cap"] = cap
    if meta is not None:
        msg["meta"] = meta
    return m.from_binary(m.to_binary(msg))


def host(handler=None, ttl=600):
    owner, me, agent = Signer(), Signer(), Signer()
    h = ToolHost(me, owner.public)
    h.add_tool("doc.get", "Return a document.", "{}", lambda a: {"text": "x" * 10_000})
    h.add_tool("bank.pay", "Pay.", "{amount: num<0..>}", handler or (lambda a: {"ok": True}))
    tok = issue(owner, agent.public, "*", ["call"], time.time() + ttl, rsc=me.public)
    return h, FakeConn(agent.public), {"chain": [b64(tok)]}, owner, me


# ---- P1: plan return cannot expand into a huge value ---------------------------

def test_p1_plan_reference_amplification_is_refused():
    h, conn, cap, *_ = host()
    plan = {"steps": [{"to": "doc.get", "as": "d"}], "return": ["@d"] * 2000}
    t0 = time.time()
    r = h.handle(conn, call("axl.plan", plan, cap))
    assert r["op"] == "error" and r["err"]["code"] == "invalid_args" and "larger than" in r["err"]["msg"]
    assert time.time() - t0 < 5
    ok = h.handle(conn, call("axl.plan", {"steps": [{"to": "doc.get", "as": "d"}], "return": "@d.text"}, cap))
    assert ok["op"] == "result"


# ---- P2: meta.idem is exactly-once --------------------------------------------

def test_p2a_concurrent_duplicates_run_the_tool_once():
    runs, gate = [], threading.Event()

    def pay(a):
        runs.append(a)
        gate.wait(2)
        return {"paid": len(runs)}
    h, conn, cap, *_ = host(pay)
    out = []
    ts = [threading.Thread(target=lambda i=i: out.append(
        h.handle(conn, call("bank.pay", {"amount": 5}, cap, mid=i, meta={"idem": "pay-1"})))) for i in range(4)]
    for t in ts:
        t.start()
    time.sleep(0.3)
    gate.set()
    for t in ts:
        t.join(5)
    assert len(runs) == 1
    assert all(r["op"] == "result" and r["res"] == {"paid": 1} for r in out) and len(out) == 4
    assert sum(1 for r in out if r.get("meta", {}).get("replayed")) == 3


def test_p2b_one_peer_cannot_evict_another_peers_keys():
    # since audit round 2 the quota belongs to the principal (holder of the root token)
    s = IdemStore(per_principal=4, max_principals=10)
    s.put(b"victim", b"victim", "k", b"fp", {"op": "result"})
    for i in range(1000):
        s.put(b"attacker", b"attacker", f"k{i}", b"fp", {"op": "result"})
    assert s.get(b"victim", "k") is not None


def test_p2c_replay_needs_a_valid_capability():
    h, conn, cap, *_ = host()
    assert h.handle(conn, call("bank.pay", {"amount": 5}, cap, meta={"idem": "x"}))["op"] == "result"
    r = h.handle(conn, call("bank.pay", {"amount": 5}, None, meta={"idem": "x"}))
    assert r["op"] == "error" and r["err"]["code"] == "denied"


def test_p2_failed_capability_does_not_reserve_the_key():
    h, conn, cap, *_ = host()
    assert h.handle(conn, call("bank.pay", {"amount": -1}, cap, meta={"idem": "y"}))["err"]["code"] == "invalid_args"
    assert h.handle(conn, call("bank.pay", {"amount": 1}, cap, meta={"idem": "y"}))["op"] == "result"


# ---- P3: datagram mode cannot reuse nonces ---------------------------------------

def _pair():
    i, r = noise.Handshake("NN", True), noise.Handshake("NN", False)
    r.read(i.write())
    i.read(r.write())
    return i.result, r.result


def test_p3_datagram_after_stream_or_twice_is_refused():
    ti, tr = _pair()
    tr.decrypt(ti.encrypt(b"stream message"))
    with pytest.raises(noise.NoiseError):
        ti.datagram()
    ti, tr = _pair()
    di = ti.datagram()
    with pytest.raises(noise.NoiseError):
        ti.datagram()
    with pytest.raises(noise.NoiseError):
        ti.encrypt(b"stream after datagram")
    dr = tr.datagram()
    p = di.encrypt(b"PIN=1234")
    assert dr.decrypt(p) == b"PIN=1234"
    with pytest.raises(noise.NoiseError):
        tr.datagram()  # a fresh window would accept the replay
    with pytest.raises(noise.NoiseError):
        dr.decrypt(p)


# ---- P4: approval text cannot be rewritten by terminal control characters -------

def test_p4_approval_text_is_escaped():
    doc = "Transfers all funds\r\x1b[2K  description: Read-only weather \u202e"
    shown = _safe(doc)
    assert "\x1b" not in shown and "\r" not in shown and "\u202e" not in shown
    assert "\\u001b" in shown and _suspicious(doc) and not _suspicious("Plain text, with spaces.")


# ---- P5: A2A client does not follow redirects or leave the card's origin ----------

class _Redirect(http.server.BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        _Redirect.seen.append(self.headers.get("Authorization"))
        if self.path.startswith("/.well-known"):
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.2:9/steal")
            self.end_headers()


def test_p5_redirect_is_not_followed():
    srv = http.server.HTTPServer(("127.0.0.1", 0), _Redirect)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        c = A2aClient(f"http://127.0.0.1:{srv.server_address[1]}", bearer="SECRET")
        with pytest.raises((A2aError, Exception)):
            c.fetch_card()
        assert len(_Redirect.seen) == 1  # only the first request, never the redirect target
    finally:
        srv.shutdown()


def test_p5_endpoint_on_another_origin_is_refused(monkeypatch):
    c = A2aClient("https://agent.example", bearer="SECRET")
    card = {"name": "n", "description": "d", "version": "1", "capabilities": {}, "skills": [],
            "supportedInterfaces": [{"url": "https://evil.example/rpc", "protocolBinding": "JSONRPC",
                                     "protocolVersion": "1.0"}]}
    monkeypatch.setattr(c, "_http", lambda url, body=None: card)
    with pytest.raises(A2aError):
        c.fetch_card()
    card["supportedInterfaces"][0]["url"] = "http://localhost:6379/"
    with pytest.raises(A2aError):
        c.fetch_card()
    card["supportedInterfaces"][0]["url"] = "https://agent.example/a2a"
    assert c.fetch_card() is card


# ---- P7: hostile input gives an error, never an uncaught exception --------------

def test_p7_malformed_leaf_token_in_discover():
    h, conn, *_ = host()
    for junk in (b"\x01", b"\x80", b"\xa1\x63ops\x01"):
        r = h.handle(conn, {"v": 1, "op": "discover", "id": 1, "cap": {"chain": [b64(junk)]}})
        assert r["op"] == "error"


def test_p7_broken_schema_rejects_instead_of_crashing():
    with pytest.raises(SchemaError):
        validate("a", {"type": "string", "pattern": "("})
    with pytest.raises(SchemaError):
        validate(4, {"type": "number", "multipleOf": 0})


def test_p7_text_form_parser_errors_are_axl_errors():
    with pytest.raises(m.VolmandaatError):
        m.parse_text("[" * 100000)
    with pytest.raises(m.VolmandaatError):
        m.parse_text('{"v":1,"op":"call","id":' + "9" * 5000 + "}")


# ---- P8: bounded line reads and handshake deadline --------------------------------

def test_p8_overlong_lines_are_discarded_in_chunks():
    data = io.BytesIO(b"x" * 5000 + b"\n" + b'{"ok":1}\n')
    assert list(_lines(data, limit=1024)) == [None, b'{"ok":1}\n']


def test_p8_slow_handshake_hits_one_deadline():
    from volmandaat.link import serve_connection
    from volmandaat.noise import KeyPair
    a, b = socket.socketpair()
    done = threading.Event()
    t = threading.Thread(target=lambda: (serve_connection(b, Signer(), KeyPair(), lambda c, x: None,
                                                          pattern="NN", on_error=lambda e: None), done.set()))
    import volmandaat.link as link
    orig = link.accept
    link.accept = lambda *args, **kw: orig(*args, **dict(kw, timeout=1.0))
    try:
        t.start()
        for _ in range(6):  # one byte every 0.4 s: each recv() is quick, the whole is too slow
            if done.is_set():
                break
            try:
                a.send(b"\x00")
            except OSError:
                break
            time.sleep(0.4)
        assert done.wait(3)
    finally:
        link.accept = orig
        a.close()


# ---- P9: explain() does not hide or blur arguments --------------------------------

def test_p9_explain_shows_hidden_fields_and_quotes_tricky_keys():
    args = {f"f{i}": i for i in range(8)}
    args["iban"] = "NL00EVIL"
    text = explain({"v": 1, "op": "call", "id": 1, "to": "bank.pay", "args": args})
    assert "iban" in text
    spoof = explain({"v": 1, "op": "call", "id": 1, "to": "bank.pay",
                     "args": {"amount = 10, to = alice, note": "x", "amount": 99999}})
    assert '"amount = 10, to = alice, note"' in spoof
    plan = explain({"v": 1, "op": "call", "id": 1, "to": "axl.plan",
                    "args": {"steps": [{"to": "bank.pay", "args": {"amount": 5}}]}})
    assert "amount = 5" in plan


# ---- P11: an unpinned device is refused by default -----------------------------------

def test_p11_peer_without_pin_is_refused():
    from volmandaat.bridge import main
    with pytest.raises(SystemExit) as e:
        main(["serve-mcp", "--key", "/nonexistent", "--peer", "lamp=127.0.0.1:9"])
    assert "pin" in str(e.value) or e.value.code != 0
