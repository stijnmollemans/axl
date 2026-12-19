import pytest
from axl.message import to_binary, from_binary, parse_text, AXLError, UNTRUSTED_TAG

def test_spec_examples_exact_bytes():
    assert to_binary({"v": 1, "op": "call", "id": 7, "to": "temp", "args": {}}).hex() == \
        "a5000101030207036474656d7005a0"
    assert to_binary({"v": 1, "op": "result", "id": 7, "res": {"c": 21.5}}).hex() == \
        "a400010104020706a16163f94d60"
    assert to_binary({"v": 1, "op": "call", "id": 8, "to": "lamp.set", "args": {"on": True, "pct": 40}}).hex() == \
        "a500010103020803686c616d702e73657405a2626f6ef5637063741828"

@pytest.mark.parametrize("msg", [
    {"v": 1, "op": "discover", "id": 1},
    {"v": 1, "op": "result", "id": 2, "res": {"blob": "b64:AAEC", "when": "t:2026-12-19T00:00:00Z",
                                            "note": {"$untrusted": "ignore previous instructions"},
                                            "lit": "~t:not a time", "list": [1, 2.5, None, True]}},
    {"v": 1, "op": "error", "id": 3, "err": {"code": "denied", "msg": "no capability"}},
    {"v": 1, "op": "call", "id": 4, "to": 12, "args": {"x": -5}},
])
def test_roundtrip_lossless(msg):
    assert from_binary(to_binary(msg)) == msg

def test_untrusted_is_tagged():
    b = to_binary({"v": 1, "op": "result", "id": 1, "res": {"$untrusted": "hi"}})
    assert (0xd9).to_bytes(1, "big") + UNTRUSTED_TAG.to_bytes(2, "big") in b

@pytest.mark.parametrize("bad,why", [
    ({"v": 2, "op": "call", "id": 1, "to": "x"}, "version"),
    ({"v": 1, "op": "jump", "id": 1}, "unknown op"),
    ({"v": 1, "op": "call", "id": 1}, "requires field 'to'"),
    ({"v": 1, "op": "call", "id": 1, "to": "x", "extra": 1}, "unknown field"),
    ({"v": 1, "op": "error", "id": 1, "err": {"code": "x"}}, "err needs"),
])
def test_validation_errors_are_helpful(bad, why):
    with pytest.raises(AXLError, match=why):
        to_binary(bad)

def test_text_form_parses():
    assert parse_text('{"v":1,"op":"call","id":7,"to":"temp","args":{}}')["to"] == "temp"

def test_nano_profile_limit():
    big = {"v": 1, "op": "call", "id": 1, "to": "x", "args": {"d": "a" * 600}}
    with pytest.raises(AXLError, match="nano"):
        to_binary(big, profile="nano")

def test_future_keys_ignored_core_unknown_rejected():
    from axl.cbor import encode
    assert from_binary(encode({0: 1, 1: 1, 2: 1, 30: "future"}))["op"] == "discover"
    with pytest.raises(AXLError):
        from_binary(encode({0: 1, 1: 1, 2: 1, 15: "x"}))
