"""Month-end bookkeeping in one Volmandaat plan: dry run, exactly-once run, and sentences for people.

An accounting agent books 50 Peppol purchase invoices of a retail client. Instead of 101 tool calls
through the model, it sends one plan. The ledger checks every step against the agent's signed
capability (amounts up to EUR 5,000) and returns only a summary.

    cd python && PYTHONPATH=. python examples/plan_demo.py

Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import sys
import time

from volmandaat import message as m
from volmandaat.bridge import ToolHost
from volmandaat.explain import catalog_text, explain
from volmandaat.token import Signer, issue

sys.stdout.reconfigure(errors="replace")  # a Windows console that cannot show "→" must not stop the demo

owner, ledger_id, agent = Signer(), Signer(), Signer()
host = ToolHost(ledger_id, owner.public, name="books")

INVOICES = [{"nr": f"2026-{1000 + i}", "net": round(40 + i * 13.37, 2), "vat_rate": [21, 6, 12, 0][i % 4]}
            for i in range(50)]
BOOKED = []


def book(a):
    BOOKED.append(a)
    return {"booking": 88000 + len(BOOKED)}


host.add_tool("inv.list", "List open purchase invoices received via Peppol.", "{period: text<7..7>}",
              lambda a: {"items": INVOICES, "count": len(INVOICES)})
host.add_tool("inv.vat_check", "Check a Belgian VAT rate.", "{net: num<0..>, vat_rate: 0|6|12|21}",
              lambda a: {"ok": True, "vat": round(a["net"] * a["vat_rate"] / 100, 2)})
host.add_tool("ledger.book", "Book an invoice.", "{nr: text<1..30>, amount: num<0..>, vat_rate: 0|6|12|21}", book)

# the owner gives the agent a right for these tools only, amounts up to EUR 5,000, valid one hour
tok = issue(owner, agent.public, "*", ["call", "discover"], time.time() + 3600,
            lim={"amount": [0, 5000]}, rsc=ledger_id.public)
cap = {"chain": ["b64:" + m.b64e(tok)]}


class Conn:  # in a real deployment this is an encrypted Noise channel (see lamp_demo.py)
    peer_key = agent.public


def send(msg):
    wire = m.to_binary(msg)
    print(f"  agent -> books  {len(wire):4d} bytes | {explain(msg, 'nl')}")
    reply = host.handle(Conn(), m.from_binary(wire))
    print(f"  books -> agent  {len(m.to_binary(reply)):4d} bytes | {explain(reply, 'nl')}")
    return reply


print("What the model sees of the tools (model view):")
items = host.handle(Conn(), {"v": 1, "op": "discover", "id": 1, "cap": cap})["res"]["items"]
print("  " + catalog_text(items).replace("\n", "\n  "))

plan = {"steps": [
    {"to": "inv.list", "args": {"period": "2026-11"}, "as": "inv"},
    {"to": "inv.vat_check", "each": "@inv.items", "args": {"net": "@item.net", "vat_rate": "@item.vat_rate"}},
    {"to": "ledger.book", "each": "@inv.items",
     "args": {"nr": "@item.nr", "amount": "@item.net", "vat_rate": "@item.vat_rate"}, "as": "bk"}],
    "return": {"count": "@inv.count", "last": "@bk.49.booking"}}

print("\n1. Dry run: check rights and arguments, run nothing")
send({"v": 1, "op": "call", "id": 2, "to": "axl.plan", "cap": cap, "args": plan, "meta": {"dry": True}})
print(f"  booked so far: {len(BOOKED)}")

print("\n2. Run once, with an idempotency key")
send({"v": 1, "op": "call", "id": 3, "to": "axl.plan", "cap": cap, "args": plan, "meta": {"idem": "2026-11"}})
print(f"  booked so far: {len(BOOKED)} (101 checked calls on the ledger, 1 message from the agent)")

print("\n3. The network dropped the answer; the agent retries with the same key")
send({"v": 1, "op": "call", "id": 4, "to": "axl.plan", "cap": cap, "args": plan, "meta": {"idem": "2026-11"}})
print(f"  booked so far: {len(BOOKED)} (nothing booked twice)")

print("\n4. An amount above the signed limit is refused by the ledger itself")
send({"v": 1, "op": "call", "id": 5, "to": "ledger.book", "cap": cap,
      "args": {"nr": "2026-9999", "amount": 9000, "vat_rate": 21}})
