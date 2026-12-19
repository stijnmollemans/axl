"""Write seed corpora for the libFuzzer targets in c/fuzz/ (run from the repo root:
PYTHONPATH=python python c/fuzz/gen_seeds.py c/fuzz/corpus). Seeds come from the
Python reference, so the fuzzers start from valid messages, tokens and handshakes."""
import os
import struct
import sys

from axl import cbor
from axl.message import to_binary, b64e
from axl.token import Signer, issue
from axl import noise

out = sys.argv[1] if len(sys.argv) > 1 else "c/fuzz/corpus"


def put(target, name, data):
    d = os.path.join(out, target)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, name), "wb") as f:
        f.write(data)


msgs = [
    {"v": 1, "op": "hello", "id": 0, "ext": {"key": "b64:" + b64e(b"\x01" * 32), "sig": "b64:" + b64e(b"\x02" * 64)}},
    {"v": 1, "op": "discover", "id": 1},
    {"v": 1, "op": "call", "id": 7, "to": "lamp.set", "args": {"on": True, "level": 0.5}},
    {"v": 1, "op": "call", "id": 8, "to": "bank.pay", "args": {"amount": 10}, "cap": {"chain": ["b64:" + b64e(b"x" * 40)]},
     "meta": {"idem": "k1", "dry": True}},
    {"v": 1, "op": "result", "id": 7, "res": {"ok": True, "items": [1, -2, 3.25, None, "t"]}},
    {"v": 1, "op": "error", "id": 7, "err": {"code": "denied", "msg": "no"}},
    {"v": 1, "op": "delegate", "id": 9, "cap": {"h": "abc"}},
]
for i, m in enumerate(msgs):
    b = to_binary(m)
    put("msg", f"m{i}", b)
    put("cbor", f"m{i}", b)
put("cbor", "nested", cbor.encode([[[[{"a": [1.5, b"\x00", cbor.Tag(1, 1700000000)]}]]]]))

seed = lambda i: bytes([0x30 + i]) * 32
keys = [Signer(seed(i)) for i in range(9)]
args = cbor.encode({"amount": 50, "level": 0.5})
for n in (1, 2, 3):
    chain, parent = [], None
    for i in range(n):
        lim = {"amount": [0, 100 - i]}
        tok = issue(keys[i], keys[i + 1].public, "lamp.*" if i == 0 else "lamp.set", ["call", "describe"],
                    2000000000 - i, lim=lim, parent=parent, nonce=False)
        chain.append(tok)
        parent = tok
    # signed-token harness: unsigned bodies, harness signs with key i
    body = b""
    for t in chain:
        d = cbor.decode(t)
        del d["sig"]
        e = cbor.encode(d)
        body += struct.pack(">H", len(e)) + e
    # header: chain length - 1, op 3 (call), target 0 ("lamp.set")
    put("token_signed", f"chain{n}", bytes([n - 1, 3, 0]) + body + args)
    raw = b"".join(struct.pack(">H", len(t)) + t for t in chain)
    put("token", f"chain{n}", keys[0].public + keys[n].public + b"\x03" + raw + args)

# Noise: first handshake messages for each pattern, written by an initiator
s = noise.KeyPair(bytes([9]) * 32)
r = noise.KeyPair(bytes([7]) * 32)
for idx, pat in enumerate(["N", "K", "NN", "KK", "IK", "XX"]):
    try:
        hs = noise.Handshake(pat, True, s=s, rs=r.public)
    except TypeError:
        continue
    m1 = hs.write(b"hi")
    put("noise", f"{pat}_m1", bytes([idx]) + m1)
put("noise", "dgram", bytes([12]) + struct.pack(">H", 30) + b"\x00" * 8 + b"\x11" * 22)
put("noise", "stream", bytes([13]) + b"\x01" * 40)

# ---- Pico (SPEC 5.7): fuzz_pico.c uses the key 0x11.., the label 1..8 and the gateway bytes 0x22.. ----
from axl import pico

p_kid, p_key = bytes(range(1, 9)), b"\x11" * 32
p_gw, p_dev = pico.Pico.gateway(p_kid, p_key), pico.Pico.device(p_kid, p_key, 3)
p_open = p_gw.open(b"\x22" * 8)
p_accept = p_dev.accept(p_open)
p_gw.finish(p_accept)
put("pico", "open", b"\x00" + p_open)
put("pico", "accept", b"\x01" + p_accept)
for i, msg in enumerate([{"v": 1, "op": "call", "id": 1, "to": "t"},
                         {"v": 1, "op": "call", "id": 2, "to": "a", "args": {"c": -150}},
                         {"v": 1, "op": "call", "id": 3, "to": "a", "args": {"c": 1.5, "x": [1, "t"]}},
                         {"v": 1, "op": "discover", "id": 4},
                         {"v": 1, "op": "result", "id": 5, "res": {"c": -187, "door": 0}}]):
    b = to_binary(msg, "pico")
    put("pico", f"msg{i}", b"\x03" + b)
    put("pico", f"pkt{i}", b"\x02" + p_gw.seal(b))

