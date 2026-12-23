import pytest
from volmandaat.token import Signer, issue, verify_chain, TokenError
from volmandaat.noise import Handshake, KeyPair
from volmandaat.session import Session, frame, unframe
from volmandaat.message import VolmandaatError

NOW = 1_800_000_000

def test_delegation_chain():
    owner, agent, sub = Signer(), Signer(), Signer()
    root = issue(owner, agent.public, "lamp.*", ["call", "sub"], NOW + 3600, lim={"pct": [0, 100]})
    leaf = issue(agent, sub.public, "lamp.set", ["call"], NOW + 600, lim={"pct": [0, 60]}, parent=root)
    verify_chain([root, leaf], owner.public, sub.public, "call", "lamp.set", {"pct": 40}, now=NOW)
    with pytest.raises(TokenError, match="outside"):
        verify_chain([root, leaf], owner.public, sub.public, "call", "lamp.set", {"pct": 90}, now=NOW)
    with pytest.raises(TokenError, match="not allowed"):
        verify_chain([root, leaf], owner.public, sub.public, "sub", "lamp.set", now=NOW)
    with pytest.raises(TokenError, match="not addressed"):
        verify_chain([root, leaf], owner.public, agent.public, "call", "lamp.set", now=NOW)
    with pytest.raises(TokenError, match="time"):
        verify_chain([root, leaf], owner.public, sub.public, "call", "lamp.set", now=NOW + 7200)

def test_delegation_cannot_widen():
    owner, agent, sub = Signer(), Signer(), Signer()
    root = issue(owner, agent.public, "lamp.set", ["call"], NOW + 3600)
    wide = issue(agent, sub.public, "lamp.*", ["call"], NOW + 600, parent=root)
    with pytest.raises(TokenError, match="widens target"):
        verify_chain([root, wide], owner.public, sub.public, "call", "lamp.set", now=NOW)
    forged = issue(sub, sub.public, "lamp.set", ["call"], NOW + 600, parent=root)
    with pytest.raises(TokenError, match="previous holder"):
        verify_chain([root, forged], owner.public, sub.public, "call", "lamp.set", now=NOW)

def _channel():
    srv = KeyPair()
    i = Handshake("IK", True, s=KeyPair(), rs=srv.public)
    r = Handshake("IK", False, s=srv)
    r.read(i.write())
    i.read(r.write())
    return i.result, r.result

def test_session_hello_binds_identity_and_messages_flow():
    ti, tr = _channel()
    agent, lamp = Session(ti, Signer()), Session(tr, Signer())
    lamp.accept_hello(lamp.open(agent.seal(agent.hello())))
    assert lamp.peer_key == agent.signer.public
    req = {"v": 1, "op": "call", "id": agent.next_id(), "to": "lamp.set", "args": {"on": True}}
    assert lamp.open(agent.seal(req)) == req

def test_hello_from_other_channel_rejected():
    """A MITM relaying a hello signed for a different channel is caught."""
    ti1, _ = _channel()
    ti2, tr2 = _channel()
    victim = Session(ti1, Signer())
    stolen = victim.hello()
    with pytest.raises(VolmandaatError, match="does not match"):
        Session(tr2, Signer()).accept_hello(stolen)

def test_framing():
    buf = frame(b"abc") + frame(b"de")[:3]
    msg, rest = unframe(buf)
    assert msg == b"abc" and unframe(rest) == (None, rest)
