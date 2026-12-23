"""Volmandaat benchmark: what an agent and a network gain compared with MCP-style JSON-RPC.

Everything here is computed from real encodings made by python/volmandaat and by plain JSON, and from
a real TLS 1.3 handshake. Only the time estimate uses assumptions; they are listed in ASSUME and
written to results.json so anyone can change them.

Run from the repository root:
    pip install cryptography "tokenizers<0.22"
    python bench/run.py [--tokenizer path/to/tokenizer.json]

Without a tokenizer file, tokens are estimated as bytes / 4 (marked in results.json).
The published results use the Claude tokenizer that shipped with anthropic==0.18.1
(anthropic/tokenizer.json). Current Claude models use a newer tokenizer; the ratios between
the two formats are what matter here, not the absolute counts.

Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import argparse
import json
import os
import ssl
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "python"))

from volmandaat import message as m  # noqa: E402
from volmandaat.bridge import ToolHost  # noqa: E402
from volmandaat.explain import catalog_text  # noqa: E402
from volmandaat.noise import Handshake, KeyPair  # noqa: E402
from volmandaat.schema import parse  # noqa: E402
from volmandaat.token import Signer, issue, token_hash  # noqa: E402

ASSUME = {
    "output_tokens_per_s": 50,      # model writing speed
    "input_tokens_per_s": 5000,     # model reading speed (prefill, no cache)
    "turn_overhead_s": 1.0,         # per model turn: first-token latency + tool round trip
    "ggwave_bytes_per_s": 16,       # fastest ggwave mode (SPEC §8: 8-16 B/s)
    "bearer_token_chars": 400,      # a modest OAuth access token in the MCP HTTP request
}

# ---------------------------------------------------------------------------------------------
# Token counting

_TOK = None


def tokens(text):
    if _TOK is None:
        return max(1, round(len(text.encode()) / 4))
    return len(_TOK.encode(text).ids)


def cj(v):
    """Compact JSON, as an MCP client would send it."""
    return json.dumps(v, separators=(",", ":"), ensure_ascii=False)


# ---------------------------------------------------------------------------------------------
# A realistic tool set: Belgian bookkeeping for a retail client (20 tools)

TOOLS = [
    ("inv.list", "List open purchase invoices received via Peppol for a period.",
     "{period: text<7..7>, status?: \"open\"|\"booked\"|\"all\", limit?: int<1..500>}"),
    ("inv.get", "Get one invoice with its lines.", "{nr: text<1..30>}"),
    ("inv.vat_check", "Check the VAT rate and amounts of an invoice against Belgian rates.",
     "{net: num<0..>, vat_rate: 0|6|12|21, vat: num<0..>}"),
    ("inv.ogm_check", "Validate a Belgian structured communication (OGM/VCS).", "{ogm: text<12..20>}"),
    ("inv.match_po", "Match an invoice to a purchase order.", "{nr: text<1..30>, po: text<1..30>}"),
    ("ledger.book", "Book an invoice on a general ledger account.",
     "{nr: text<1..30>, account: text<6..6>, amount: num<0..>, vat_rate: 0|6|12|21, journal?: text<1..10>}"),
    ("ledger.balance", "Balance of a ledger account.", "{account: text<6..6>, date?: time}"),
    ("ledger.reverse", "Reverse a booking (needs a reason).", "{booking: int<1..>, reason: text<5..200>}"),
    ("bank.coda_import", "Import a CODA bank statement file.", "{file: bytes}"),
    ("bank.reconcile", "Match bank movements to open invoices.", "{account: text<14..34>, date: time}"),
    ("bank.pay", "Prepare a SEPA payment for approval.",
     "{iban: text<15..34>, amount: num<0.01..>, ogm?: text<12..20>, due?: time}"),
    ("vat.return_draft", "Draft the periodic VAT return (grids) for Intervat.", "{period: text<7..7>}"),
    ("vat.listing", "Draft the annual client listing.", "{year: int<2000..2100>}"),
    ("cust.get", "Get a customer by VAT number.", "{vat_nr: text<12..12>}"),
    ("cust.dunning", "Prepare a payment reminder for a customer.",
     "{vat_nr: text<12..12>, level: 1|2|3, lang: \"nl\"|\"fr\"|\"de\"|\"en\"}"),
    ("stock.level", "Stock level of a product in a shop.", "{sku: text<1..40>, shop?: text<1..20>}"),
    ("pos.day_close", "Daily closing totals of a registered cash register.", "{shop: text<1..20>, date: time}"),
    ("payroll.export", "Export payroll journal entries from the social secretariat.", "{month: text<7..7>}"),
    ("doc.archive", "Archive a document with retention metadata.",
     "{nr: text<1..30>, kind: \"invoice\"|\"contract\"|\"statement\", years: int<1..30>}"),
    ("report.monthly", "Monthly management report for the client.", "{period: text<7..7>, lang?: \"nl\"|\"fr\"|\"en\"}"),
]


def mcp_tools_list():
    return {"jsonrpc": "2.0", "id": 1, "result": {"tools": [
        {"name": n, "description": d, "inputSchema": parse(s)} for n, d, s in TOOLS]}}


def model_view_mcp(tools):
    """What the model reads for MCP: name, description and JSON Schema per tool."""
    return cj([{"name": t["name"], "description": t["description"], "input_schema": t["inputSchema"]}
               for t in tools])


def axl_discover(prefix="*"):
    owner, me, agent = Signer(), Signer(), Signer()
    host = ToolHost(me, owner.public)
    for n, d, s in TOOLS:
        host.add_tool(n, d, s, lambda a: {})
    tok = issue(owner, agent.public, prefix, ["call"], time.time() + 600, rsc=me.public)

    class C:
        peer_key = agent.public
    r = host.handle(C(), {"v": 1, "op": "discover", "id": 1, "cap": {"chain": ["b64:" + m.b64e(tok)]}})
    return r["res"]["items"]


# ---------------------------------------------------------------------------------------------
# Messages

def invoices(n=50):
    rates = [21, 21, 6, 12, 21, 0]
    out = []
    for i in range(n):
        net = round(37.5 + i * 13.37, 2)
        rate = rates[i % len(rates)]
        out.append({"nr": f"2026-{1000 + i}", "supplier": f"Leverancier {i % 7} BV",
                    "vat_nr": f"BE0{400000000 + i * 7919:09d}"[:12], "date": "2026-11-%02d" % (1 + i % 28),
                    "net": net, "vat_rate": rate, "vat": round(net * rate / 100, 2),
                    "gross": round(net * (1 + rate / 100), 2), "ogm": "+++090/9337/%05d+++" % (55000 + i),
                    "iban": "BE68539007547034", "status": "open"})
    return out


SCENARIOS = {
    "sensor": ("temp", {}, {"c": 21.5}),
    "lamp": ("lamp.set", {"on": True, "pct": 40}, {"on": True, "pct": 40}),
    "robot": ("arm.move", {"x": 120.5, "y": -40.0, "z": 15.0, "speed": 0.25}, {"ok": True, "t_ms": 412}),
    "invoice": ("ledger.book", {"nr": "2026-0412", "account": "604000", "amount": 1210.0, "vat_rate": 21},
                {"booking": 88231, "status": "booked"}),
}


def mcp_call(mid, name, args):
    return {"jsonrpc": "2.0", "id": mid, "method": "tools/call", "params": {"name": name, "arguments": args}}


def mcp_result(mid, res):
    # The form the MCP spec recommends: structured content plus the same JSON as text
    return {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": cj(res)}],
                                                    "structuredContent": res, "isError": False}}


def http_request(body_len):
    bearer = "x" * ASSUME["bearer_token_chars"]
    return (f"POST /mcp HTTP/1.1\r\nHost: books.example.be\r\nContent-Type: application/json\r\n"
            f"Accept: application/json, text/event-stream\r\nMCP-Protocol-Version: 2025-11-25\r\n"
            f"Mcp-Session-Id: 3f2b7c1e-9a4d-4e2f-8b1a-6c5d4e3f2a1b\r\nAuthorization: Bearer {bearer}\r\n"
            f"Content-Length: {body_len}\r\n\r\n")


def http_response(body_len):
    return f"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {body_len}\r\n\r\n"


TLS_RECORD = 5 + 16 + 1   # TLS 1.3 record header + AEAD tag + content type
AXL_TCP = 2 + 16          # length prefix + Noise tag
AXL_UDP = 8 + 16          # counter + Noise tag


def wire_bytes():
    agent, owner, dev = Signer(), Signer(), Signer()
    tok = issue(owner, agent.public, "*", ["call"], time.time() + 3600, lim={"pct": [0, 60]}, rsc=dev.public)
    h = token_hash(tok)
    out = {}
    for key, (name, args, res) in SCENARIOS.items():
        call = {"v": 1, "op": "call", "id": 7, "to": name, "args": args, "cap": {"h": "b64:" + m.b64e(h)}}
        call_first = dict(call, cap={"chain": ["b64:" + m.b64e(tok)]})
        result = {"v": 1, "op": "result", "id": 7, "res": res}
        axl_call, axl_res = len(m.to_binary(call)), len(m.to_binary(result))
        axl_nocap = len(m.to_binary({k: v for k, v in call.items() if k != "cap"}))
        mc, mr = len(cj(mcp_call(7, name, args)).encode()), len(cj(mcp_result(7, res)).encode())
        out[key] = {
            "axl_call_plain": axl_nocap,
            "axl_call": axl_call, "axl_call_first": len(m.to_binary(call_first)), "axl_result": axl_res,
            "axl_roundtrip_tcp": axl_call + axl_res + 2 * AXL_TCP,
            "axl_roundtrip_udp": axl_call + axl_res + 2 * AXL_UDP,
            "mcp_call": mc, "mcp_result": mr,
            "mcp_roundtrip_body_tls": mc + mr + 2 * TLS_RECORD,
            "mcp_roundtrip_http_tls": mc + mr + len(http_request(mc)) + len(http_response(mr)) + 2 * TLS_RECORD,
        }
    return out


def axl_handshake():
    """Noise IK + mutual hello, measured."""
    i_kp, r_kp = KeyPair(), KeyPair()
    ini = Handshake("IK", True, s=i_kp, rs=r_kp.public)
    rsp = Handshake("IK", False, s=r_kp)
    m1 = ini.write(b"")
    rsp.read(m1)
    m2 = rsp.write(b"")
    ini.read(m2)
    s = Signer()
    hello = {"v": 1, "op": "hello", "id": 0, "ext": {"key": "b64:" + m.b64e(s.public),
                                                     "sig": "b64:" + m.b64e(b"\0" * 64), "profile": "full"}}
    hb = len(m.to_binary(hello)) + AXL_TCP
    return {"messages": 2 + 2, "round_trips": 1, "bytes": len(m1) + len(m2) + 2 + 2 + 2 * hb,
            "handshake_bytes": len(m1) + len(m2), "hello_bytes": 2 * hb}


def security_modes():
    """The three security modes (SPEC 5.5), measured by python/volmandaat/security.py: XX handshake,
    hello and one capability token per mode. channel_bytes = handshake + both hellos, framed."""
    from volmandaat.security import compare
    out = compare(repeat=25)
    for v in out.values():
        v["channel_bytes"] = (v["handshake_bytes"] + 2 * v["handshake_messages"]
                              + 2 * (v["hello_bytes"] + AXL_TCP))
    return out


def tls_handshake():
    """A real TLS 1.3 handshake with a small ECDSA P-256 chain (leaf + intermediate), in memory."""
    import datetime
    import tempfile
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    def cert(subject, issuer_name, key, issuer_key, ca):
        now = datetime.datetime.now(datetime.timezone.utc)
        b = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, subject)]))
             .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, issuer_name)]))
             .public_key(key.public_key()).serial_number(x509.random_serial_number())
             .not_valid_before(now).not_valid_after(now + datetime.timedelta(days=90))
             .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True))
        if not ca:
            b = b.add_extension(x509.SubjectAlternativeName([x509.DNSName(subject)]), critical=False)
        return b.sign(issuer_key, hashes.SHA256())

    root_k, int_k, leaf_k = (ec.generate_private_key(ec.SECP256R1()) for _ in range(3))
    root = cert("Bench Root", "Bench Root", root_k, root_k, True)
    inter = cert("Bench Intermediate", "Bench Root", int_k, root_k, True)
    leaf = cert("books.example.be", "Bench Intermediate", leaf_k, int_k, False)
    d = tempfile.mkdtemp()
    pem = lambda c: c.public_bytes(serialization.Encoding.PEM)  # noqa: E731
    with open(os.path.join(d, "chain.pem"), "wb") as f:
        f.write(pem(leaf) + pem(inter))
    with open(os.path.join(d, "key.pem"), "wb") as f:
        f.write(leaf_k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption()))
    with open(os.path.join(d, "root.pem"), "wb") as f:
        f.write(pem(root))
    sctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    sctx.minimum_version = ssl.TLSVersion.TLSv1_3
    sctx.load_cert_chain(os.path.join(d, "chain.pem"), os.path.join(d, "key.pem"))
    cctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    cctx.load_verify_locations(os.path.join(d, "root.pem"))
    ci, co, si, so = ssl.MemoryBIO(), ssl.MemoryBIO(), ssl.MemoryBIO(), ssl.MemoryBIO()
    c = cctx.wrap_bio(ci, co, server_hostname="books.example.be")
    s = sctx.wrap_bio(si, so, server_side=True)
    sent = 0
    for _ in range(10):
        for side in (c, s):
            try:
                side.do_handshake()
            except ssl.SSLWantReadError:
                pass
        a, b = co.read(), so.read()
        sent += len(a) + len(b)
        si.write(a)
        ci.write(b)
        if not a and not b:
            break
    return {"bytes": sent, "round_trips_with_tcp": 2,
            "note": "TLS 1.3 with a 2-certificate ECDSA P-256 chain; RSA chains are 2-3x larger"}


# ---------------------------------------------------------------------------------------------
# Agent workflow: book a month of invoices

def tool_use(name, inp):
    return cj({"type": "tool_use", "name": name, "input": inp})


def workflow(n=50):
    inv = invoices(n)
    base_mcp = tokens(model_view_mcp(mcp_tools_list()["result"]["tools"]))
    base_axl = tokens(catalog_text(axl_discover()))
    sysp = 300  # the same system prompt and task text in both cases

    list_call = tool_use("inv.list", {"period": "2026-11"})
    list_res = cj({"items": inv, "count": n})
    checks = [tool_use("inv.vat_check", {"net": x["net"], "vat_rate": x["vat_rate"], "vat": x["vat"]}) for x in inv]
    check_res = [cj({"ok": True, "expected_vat": x["vat"], "nr": x["nr"]}) for x in inv]
    books = [tool_use("ledger.book", {"nr": x["nr"], "account": "604000", "amount": x["net"],
                                      "vat_rate": x["vat_rate"]}) for x in inv]
    book_res = [cj({"booking": 88000 + i, "status": "booked"}) for i in range(n)]

    # --- step by step, best case: the model sends all independent calls of a stage at once (3 turns)
    turns_out = [[list_call], checks, books]
    turns_in = [[list_res], check_res, book_res]
    ctx = sysp + base_mcp
    inp = out = 0
    for o, i in zip(turns_out, turns_in):
        inp += ctx
        w = sum(tokens(x) for x in o)
        out += w
        ctx += w + sum(tokens(x) for x in i)
    inp += ctx  # final turn reads everything to write the summary
    parallel = {"model_turns": 4, "input_tokens": inp, "output_tokens": out, "tool_calls": 1 + 2 * n}

    # --- step by step, one call per turn (what many agents do in practice)
    ctx = sysp + base_mcp
    inp = out = 0
    seq = [(list_call, list_res)] + list(zip(checks, check_res)) + list(zip(books, book_res))
    for o, i in seq:
        inp += ctx
        w = tokens(o)
        out += w
        ctx += w + tokens(i)
    inp += ctx
    sequential = {"model_turns": len(seq) + 1, "input_tokens": inp, "output_tokens": out, "tool_calls": len(seq)}

    # --- Volmandaat plan: one message, the host runs 101 checked calls, only a summary comes back
    plan = {"steps": [
        {"to": "inv.list", "args": {"period": "2026-11"}, "as": "inv"},
        {"to": "inv.vat_check", "each": "@inv.items",
         "args": {"net": "@item.net", "vat_rate": "@item.vat_rate", "vat": "@item.vat"}, "as": "chk"},
        {"to": "ledger.book", "each": "@inv.items",
         "args": {"nr": "@item.nr", "account": "604000", "amount": "@item.net", "vat_rate": "@item.vat_rate"},
         "as": "bk"}],
        "return": {"count": "@inv.count", "last_booking": "@bk.49.booking"}}
    plan_call = tool_use("axl.plan", plan)
    plan_res = cj({"count": n, "last_booking": 88049})
    ctx = sysp + base_axl
    w = tokens(plan_call)
    inp = ctx + (ctx + w + tokens(plan_res))
    axl_plan = {"model_turns": 2, "input_tokens": inp, "output_tokens": w, "tool_calls": 1 + 2 * n,
                "plan_tokens": w, "plan_bytes_binary": len(m.to_binary(
                    {"v": 1, "op": "call", "id": 1, "to": "axl.plan", "args": plan}))}

    def secs(r):
        return round(r["model_turns"] * ASSUME["turn_overhead_s"] + r["output_tokens"] / ASSUME["output_tokens_per_s"]
                     + r["input_tokens"] / ASSUME["input_tokens_per_s"], 1)
    for r in (parallel, sequential, axl_plan):
        r["est_seconds"] = secs(r)

    # wire bytes for the whole month: MCP over HTTP/1.1 + TLS vs Volmandaat over TCP (101 calls)
    def mcp_rt(name, args, res):
        a, b = len(cj(mcp_call(1, name, args)).encode()), len(cj(mcp_result(1, res)).encode())
        return a + b + len(http_request(a)) + len(http_response(b)) + 2 * TLS_RECORD
    mcp_wire = mcp_rt("inv.list", {"period": "2026-11"}, {"items": inv, "count": n})
    for x in inv:
        mcp_wire += mcp_rt("inv.vat_check", {"net": x["net"], "vat_rate": x["vat_rate"], "vat": x["vat"]},
                           {"ok": True, "expected_vat": x["vat"], "nr": x["nr"]})
        mcp_wire += mcp_rt("ledger.book", {"nr": x["nr"], "account": "604000", "amount": x["net"],
                                           "vat_rate": x["vat_rate"]}, {"booking": 1, "status": "booked"})
    def axl_rt(name, args, res):
        return (len(m.to_binary({"v": 1, "op": "call", "id": 1, "to": name, "args": args, "cap": {"h": "b64:" + m.b64e(b"\0" * 32)}}))
                + len(m.to_binary({"v": 1, "op": "result", "id": 1, "res": res})) + 2 * AXL_TCP)
    axl_calls = axl_rt("inv.list", {"period": "2026-11"}, {"items": inv, "count": n})
    for x in inv:
        axl_calls += axl_rt("inv.vat_check", {"net": x["net"], "vat_rate": x["vat_rate"], "vat": x["vat"]},
                            {"ok": True, "expected_vat": x["vat"], "nr": x["nr"]})
        axl_calls += axl_rt("ledger.book", {"nr": x["nr"], "account": "604000", "amount": x["net"],
                                            "vat_rate": x["vat_rate"]}, {"booking": 1, "status": "booked"})
    axl_wire = axl_plan["plan_bytes_binary"] + AXL_TCP + len(m.to_binary(
        {"v": 1, "op": "result", "id": 1, "res": {"count": n, "last_booking": 88049}})) + AXL_TCP
    return {"invoices": n, "catalog_tokens": {"mcp": base_mcp, "axl": base_axl},
            "mcp_parallel": parallel, "mcp_sequential": sequential, "axl_plan": axl_plan,
            "wire_bytes": {"mcp_http_tls": mcp_wire, "axl_calls_tcp": axl_calls, "axl_plan_tcp": axl_wire}}


def catalog():
    tools = mcp_tools_list()["result"]["tools"]
    items = axl_discover()
    scoped = axl_discover("inv.*")
    return {
        "tools": len(tools),
        "mcp_json_tokens": tokens(model_view_mcp(tools)),
        "mcp_json_bytes": len(model_view_mcp(tools).encode()),
        "axl_discover_json_tokens": tokens(cj(items)),
        "axl_model_view_tokens": tokens(catalog_text(items)),
        "axl_model_view_bytes": len(catalog_text(items).encode()),
        "axl_scoped_tools": len(scoped),
        "axl_scoped_tokens": tokens(catalog_text(scoped)),
        "per_call_tokens": {
            k: {"mcp": tokens(cj(mcp_call(7, n, a))), "axl": tokens(cj({"v": 1, "op": "call", "id": 7, "to": n, "args": a}))}
            for k, (n, a, _) in SCENARIOS.items()},
    }


def acoustic():
    name, args, _ = SCENARIOS["sensor"]
    axl = len(m.to_binary({"v": 1, "op": "call", "id": 7, "to": name, "args": args})) + AXL_UDP
    mcp = len(cj(mcp_call(7, name, args)).encode())
    bps = ASSUME["ggwave_bytes_per_s"]
    return {"axl_bytes": axl, "mcp_bytes": mcp, "axl_seconds": round(axl / bps, 1), "mcp_seconds": round(mcp / bps, 1),
            "note": "MCP has no sound binding and no encryption here; its bytes are shown for scale only"}


def main():
    global _TOK
    ap = argparse.ArgumentParser()
    ap.add_argument("--tokenizer", help="tokenizer.json (HuggingFace tokenizers format)")
    ap.add_argument("--out", default=os.path.join(HERE, "results.json"))
    ap.add_argument("--only-security", action="store_true",
                    help="measure only the security modes and update that part of --out")
    a = ap.parse_args()
    if a.only_security:
        with open(a.out) as f:
            res = json.load(f)
        res["security"] = security_modes()
        with open(a.out, "w") as f:
            json.dump(res, f, indent=2)
        print(json.dumps(res["security"], indent=2))
        return
    tok_name = "bytes/4 estimate"
    if a.tokenizer:
        from tokenizers import Tokenizer
        _TOK = Tokenizer.from_file(a.tokenizer)
        tok_name = "Claude tokenizer from anthropic==0.18.1 (legacy; ratios matter, not absolute counts)"
    res = {"generated": time.strftime("%Y-%m-%d"), "tokenizer": tok_name, "assumptions": ASSUME,
           "wire": wire_bytes(), "handshake": {"axl_ik_hello": axl_handshake(), "tls13": tls_handshake()},
           "security": security_modes(),
           "catalog": catalog(), "workflow": workflow(), "acoustic": acoustic()}
    with open(a.out, "w") as f:
        json.dump(res, f, indent=2)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
