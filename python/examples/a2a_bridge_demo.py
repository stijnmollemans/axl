"""Demo: the A2A <-> Volmandaat bridge in both directions.

Part 1  Volmandaat -> A2A.  A bookkeeping service and a warehouse robot speak Volmandaat. A2aServer makes them
        one A2A agent. Any A2A client (here: volmandaat.a2a.A2aClient, the official a2a-sdk works too)
        books a Belgian invoice. The finance key may not touch the robot, and the robot refuses
        moves its capability token does not allow, even though the A2A caller asked.
Part 2  A2A -> Volmandaat.  A2aGateway turns that A2A agent back into Volmandaat tools. A Volmandaat agent calls
        them over an encrypted, mutually authenticated channel with a token from the owner.

Run:  cd python && PYTHONPATH=. python examples/a2a_bridge_demo.py

Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import itertools
import json
import os
import sys
import tempfile
import time
from decimal import Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from volmandaat import message as m  # noqa: E402
from volmandaat.a2a import A2aClient, A2aGateway, A2aServer  # noqa: E402
from volmandaat.bridge import AuditLog, DeviceBridge, Peer, Pins, ToolHost, verify_audit  # noqa: E402
from volmandaat.link import Server, connect  # noqa: E402
from volmandaat.noise import KeyPair  # noqa: E402
from volmandaat.token import Signer, issue  # noqa: E402


def ogm(n):
    """Belgian structured communication (+++xxx/xxxx/xxxxx+++), check digits mod 97."""
    base = f"{n:010d}"
    chk = int(base) % 97 or 97
    s = base + f"{chk:02d}"
    return f"+++{s[:3]}/{s[3:7]}/{s[7:]}+++"


_invoice_no = itertools.count(2026000178)


def book_invoice(args):
    net = Decimal(args["net_eur"])
    rate = Decimal(args["vat_pct"])
    vat = (net * rate / 100).quantize(Decimal("0.01"))
    return {"customer": args["customer"], "net_eur": str(net), "vat_eur": str(vat),
            "total_eur": str(net + vat), "ogm": ogm(next(_invoice_no))}


def main():
    tmp = tempfile.mkdtemp()
    owner = Signer()                                   # the firm that owns all devices

    # two Volmandaat devices: bookkeeping and a robot arm
    books_id, books_dh = Signer(), KeyPair()
    books = ToolHost(books_id, owner.public)
    books.add_tool("invoice.book", "Book a sales invoice with Belgian VAT (0, 6, 12 or 21 %).",
                   "{customer: text<1..100>, net_eur: text<1..20>, vat_pct: int<0..21>}", book_invoice)
    arm_id, arm_dh = Signer(), KeyPair()
    arm = ToolHost(arm_id, owner.public)
    arm.add_tool("arm.move", "Move the arm (mm).", "{x: int<0..500>, z: int<0..300>}",
                 lambda a: dict(a, moved=True))

    with Server("127.0.0.1", 0, books_id, books_dh, books.handle) as s1, \
         Server("127.0.0.1", 0, arm_id, arm_dh, arm.handle) as s2:
        print("Part 1: Volmandaat devices as one A2A agent\n")
        me, dh = Signer(), KeyPair()                   # the bridge's own Volmandaat identity
        exp = time.time() + 3600
        t_books = issue(owner, me.public, "invoice.*", ["call"], exp, lim={"vat_pct": [0, 21]}, rsc=books_id.public)
        t_arm = issue(owner, me.public, "arm.*", ["call"], exp, lim={"z": [0, 200]}, rsc=arm_id.public)
        bridge = DeviceBridge([
            Peer("books", lambda: connect(*s1.address, me, dh, expect_peer=books_id.public), [[t_books]]),
            Peer("robot", lambda: connect(*s2.address, me, dh, expect_peer=arm_id.public), [[t_arm]]),
        ])
        for e in bridge.survey():                      # strict by default: a person reviews and approves
            bridge.pins.approve(e["full"], e["hash"])
        print("  approved by a person: " + ", ".join(e["full"] for e in bridge.survey()) + "\n")
        srv = A2aServer(bridge, {"finance-key": ["books__*"], "ops-key": ["robot__*"]},
                        name="Warehouse and bookkeeping", audit=AuditLog(os.path.join(tmp, "a2a.jsonl")))
        srv.serve()
        base = srv.url.rsplit("/a2a", 1)[0]
        try:
            fin = A2aClient(base, bearer="finance-key")
            card = fin.fetch_card()
            print(f"  Agent Card: {card['name']}, skills: {[s['id'] for s in card['skills']]}")

            def send(client, skill, args):
                t = client.send_message([{"data": {"skill": skill, "arguments": args}}])["task"]
                art = t["artifacts"][0]["parts"][0].get("data") if t.get("artifacts") else None
                why = (t["status"].get("message") or {}).get("parts", [{}])[0].get("text", "")
                print(f"  {skill:18} {json.dumps(args):60} -> {t['status']['state'][11:]:9} {art or why}")

            send(fin, "books__invoice_book", {"customer": "Bakkerij Peeters BV", "net_eur": "1250.00", "vat_pct": 21})
            send(fin, "robot__arm_move", {"x": 10, "z": 100})          # finance key: not allowed
            ops = A2aClient(base, bearer="ops-key")
            send(ops, "robot__arm_move", {"x": 10, "z": 150})
            send(ops, "robot__arm_move", {"x": 10, "z": 250})          # token on the device: z <= 200

            print("\nPart 2: the same A2A agent as Volmandaat tools\n")
            gw_id, gw_dh, agent = Signer(), KeyPair(), Signer()
            gw = A2aGateway({"wh": A2aClient(base, bearer="finance-key")}, gw_id, owner.public,
                            pins=Pins(os.path.join(tmp, "pins.json")), audit=AuditLog(os.path.join(tmp, "gw.jsonl")))
            for name, t in gw.tools.items():           # the owner reviews the remote skills once
                if t.blocked:
                    gw.approve(name)
            with Server("127.0.0.1", 0, gw_id, gw_dh, gw.handle) as s3:
                conn = connect(*s3.address, agent, KeyPair(), pattern="XX", expect_peer=gw_id.public)
                tok = issue(owner, agent.public, "a2a.wh.books__*", ["call"], exp, rsc=gw_id.public)
                cap = {"chain": ["b64:" + m.b64e(tok)]}
                items = conn.request({"v": 1, "op": "discover", "id": conn.next_id(), "cap": cap})["res"]["items"]
                print("  tools:", ", ".join(i["name"] for i in items))
                r = conn.request({"v": 1, "op": "call", "id": conn.next_id(), "to": "a2a.wh.books__invoice_book",
                                  "cap": cap, "args": {"data": {"customer": "Garage Janssens", "net_eur": "80.00",
                                                                "vat_pct": 6}}})
                print(f"  a2a.wh.books__invoice_book -> {r['op']}: {m.dump_text(r.get('res') or r.get('err'))[:120]}")
                r = conn.request({"v": 1, "op": "call", "id": conn.next_id(), "to": "a2a.wh.robot__arm_move",
                                  "cap": cap, "args": {"data": {"x": 1, "z": 1}}})
                print(f"  a2a.wh.robot__arm_move     -> {r['op']}: {r['err']['code']} (token scope)")
                conn.close()
            for path in ("a2a.jsonl", "gw.jsonl"):
                ok, n, _ = verify_audit(os.path.join(tmp, path))
                print(f"\n  audit {path}: {n} records, hash chain {'intact' if ok else 'BROKEN'}", end="")
            print()
        finally:
            srv.close()


if __name__ == "__main__":
    main()
