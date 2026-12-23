"""Volmandaat in forty lines: a device with one tool, a signed right, and an agent that uses it.

    cd python && PYTHONPATH=. python examples/quickstart.py

Both ends run in this one program, over a real encrypted channel on 127.0.0.1. On a real
installation the first half runs on the device or service and the second half next to the agent.
The steps are explained in docs/quickstart.md.

Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import sys
import time

from volmandaat import message as m
from volmandaat.bridge import ToolHost
from volmandaat.explain import explain
from volmandaat.link import connect, serve
from volmandaat.noise import KeyPair
from volmandaat.token import Signer, issue

sys.stdout.reconfigure(errors="replace")  # a Windows console that cannot show "→" must not stop the example

# --- three parties, each with its own signing key -------------------------------------------
owner, device, agent = Signer(), Signer(), Signer()

# --- the device: one tool, described by a schema, behind the owner's rights ------------------
state = {"on": False, "pct": 0}


def lamp_set(args):
    state.update(args)
    return dict(state)


host = ToolHost(device, owner.public, name="lamp")
host.add_tool("lamp.set", "Switch the lamp and set its brightness.", "{on?: bool, pct?: int<0..100>}", lamp_set)
server = serve("127.0.0.1", 0, device, KeyPair(), host.handle)

# --- the owner: one right for this agent on this device, up to 60 %, for one hour -------------
token = issue(owner, agent.public, "lamp.*", ["call", "discover"], time.time() + 3600,
              lim={"pct": [0, 60]}, rsc=device.public)
cap = {"chain": ["b64:" + m.b64e(token)]}

# --- the agent: open the channel (the device must prove it holds `device`), then call ---------
conn = connect("127.0.0.1", server.address[1], agent, static=KeyPair(), expect_peer=device.public)


def call(to, args, **meta):
    msg = {"v": 1, "op": "call", "id": conn.next_id(), "to": to, "args": args, "cap": cap}
    if meta:
        msg["meta"] = meta
    reply = conn.request(msg)
    print(f"{explain(msg):60} -> {explain(reply)}")
    return reply


call("lamp.set", {"on": True, "pct": 40})                 # allowed
call("lamp.set", {"pct": 90})                             # refused by the device: outside the right
call("lamp.set", {"on": False}, dry=True)                 # checked, not run
call("axl.plan", {"steps": [{"to": "lamp.set", "args": {"pct": 10}},
                            {"to": "lamp.set", "args": {"pct": 30}, "as": "last"}],
                  "return": {"pct": "@last.pct"}}, idem="evening-1")   # two steps, one message, at most once
conn.close()
server.close()
