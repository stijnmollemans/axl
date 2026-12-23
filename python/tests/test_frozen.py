"""What SPEC §10 fixes from 1.0 on, held against bytes that 1.0 wrote on 2026-12-22.

data/frozen-1.0.json is never written again. A change that makes a test here fail breaks devices
that are already in use: it needs a new major version, not a new file."""
import json
import os

import pytest

from volmandaat import guard, message as m, noise, token
from volmandaat.__main__ import ERRORS
from volmandaat.noise import Handshake, KeyPair

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "frozen-1.0.json"), encoding="utf-8") as f:
    OLD = json.load(f)
KEY = {k: bytes.fromhex(v) for k, v in OLD["keys"].items()}
CHAIN = [bytes.fromhex(t) for t in OLD["chain"]]
TO, ARGS, NOW = OLD["call"]["to"], OLD["call"]["args"], OLD["now"]


@pytest.mark.parametrize("old", OLD["messages"], ids=lambda o: f'{o["text"]["op"]}-{o["text"]["id"]}')
def test_a_message_of_1_0_has_the_same_bytes_and_the_same_text(old):
    raw = bytes.fromhex(old["hex"])
    assert m.to_binary(old["text"]) == raw
    assert m.to_binary(m.from_binary(raw)) == raw
    assert json.loads(m.dump_text(m.from_binary(raw))) == old["text"]


def test_the_verbs_and_error_codes_of_1_0_are_still_there():
    assert {op: m.OP_CODE[op] for op in OLD["ops"]} == OLD["ops"]
    assert set(OLD["errors"]) <= set(ERRORS)


def test_a_right_of_1_0_still_allows_and_refuses_the_same():
    def verify(args, now=NOW, holder="sub"):
        token.verify_chain(CHAIN, KEY["owner"], KEY[holder], "call", TO, args, now=now, verifier=KEY["device"],
                           terms=True)

    verify(ARGS)
    for bad in (dict(args={**ARGS, "eur": 501}), dict(args=ARGS, now=NOW + 1800), dict(args=ARGS, holder="agent")):
        with pytest.raises(token.TokenError):
            verify(**bad)
    terms = token.chain_terms(CHAIN)
    assert [t["bud"] for t in terms] == [{"n": 5, "sum": {"eur": 1000}, "per": 86400}, {"sum": {"eur": 500}, "per": "month"}]
    (keys, need, _), = guard.approvals_wanted(terms, ARGS)
    assert set(keys) == {KEY["boss"], KEY["deputy"]} and need == 2
    assert guard.approvals_wanted(terms, {**ARGS, "eur": 100}) == []


def test_an_approval_a_receipt_and_a_withdrawal_of_1_0_still_count():
    for raw, who in zip(OLD["approvals"], ("boss", "deputy")):
        body = guard.open_approval(bytes.fromhex(raw))
        assert body["k"] == KEY[who] and body["act"] == guard.act_hash(TO, ARGS)
        assert body["aud"] == KEY["sub"] and body["rsc"] == KEY["device"]
    receipt = bytes.fromhex(OLD["receipt"])
    assert guard.verify_receipt(receipt, KEY["device"], TO, ARGS, OLD["result"], KEY["sub"])["t"] == NOW
    with pytest.raises(guard.GuardError):
        guard.verify_receipt(receipt, KEY["device"], TO, {**ARGS, "eur": 251}, OLD["result"])
    gone = guard.Revocations(clock=lambda: NOW)
    assert not gone.hit(CHAIN)
    gone.add(bytes.fromhex(OLD["withdrawal"]), CHAIN, KEY["owner"], KEY["device"])
    assert gone.hit(CHAIN) and not gone.hit(CHAIN[:1])


@pytest.mark.parametrize("old", OLD["channels"], ids=lambda o: o["pattern"])
def test_a_handshake_of_1_0_gives_the_same_bytes_and_keys(old):
    pattern, raw = old["pattern"], {k: bytes.fromhex(old[k]) if old[k] else None for k in ("si", "sr", "ei", "er", "psk")}
    kem = None
    if old["kem"]:
        kyber = pytest.importorskip("kyber_py.ml_kem").ML_KEM_768
        kem_seed, chosen = map(bytes.fromhex, old["kem"])
        kem = {"seed": kem_seed, "encaps": lambda pk: kyber._encaps_internal(pk, chosen)}
        if not noise.hybrid_available():
            pytest.skip("this cryptography has no ML-KEM")
    si, sr, ei, er = (KeyPair(raw[k]) if raw[k] else None for k in ("si", "sr", "ei", "er"))
    pre_i, pre_r, steps = noise.PATTERNS[pattern]
    more = dict(psk=raw["psk"], _kem=kem, resume=True)
    a = Handshake(pattern, True, s=si, rs=sr.public if pre_r else None, _e=ei, **more)
    b = Handshake(pattern, False, s=sr, rs=si.public if pre_i else None, _e=er, **more)
    assert len(steps) == len(old["handshake"])
    for k, wire in enumerate(old["handshake"]):
        writer, reader = (a, b) if k % 2 == 0 else (b, a)
        assert writer.write(bytes([k]) * k).hex() == wire
        assert reader.read(bytes.fromhex(wire)) == bytes([k]) * k
    ta, tb = a.result, b.result
    assert ta.handshake_hash.hex() == tb.handshake_hash.hex() == old["hash"]
    assert [x.hex() for x in ta.take_ticket()] == [x.hex() for x in tb.take_ticket()] == old["ticket"]
    assert tb.decrypt(bytes.fromhex(old["packets"][0])) == b"from the initiator"
    assert ta.decrypt(bytes.fromhex(old["packets"][1])) == b"from the responder"
