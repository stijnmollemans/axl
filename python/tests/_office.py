"""Helpers shared by the office tests: a door in memory and a caller with a capability."""
import os
import time

from volmandaat import message as m
from volmandaat.bridge import ToolHost
from volmandaat.token import Signer, issue

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def sample(name="invoice-be.xml"):
    with open(os.path.join(DATA, name), "rb") as f:
        return f.read()


class _Conn:
    def __init__(self, peer_key):
        self.peer_key = peer_key


class Caller:
    """Sends calls to a host through the binary form, as a peer with one capability."""

    def __init__(self, host, owner, to="*", agent=None):
        self.host, self.agent = host, agent or Signer()
        self.conn, self.next_id, self.bytes = _Conn(self.agent.public), 0, 0
        token = issue(owner, self.agent.public, to, ["call", "discover"], int(time.time()) + 3600,
                      rsc=host.signer.public)
        self.cap = {"chain": ["b64:" + m.b64e(token)]}

    def call(self, to, args=None, meta=None):
        self.next_id += 1
        msg = {"v": 1, "op": "call", "id": self.next_id, "to": to, "args": args or {}, "cap": self.cap}
        if meta:
            msg["meta"] = meta
        wire = m.to_binary(msg)
        back = m.to_binary(self.host.handle(self.conn, m.from_binary(wire)))
        self.bytes += len(wire) + len(back)
        return m.from_binary(back)

    def res(self, to, args=None, meta=None):
        r = self.call(to, args, meta)
        assert r["op"] == "result", r
        return r["res"]

    def err(self, to, args=None, meta=None):
        r = self.call(to, args, meta)
        assert r["op"] == "error", r
        return r["err"]


def door(name="office"):
    owner, device = Signer(), Signer()
    return ToolHost(device, owner.public, name=name), owner
