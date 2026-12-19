"""Demo: an AI agent controls a lamp over UDP with AXL.

The agent knows the lamp's static key (from a QR code, say), so it uses Noise IK:
its first packet already carries an encrypted, authenticated AXL request.
Run:  python examples/lamp_demo.py
"""
import socket
import threading
import time

from axl.noise import Handshake, KeyPair
from axl.session import Session
from axl.token import Signer, issue, verify_chain, token_hash, TokenError
from axl import message as m

OWNER = Signer()           # the lamp's owner
LAMP_DH, LAMP_ID = KeyPair(), Signer()
AGENT_DH, AGENT_ID = KeyPair(), Signer()
state = {"on": False, "pct": 0}


def lamp(sock):
    data, addr = sock.recvfrom(1232)
    hs = Handshake("IK", False, s=LAMP_DH)
    hello = m.from_binary(hs.read(data))                 # 0-RTT: hello rides in message 1
    reply = hs.write(b"")
    sess = Session(hs.result, LAMP_ID, profile="nano")
    sock.sendto(reply, addr)
    peer, cache = None, {}
    # hello's channel binding can only be checked after the handshake hash is final;
    # IK's final hash includes message 2, so the agent re-sends hello as transport data.
    while True:
        data, addr = sock.recvfrom(1232)
        msg = sess.open(data)
        if msg["op"] == "hello":
            peer = sess.accept_hello(msg)
            continue
        try:
            cap = msg.get("cap", {})
            if "chain" in cap:                      # full tokens: verify and cache by hash
                chain = [m._b64d(c[4:]) for c in cap["chain"]]
                cache[token_hash(chain[-1])] = chain
            else:                                   # later calls send only the 32-byte hash
                chain = cache[m._b64d(cap["h"][4:])]
            verify_chain(chain, OWNER.public, peer, msg["op"], msg["to"], msg.get("args"))
            state.update(msg["args"])
            out = {"v": 1, "op": "result", "id": msg["id"], "res": dict(state)}
        except (TokenError, KeyError) as e:
            out = {"v": 1, "op": "error", "id": msg["id"], "err": {"code": "denied", "msg": str(e)}}
        sock.sendto(sess.seal(out), addr)
        if msg["id"] >= 4:
            return


def agent(port):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(2)
    hs = Handshake("IK", True, s=AGENT_DH, rs=LAMP_DH.public)
    first = hs.write(m.to_binary({"v": 1, "op": "hello", "id": 0}))
    sock.sendto(first, ("127.0.0.1", port))
    hs.read(sock.recvfrom(1232)[0])
    sess = Session(hs.result, AGENT_ID, profile="nano")
    sock.sendto(sess.seal(sess.hello()), ("127.0.0.1", port))

    token = issue(OWNER, AGENT_ID.public, "lamp.*", ["call"], time.time() + 3600, lim={"pct": [0, 60]})
    full = {"chain": ["b64:" + m._b64e(token)]}
    short = {"h": "b64:" + m._b64e(token_hash(token))}
    for args, cap in (({"on": True, "pct": 40}, full), ({"pct": 90}, short), ({"pct": 10}, short)):
        req = {"v": 1, "op": "call", "id": sess.next_id() + 1, "to": "lamp.set", "args": args, "cap": cap}
        wire = sess.seal(req)
        sock.sendto(wire, ("127.0.0.1", port))
        resp = sess.open(sock.recvfrom(1232)[0])
        print(f"agent -> lamp {m.dump_text(args):24} {len(wire):3} bytes on the wire | lamp says: {m.dump_text(resp.get('res') or resp['err'])}")


if __name__ == "__main__":
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    t = threading.Thread(target=lamp, args=(s,), daemon=True)
    t.start()
    agent(s.getsockname()[1])
