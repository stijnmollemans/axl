"""Demo: an AI agent controls a lamp over UDP with Volmandaat.

The agent knows the lamp's static key (from a QR code, say), so it uses Noise IK.
UDP can lose or reorder packets, so after the handshake both sides switch to
datagram mode (explicit counter + replay window).
Run:  PYTHONPATH=. python examples/lamp_demo.py
"""
import socket
import threading
import time

from volmandaat import message as m
from volmandaat.noise import Handshake, KeyPair
from volmandaat.session import Session, accept_early
from volmandaat.token import Signer, TokenError, issue, token_hash, verify_chain

OWNER = Signer()                       # the lamp's owner
LAMP_DH, LAMP_ID = KeyPair(), Signer()
AGENT_DH, AGENT_ID = KeyPair(), Signer()
LAMP_ARGS = {"on": bool, "pct": int}   # the only arguments lamp.set accepts
state = {"on": False, "pct": 0}


def handle(sess, msg, cache):
    if msg["op"] != "call" or msg.get("to") != "lamp.set":
        raise m.VolmandaatError("unknown tool")
    args = msg.get("args", {})
    if any(k not in LAMP_ARGS or type(v) is not LAMP_ARGS[k] for k, v in args.items()):
        raise m.VolmandaatError("lamp.set takes on: bool, pct: int")
    cap = msg.get("cap", {})
    if "chain" in cap:                                  # full tokens: verify, then cache by hash
        chain = [m.b64d(c[4:]) for c in cap["chain"]]
    else:                                               # later calls send only the 32-byte hash
        chain = cache.get(m.b64d(cap.get("h", "b64:")[4:]))
        if chain is None:
            raise TokenError("unknown capability hash; send the full chain")
    verify_chain(chain, OWNER.public, sess.peer_key, "call", "lamp.set", args, verifier=LAMP_ID.public)
    cache[token_hash(chain[-1])] = chain
    state.update(args)
    return dict(state)


def lamp(sock):
    data, addr = sock.recvfrom(1232)
    hs = Handshake("IK", False, s=LAMP_DH)
    accept_early(hs.read(data), "nano")                 # only hello/discover may ride in 0-RTT
    sock.sendto(hs.write(b""), addr)
    sess = Session(hs.result.datagram(), LAMP_ID, profile="nano")
    cache = {}
    while True:
        data, addr = sock.recvfrom(1232)
        try:
            msg = sess.open(data)
        except Exception:
            continue                                    # drop forged, replayed or broken packets
        if msg["op"] == "hello":
            try:
                sess.accept_hello(msg)
                sock.sendto(sess.seal(sess.hello()), addr)
            except Exception:
                pass
            continue
        try:
            out = {"v": 1, "op": "result", "id": msg["id"], "res": handle(sess, msg, cache)}
        except Exception as e:                          # never crash on one bad request
            out = {"v": 1, "op": "error", "id": msg["id"], "err": {"code": "denied", "msg": str(e)}}
        sock.sendto(sess.seal(out), addr)
        if msg["id"] >= 4:
            return


def agent(port):
    dst = ("127.0.0.1", port)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(2)
    hs = Handshake("IK", True, s=AGENT_DH, rs=LAMP_DH.public)
    sock.sendto(hs.write(m.to_binary({"v": 1, "op": "hello", "id": 0})), dst)
    hs.read(sock.recvfrom(1232)[0])
    sess = Session(hs.result.datagram(), AGENT_ID, profile="nano")
    sock.sendto(sess.seal(sess.hello()), dst)
    sess.accept_hello(sess.open(sock.recvfrom(1232)[0]))   # lamp proves its identity too

    token = issue(OWNER, AGENT_ID.public, "lamp.*", ["call"], time.time() + 3600,
                  lim={"pct": [0, 60]}, rsc=LAMP_ID.public)
    full = {"chain": ["b64:" + m.b64e(token)]}
    short = {"h": "b64:" + m.b64e(token_hash(token))}
    for args, cap in (({"on": True, "pct": 40}, full), ({"pct": 90}, short), ({"pct": 10}, short)):
        req = {"v": 1, "op": "call", "id": sess.next_id() + 1, "to": "lamp.set", "args": args, "cap": cap}
        wire = sess.seal(req)
        sock.sendto(wire, dst)
        resp = sess.open(sock.recvfrom(1232)[0])
        print(f"agent -> lamp {m.dump_text(args):24} {len(wire):3} bytes on the wire | "
              f"lamp says: {m.dump_text(resp.get('res') or resp['err'])}")


if __name__ == "__main__":
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    threading.Thread(target=lamp, args=(s,), daemon=True).start()
    agent(s.getsockname()[1])
