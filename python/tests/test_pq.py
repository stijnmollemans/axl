"""Post-quantum mode (SPEC §5.5, §5.6): pqNoise patterns with ML-KEM-1024, ML-DSA-87 identities
and tokens, and the user's choice between classic, hybrid and pq."""
import time

import pytest

from volmandaat import noise  # noqa: E402
from volmandaat import token as tk  # noqa: E402

if not (noise.pq_available() and tk.pq_signatures_available()):
    pytest.skip("cryptography without ML-KEM and ML-DSA", allow_module_level=True)

from volmandaat import message as m  # noqa: E402
from volmandaat import security  # noqa: E402
from volmandaat.bridge import ToolHost  # noqa: E402
from volmandaat.bridge import main as bridge_main  # noqa: E402
from volmandaat.link import LinkError, connect, resolve_pattern, serve  # noqa: E402
from volmandaat.noise import (PQ_CTLEN, PQ_PUBLEN, Handshake, KemKeyPair, KeyPair, NoiseError, base_of, mode_of,  # noqa: E402
                       pattern_for)
from volmandaat.session import Session  # noqa: E402
from volmandaat.token import PQSigner, Signer, TokenError, issue, pq_id, verify_chain  # noqa: E402

PQ = ["pqNN", "pqXX", "pqIK", "pqKK"]


def pair(pattern, si=None, sr=None):
    base = base_of(pattern)
    key = KemKeyPair if mode_of(pattern) == "pq" else KeyPair
    si = si or (None if base == "NN" else key())
    sr = sr or (None if base == "NN" else key())
    i = Handshake(pattern, True, s=si, rs=sr.public if base in ("IK", "KK") else None)
    r = Handshake(pattern, False, s=sr, rs=si.public if base == "KK" else None)
    return i, r


def run(i, r, payloads=(b"", b"", b"", b"")):
    msgs, k = [], 0
    while not (i.complete and r.complete):
        a, b = (i, r) if k % 2 == 0 else (r, i)
        msg = a.write(payloads[k])
        msgs.append(msg)
        assert b.read(msg) == payloads[k]
        k += 1
    return i.result, r.result, msgs


# ---- patterns ------------------------------------------------------------------

def test_modes_and_names():
    assert [mode_of(p) for p in ("XX", "XXhfs", "pqXX")] == ["classic", "hybrid", "pq"]
    assert [base_of(p) for p in ("IK", "IKhfs", "pqIK")] == ["IK"] * 3
    assert pattern_for("KK", "pq") == "pqKK" and pattern_for("XX", "hybrid") == "XXhfs"
    assert resolve_pattern("XX", "pq") == "pqXX" and resolve_pattern("XXhfs", "classic") == "XX"
    assert resolve_pattern("pqIK") == "pqIK"
    with pytest.raises(NoiseError):
        pattern_for("K", "pq")  # one-way patterns have no post-quantum form
    with pytest.raises(NoiseError):
        pattern_for("XX", "quantum")
    with pytest.raises(LinkError):
        resolve_pattern("XY")


@pytest.mark.parametrize("pattern", PQ)
def test_pq_handshake_and_transport(pattern):
    i, r = pair(pattern)
    ti, tr, msgs = run(i, r, (b"one", b"two", b"three", b"four"))
    assert ti.handshake_hash == tr.handshake_hash and ti.mode == tr.mode == "pq"
    assert tr.decrypt(ti.encrypt(b"hello pq")) == b"hello pq"
    assert ti.decrypt(tr.encrypt(b"back")) == b"back"
    if pattern != "pqNN":
        assert ti.remote_static == tr.local_static and len(ti.remote_static) == PQ_PUBLEN
        assert tr.remote_static == ti.local_static
    assert i.e is None and r.e is None  # ephemeral keys are dropped


def test_pq_channel_carries_datagrams_once_it_exists():
    ti, tr, _ = run(*pair("pqKK"))
    assert tr.datagram().decrypt(ti.datagram().encrypt(b"dgram")) == b"dgram"


def test_pq_message_sizes():
    _, _, msgs = run(*pair("pqXX"))
    assert [len(x) for x in msgs] == [PQ_PUBLEN, PQ_CTLEN + PQ_PUBLEN + 16 + 16,
                                      PQ_CTLEN + 16 + PQ_PUBLEN + 16 + 16, PQ_CTLEN + 16 + 16]
    _, _, msgs = run(*pair("pqNN"))
    assert [len(x) for x in msgs] == [PQ_PUBLEN, PQ_CTLEN + 16]


def test_three_modes_never_mix():
    for a, b in [("pqXX", "XX"), ("pqXX", "XXhfs"), ("XX", "pqXX"), ("XXhfs", "pqXX")]:
        i = Handshake(a, True, s=KemKeyPair() if a.startswith("pq") else KeyPair())
        r = Handshake(b, False, s=KemKeyPair() if b.startswith("pq") else KeyPair())
        with pytest.raises(NoiseError):
            while not (i.complete and r.complete):
                r.read(i.write())
                i.read(r.write())
    t1, _, _ = run(*pair("pqXX"))
    t2, _, _ = run(*pair("XXhfs"))
    assert t1.handshake_hash != t2.handshake_hash


def test_key_types_are_checked():
    with pytest.raises(NoiseError, match="ML-KEM static key"):
        Handshake("pqXX", True, s=KeyPair())
    with pytest.raises(NoiseError, match="X25519 static key"):
        Handshake("XX", True, s=KemKeyPair())
    with pytest.raises(NoiseError, match="invalid ML-KEM public key"):
        Handshake("pqIK", True, s=KemKeyPair(), rs=b"\x01" * 32)
    with pytest.raises(NoiseError):
        Handshake("pqIK", True, s=KemKeyPair(), rs=b"\xff" * PQ_PUBLEN)  # fails the FIPS 203 modulus check
    with pytest.raises(NoiseError):
        Handshake("IK", True, s=KeyPair(), rs=KemKeyPair().public)
    k = KemKeyPair()
    assert KemKeyPair(k.private).public == k.public and len(k.private) == 64
    with pytest.raises(NoiseError):
        KemKeyPair(b"short")


@pytest.mark.parametrize("pattern,msg_index,offset", [
    ("pqNN", 0, 100),            # ephemeral public key
    ("pqNN", 1, 100),            # ekem ciphertext, sent in the clear but hashed
    ("pqXX", 1, PQ_CTLEN + 50),  # encrypted static key
    ("pqXX", 2, 50),             # encrypted skem ciphertext
    ("pqXX", 3, 50),
    ("pqIK", 0, 50),             # skem to the responder, before any key exists
    ("pqKK", 1, 10),
])
def test_tampering_fails(pattern, msg_index, offset):
    i, r = pair(pattern)
    k = 0
    with pytest.raises(NoiseError):
        while not (i.complete and r.complete):
            a, b = (i, r) if k % 2 == 0 else (r, i)
            msg = bytearray(a.write(b"payload"))
            if k == msg_index:
                msg[offset] ^= 1
            b.read(bytes(msg))
            k += 1
        # a change in the last message's clear part shows when the first transport message is read
        i.result.decrypt(r.result.encrypt(b"x"))
        r.result.decrypt(i.result.encrypt(b"x"))


@pytest.mark.parametrize("pattern", PQ)
def test_truncated_and_oversized_messages_fail(pattern):
    i, r = pair(pattern)
    m1 = i.write()
    with pytest.raises(NoiseError):
        r.read(m1[:-1] if pattern == "pqNN" else m1[:PQ_PUBLEN - 1])
    assert r.failed
    with pytest.raises(NoiseError):
        r.read(m1)  # a failed handshake cannot be continued


def test_invalid_ephemeral_key_is_refused():
    r = Handshake("pqNN", False)
    with pytest.raises(NoiseError, match="invalid ML-KEM public key"):
        r.read(b"\xff" * PQ_PUBLEN)


def test_wrong_remote_static_fails():
    si, sr, other = KemKeyPair(), KemKeyPair(), KemKeyPair()
    i = Handshake("pqIK", True, s=si, rs=other.public)  # encapsulates to a key the responder lacks
    r = Handshake("pqIK", False, s=sr)
    with pytest.raises(NoiseError):
        r.read(i.write(b"early"))


def test_initiator_cannot_claim_a_static_key_it_does_not_own():
    """pqXX: the initiator's key is proven only by what it can decrypt after message 4."""
    victim, attacker, sr = KemKeyPair(), KemKeyPair(), KemKeyPair()
    attacker.public = victim.public  # claim the victim's key, hold another private key
    i = Handshake("pqXX", True, s=attacker)
    r = Handshake("pqXX", False, s=sr)
    r.read(i.write())
    i.read(r.write())
    r.read(i.write())
    m4 = r.write(b"")
    assert r.complete and r.result.remote_static == victim.public
    with pytest.raises(NoiseError):
        i.read(m4)  # the attacker cannot open the encapsulation to the victim's key
    assert not i.complete


def test_pq_early_data_rules_still_apply():
    from volmandaat.session import accept_early
    i, r = pair("pqIK")
    early = m.to_binary({"v": 1, "op": "call", "id": 1, "to": "bank.pay"})
    with pytest.raises(m.VolmandaatError, match="early data"):
        accept_early(r.read(i.write(early)))


# ---- identity (hello) ----------------------------------------------------------

def sessions(pattern="pqXX", pq_i=True, pq_r=True, **kw):
    ti, tr, _ = run(*pair(pattern))
    si = Session(ti, Signer(), pq_signer=PQSigner() if pq_i else None, **kw)
    sr = Session(tr, Signer(), pq_signer=PQSigner() if pq_r else None, **kw)
    return si, sr


def test_pq_hello_binds_both_identities():
    si, sr = sessions()
    assert si.require_pq and sr.require_pq
    assert sr.accept_hello(si.hello()) == si.signer.public
    assert sr.peer_pq == si.pq_signer.id == pq_id(si.pq_signer.public)
    assert si.accept_hello(sr.hello()) == sr.signer.public and si.peer_pq == sr.pq_signer.id


def test_pq_mode_needs_our_own_pq_identity():
    ti, _, _ = run(*pair("pqXX"))
    with pytest.raises(m.VolmandaatError, match="ML-DSA identity"):
        Session(ti, Signer())


def test_hello_without_pq_signature_is_refused_in_pq_mode():
    si, sr = sessions()
    h = si.hello()
    del h["ext"]["pqk"], h["ext"]["pqs"]  # a quantum attacker could forge the Ed25519 part alone
    with pytest.raises(m.VolmandaatError, match="no post-quantum signature"):
        sr.accept_hello(h)
    h = si.hello()
    del h["ext"]["pqs"]
    with pytest.raises(m.VolmandaatError, match="together"):
        sr.accept_hello(h)
    assert sr.peer_key is None and sr.peer_pq is None


def test_pq_hello_from_another_channel_or_identity_fails():
    si, sr = sessions()
    si2, sr2 = sessions()
    with pytest.raises(m.VolmandaatError):
        sr2.accept_hello(si.hello())  # other channel
    with pytest.raises(m.VolmandaatError, match="reflection"):
        si.accept_hello(si.hello())
    # an attacker who can forge Ed25519 swaps in its own ML-DSA key: the signature covers the Ed25519 key,
    # and the swapped key gives another pq id, which the pin or the token chain rejects
    h = si.hello()
    mallory = PQSigner()
    h["ext"]["pqk"] = "b64:" + m.b64e(mallory.public)
    with pytest.raises(m.VolmandaatError, match="post-quantum signature does not match"):
        sr.accept_hello(h)
    h = si.hello()
    sig = bytearray(m.b64d(h["ext"]["pqs"][4:]))
    sig[100] ^= 1
    h["ext"]["pqs"] = "b64:" + m.b64e(bytes(sig))
    with pytest.raises(m.VolmandaatError):
        sr.accept_hello(h)
    h = si.hello()
    h["ext"]["pqk"] = "b64:" + m.b64e(b"\x00" * 100)
    with pytest.raises(m.VolmandaatError, match="2592"):
        sr.accept_hello(h)


def test_pq_identity_is_optional_in_hybrid_and_can_be_required():
    si, sr = sessions("XXhfs")
    assert not sr.require_pq
    sr.accept_hello(si.hello())
    assert sr.peer_pq == si.pq_signer.id  # present, so checked and kept
    si, sr = sessions("XXhfs", pq_i=False, pq_r=False)
    sr.accept_hello(si.hello())
    assert sr.peer_pq is None
    ti, tr, _ = run(*pair("XXhfs"))
    strict = Session(tr, Signer(), pq_signer=PQSigner(), require_pq=True)
    with pytest.raises(m.VolmandaatError, match="no post-quantum signature"):
        strict.accept_hello(Session(ti, Signer()).hello())


# ---- link ----------------------------------------------------------------------

def handler(conn, msg):
    return {"v": 1, "op": "result", "id": msg["id"], "res": {"mode": conn.mode}}


def test_pq_over_tcp_with_pins():
    srv_id, cli_id, srv_pq, cli_pq = Signer(), Signer(), PQSigner(), PQSigner()
    with serve("127.0.0.1", 0, srv_id, KemKeyPair(), handler, security="pq", pq_signer=srv_pq) as srv:
        assert srv.pattern == "pqXX" and srv.mode == "pq"
        conn = connect(*srv.address, cli_id, KemKeyPair(), security="pq", pq_signer=cli_pq,
                       expect_peer=srv_id.public, expect_peer_pq=srv_pq.id)
        assert conn.request({"v": 1, "op": "call", "id": conn.next_id(), "to": "x"})["res"] == {"mode": "pq"}
        assert conn.peer_pq == srv_pq.id and conn.require_pq
        conn.close()
        with pytest.raises(LinkError, match="pinned post-quantum key"):
            connect(*srv.address, cli_id, KemKeyPair(), security="pq", pq_signer=cli_pq,
                    expect_peer_pq=PQSigner().id)
        with pytest.raises(LinkError, match="not quantum-safe"):
            connect(*srv.address, cli_id, KemKeyPair(), security="pq", pq_signer=cli_pq, expect_peer=srv_id.public)
        with pytest.raises(LinkError, match="pq_signer"):
            connect(*srv.address, cli_id, KemKeyPair(), security="pq")
        # a client in another mode cannot complete a handshake with a pq server
        for sec in ("classic", "hybrid"):
            with pytest.raises((LinkError, NoiseError, m.VolmandaatError, OSError)):
                connect(*srv.address, cli_id, KeyPair(), security=sec, timeout=3)


def test_pq_ik_pins_the_static_key():
    srv_id, cli_id, srv_pq, cli_pq, srv_static = Signer(), Signer(), PQSigner(), PQSigner(), KemKeyPair()
    with serve("127.0.0.1", 0, srv_id, srv_static, handler, pattern="pqIK", pq_signer=srv_pq) as srv:
        conn = connect(*srv.address, cli_id, pattern="pqIK", remote_static=srv_static.public, pq_signer=cli_pq,
                       expect_peer=srv_id.public)
        assert conn.request({"v": 1, "op": "call", "id": 1, "to": "x"})["res"] == {"mode": "pq"}
        conn.close()
        with pytest.raises((LinkError, NoiseError)):
            connect(*srv.address, cli_id, pattern="pqIK", remote_static=KemKeyPair().public, pq_signer=cli_pq,
                    timeout=3)


def test_server_checks_its_keys_for_the_mode():
    with pytest.raises(LinkError, match="pq_signer"):
        serve("127.0.0.1", 0, Signer(), KemKeyPair(), handler, security="pq")
    with pytest.raises(LinkError, match="KemKeyPair"):
        serve("127.0.0.1", 0, Signer(), KeyPair(), handler, security="pq", pq_signer=PQSigner())
    with pytest.raises(LinkError, match="X25519"):
        serve("127.0.0.1", 0, Signer(), KemKeyPair(), handler, security="hybrid")


def test_hybrid_with_required_pq_identity_over_tcp():
    srv_id, cli_id, srv_pq, cli_pq = Signer(), Signer(), PQSigner(), PQSigner()
    with serve("127.0.0.1", 0, srv_id, KeyPair(), handler, security="hybrid", pq_signer=srv_pq,
               require_pq=True) as srv:
        conn = connect(*srv.address, cli_id, security="hybrid", pq_signer=cli_pq, expect_peer_pq=srv_pq.id)
        assert conn.mode == "hybrid" and conn.peer_pq == srv_pq.id
        conn.close()
        with pytest.raises((LinkError, NoiseError, m.VolmandaatError, OSError)):
            connect(*srv.address, cli_id, security="hybrid", timeout=3)  # no ML-DSA identity: refused


# ---- tokens --------------------------------------------------------------------

def chain3():
    root, firm, agent = Signer(), Signer(), Signer()
    rq, fq, aq = PQSigner(), PQSigner(), PQSigner()
    exp = time.time() + 600
    t1 = issue(root, firm.public, "press.*", ["call", "discover"], exp, lim={"bar": [0, 200]}, pq=rq, aud_pq=fq.id)
    t2 = issue(firm, agent.public, "press.a.*", ["call"], exp - 10, lim={"bar": [0, 100]}, parent=t1,
               pq=fq, aud_pq=aq.id)
    return (root, firm, agent), (rq, fq, aq), [t1, t2]


def check(chain, ids, pqs, **kw):
    args = dict(require_pq=True, root_pq=pqs[0].id, holder_pq=pqs[-1].id)
    args.update(kw)
    return verify_chain(chain, ids[0].public, ids[-1].public, "call", "press.a.open", {"bar": 50}, **args)


def test_pq_chain_verifies_and_narrows():
    ids, pqs, chain = chain3()
    assert check(chain, ids, pqs)["to"] == "press.a.*"
    assert len(chain[0]) > 7000  # ML-DSA-87 key and signature
    with pytest.raises(TokenError, match="outside"):
        verify_chain(chain, ids[0].public, ids[2].public, "call", "press.a.open", {"bar": 150},
                     require_pq=True, root_pq=pqs[0].id, holder_pq=pqs[2].id)


def test_pq_chain_rejects_wrong_keys():
    ids, pqs, chain = chain3()
    with pytest.raises(TokenError, match="trusted post-quantum key"):
        check(chain, ids, pqs, root_pq=PQSigner().id)
    with pytest.raises(TokenError, match="peer's post-quantum key"):
        check(chain, ids, pqs, holder_pq=PQSigner().id)
    with pytest.raises(TokenError, match="needs the root's"):
        check(chain, ids, pqs, root_pq=None)
    with pytest.raises(TokenError, match="needs the root's"):
        check(chain, ids, pqs, holder_pq=b"short")


def test_classic_tokens_are_refused_when_pq_is_required():
    ids, pqs, _ = chain3()
    plain = issue(ids[0], ids[2].public, "press.a.*", ["call"], time.time() + 60)
    with pytest.raises(TokenError, match="no post-quantum signature"):
        check([plain], ids, pqs)
    assert verify_chain([plain], ids[0].public, ids[2].public, "call", "press.a.open")  # fine without


def test_attacker_with_the_ed25519_keys_cannot_forge_a_pq_token():
    """What a quantum computer would give: every Ed25519 private key, no ML-DSA key."""
    ids, pqs, chain = chain3()
    root, firm, agent = ids
    mallory, mallory_pq = Signer(), PQSigner()
    # 1. a fresh root token signed with the stolen Ed25519 root key and the attacker's ML-DSA key
    forged = issue(root, mallory.public, "*", ["call"], time.time() + 600, pq=mallory_pq, aud_pq=mallory_pq.id)
    with pytest.raises(TokenError, match="trusted post-quantum key"):
        verify_chain([forged], root.public, mallory.public, "call", "press.a.open",
                     require_pq=True, root_pq=pqs[0].id, holder_pq=mallory_pq.id)
    # 2. a delegation from the firm's stolen Ed25519 key, widened, signed by the attacker's ML-DSA key
    forged = issue(firm, mallory.public, "press.*", ["call"], time.time() + 500, lim={"bar": [0, 200]},
                   parent=chain[0], pq=mallory_pq, aud_pq=mallory_pq.id)
    with pytest.raises(TokenError, match="previous holder's post-quantum key"):
        verify_chain([chain[0], forged], root.public, mallory.public, "call", "press.b.open",
                     require_pq=True, root_pq=pqs[0].id, holder_pq=mallory_pq.id)
    # 3. the real token presented by the attacker under the agent's stolen Ed25519 identity
    with pytest.raises(TokenError, match="peer's post-quantum key"):
        check(chain, ids, pqs, holder_pq=mallory_pq.id)


def test_pq_signature_cannot_be_stripped_changed_or_half_present():
    from volmandaat.cbor import decode, encode
    ids, pqs, chain = chain3()
    tok = decode(chain[1])
    stripped = {k: v for k, v in tok.items() if k not in ("pqk", "apq", "pqs")}
    with pytest.raises(TokenError):  # the Ed25519 signature covered the post-quantum fields
        verify_chain([chain[0], encode(stripped)], ids[0].public, ids[2].public, "call", "press.a.open")
    bad = dict(tok)
    bad["pqs"] = bytes([tok["pqs"][0] ^ 1]) + tok["pqs"][1:]
    bad["sig"] = ids[1].sign(encode({k: v for k, v in bad.items() if k != "sig"}))  # Ed25519 part re-signed
    with pytest.raises(TokenError, match="bad post-quantum signature"):
        verify_chain([chain[0], encode(bad)], ids[0].public, ids[2].public, "call", "press.a.open")
    half = {k: v for k, v in tok.items() if k != "apq"}
    with pytest.raises(TokenError, match="go together"):
        verify_chain([chain[0], encode(half)], ids[0].public, ids[2].public, "call", "press.a.open")
    # a post-quantum child under a classic parent is not a post-quantum chain
    classic_parent = issue(ids[0], ids[1].public, "press.*", ["call"], time.time() + 600)
    child = issue(ids[1], ids[2].public, "press.a.*", ["call"], time.time() + 500, parent=classic_parent,
                  pq=pqs[1], aud_pq=pqs[2].id)
    with pytest.raises(TokenError, match="post-quantum parent"):
        verify_chain([classic_parent, child], ids[0].public, ids[2].public, "call", "press.a.open")
    with pytest.raises(TokenError, match="both pq"):
        issue(ids[0], ids[1].public, "x", ["call"], time.time() + 60, pq=pqs[0])


def test_longest_pq_chain_fits_one_message():
    ids = [Signer() for _ in range(9)]
    pqs = [PQSigner() for _ in range(9)]
    chain, parent = [], None
    for k in range(8):
        parent = issue(ids[k], ids[k + 1].public, "a.*", ["call"], time.time() + 600 - k, parent=parent,
                       pq=pqs[k], aud_pq=pqs[k + 1].id)
        chain.append(parent)
    verify_chain(chain, ids[0].public, ids[8].public, "call", "a.b", require_pq=True,
                 root_pq=pqs[0].id, holder_pq=pqs[8].id)
    msg = {"v": 1, "op": "call", "id": 1, "to": "a.b", "args": {"n": 1},
           "cap": {"chain": ["b64:" + m.b64e(t) for t in chain]}}
    assert len(m.to_binary(msg)) < m.MAX_PLAINTEXT


# ---- tool host on a post-quantum channel -----------------------------------------

def test_tool_host_over_pq_requires_pq_tokens():
    owner, me, agent = Signer(), Signer(), Signer()
    owner_pq, me_pq, agent_pq = PQSigner(), PQSigner(), PQSigner()
    host = ToolHost(me, owner.public, root_pq=owner_pq.id)
    host.add_tool("ledger.book", "Book an invoice.", "{amount: num<0..>}", lambda a: {"booked": a["amount"]})
    exp = time.time() + 600
    good = issue(owner, agent.public, "ledger.*", ["call"], exp, rsc=me.public, pq=owner_pq, aud_pq=agent_pq.id)
    classic = issue(owner, agent.public, "ledger.*", ["call"], exp, rsc=me.public)
    with serve("127.0.0.1", 0, me, KemKeyPair(), host.handle, security="pq", pq_signer=me_pq) as srv:
        conn = connect(*srv.address, agent, security="pq", pq_signer=agent_pq, expect_peer_pq=me_pq.id)

        def call(tok):
            return conn.request({"v": 1, "op": "call", "id": conn.next_id(), "to": "ledger.book",
                                 "args": {"amount": 1210.0}, "cap": {"chain": ["b64:" + m.b64e(tok)]}})
        r = call(classic)
        assert r["op"] == "error" and r["err"]["code"] == "denied" and "post-quantum" in r["err"]["msg"]
        assert call(good)["res"] == {"booked": 1210.0}
        conn.close()
        # the same token in the hands of another post-quantum identity is useless
        thief = connect(*srv.address, agent, security="pq", pq_signer=PQSigner(), expect_peer_pq=me_pq.id)
        r = thief.request({"v": 1, "op": "call", "id": 1, "to": "ledger.book", "args": {"amount": 1.0},
                           "cap": {"chain": ["b64:" + m.b64e(good)]}})
        assert r["op"] == "error" and r["err"]["code"] == "denied"
        thief.close()
    # a host without the owner's pq id refuses everything on a pq channel (fails closed)
    host2 = ToolHost(me, owner.public)
    host2.add_tool("ledger.book", "Book an invoice.", "{amount: num<0..>}", lambda a: {"booked": 1})
    with serve("127.0.0.1", 0, me, KemKeyPair(), host2.handle, security="pq", pq_signer=me_pq) as srv:
        conn = connect(*srv.address, agent, security="pq", pq_signer=agent_pq, expect_peer_pq=me_pq.id)
        r = conn.request({"v": 1, "op": "call", "id": 1, "to": "ledger.book", "args": {"amount": 1.0},
                          "cap": {"chain": ["b64:" + m.b64e(good)]}})
        assert r["op"] == "error" and r["err"]["code"] == "denied"
        conn.close()


# ---- command line and the comparison ----------------------------------------------

def test_keygen_makes_pq_keys_and_issue_signs_with_them(tmp_path, capsys):
    import json
    key, holder = str(tmp_path / "owner.json"), str(tmp_path / "agent.json")
    bridge_main(["keygen", key])
    owner_pub = json.loads(capsys.readouterr().out)
    bridge_main(["keygen", holder])
    holder_pub = json.loads(capsys.readouterr().out)
    assert set(owner_pub) == {"ed25519_pub", "x25519_pub", "pq_id"}
    stored = json.load(open(key))
    assert {"mlkem1024", "mldsa87", "mlkem1024_pub", "mldsa87_pub", "pq_id"} <= set(stored)
    bridge_main(["issue", "--owner", key, "--holder", holder_pub["ed25519_pub"], "--holder-pq",
                 holder_pub["pq_id"], "--target", "lamp.*"])
    tok = m.b64d(capsys.readouterr().out.strip())
    verify_chain([tok], m.b64d(owner_pub["ed25519_pub"]), m.b64d(holder_pub["ed25519_pub"]), "call", "lamp.set",
                 require_pq=True, root_pq=m.b64d(owner_pub["pq_id"]), holder_pq=m.b64d(holder_pub["pq_id"]))


def test_keys_that_start_with_a_dash_work_on_the_command_line(tmp_path, capsys):
    """One base64url key in 64 starts with "-"; argparse must not read it as an option."""
    key = str(tmp_path / "owner.json")
    bridge_main(["keygen", key])
    capsys.readouterr()
    dash = "-" + "A" * 42
    bridge_main(["issue", "--owner", key, "--holder", dash, "--holder-pq", dash, "--rsc", dash,
                 "--target", "lamp.*"])
    from volmandaat.cbor import decode
    tok = decode(m.b64d(capsys.readouterr().out.strip()))
    assert tok["aud"] == m.b64d(dash) and tok["apq"] == m.b64d(dash) and tok["rsc"] == m.b64d(dash)


def test_pq_mode_on_the_command_line_needs_pq_pins(tmp_path):
    key = str(tmp_path / "k.json")
    bridge_main(["keygen", key])
    with pytest.raises(SystemExit, match="pq_id in the pin"):
        bridge_main(["serve-mcp", "--key", key, "--security", "pq", "--peer", "lamp=127.0.0.1:9@" + "A" * 43])


def test_comparison_and_advice():
    data = security.compare(repeat=1)
    assert list(data) == ["classic", "hybrid", "pq"]
    assert data["classic"]["handshake_bytes"] < data["hybrid"]["handshake_bytes"] < data["pq"]["handshake_bytes"]
    assert data["pq"]["pattern"] == "pqXX" and data["pq"]["handshake_messages"] == 4
    for lang in security.LANGS:
        text = security.render(data, lang, security.advise(keep_years=10, rules="eu"))
        assert "ML-KEM-1024" in text and 'security="hybrid"' in text
    assert security.advise() == ("hybrid", ["default"])
    assert security.advise(keep_years=10) == ("hybrid", ["years"])
    assert security.advise(rules="pure") == ("pq", ["rules_pure"])
    assert security.advise(no_curves=True) == ("pq", ["no_curves"])
    assert security.advise(nano=True, rules="pure") == ("classic", ["nano", "psk"])
    with pytest.raises(ValueError):
        security.advise(rules="other")


# ---- robustness ------------------------------------------------------------------

@pytest.mark.parametrize("pattern", PQ + ["XXhfs", "IKhfs"])
def test_mangled_handshake_messages_only_raise_noise_errors(pattern):
    """Random damage to any handshake message: the reader fails cleanly or the channel is unusable."""
    import random
    rng = random.Random(20261219)
    steps = len(noise.PATTERNS[pattern][2])
    for trial in range(60):
        i, r = pair(pattern)
        target, k, broken = trial % steps, 0, False
        try:
            while not (i.complete and r.complete):
                a, b = (i, r) if k % 2 == 0 else (r, i)
                msg = a.write(b"x" * rng.randrange(0, 40))
                if k == target:
                    kind = rng.randrange(4)
                    if kind == 0:
                        msg = msg[:rng.randrange(0, len(msg))]
                    elif kind == 1:
                        msg = msg + bytes(rng.randrange(1, 64))
                    elif kind == 2:
                        pos = rng.randrange(len(msg))
                        msg = msg[:pos] + bytes([msg[pos] ^ (1 << rng.randrange(8))]) + msg[pos + 1:]
                    else:
                        msg = bytes(rng.randrange(256) for _ in range(len(msg)))
                b.read(msg)
                k += 1
            # damage that the handshake itself cannot see must leave no working channel
            assert i.result.handshake_hash != r.result.handshake_hash
            r.result.decrypt(i.result.encrypt(b"x"))
        except NoiseError:
            broken = True
        assert broken, f"{pattern}: mangled message {target} went unnoticed"


# ---- audit 2026-12-19 (post-quantum): regression tests ------------------------------

@pytest.mark.parametrize("pattern", ["pqXX", "pqIK", "pqKK"])
def test_pq1_responder_cannot_send_before_the_initiator_is_confirmed(pattern):
    ti, tr, _ = run(*pair(pattern))
    assert ti.peer_confirmed and not tr.peer_confirmed
    with pytest.raises(NoiseError, match="not proven its static key"):
        tr.encrypt(b"too early")
    with pytest.raises(NoiseError):
        tr.decrypt(b"\x00" * 40)  # a forged first message confirms nothing
    assert not tr.peer_confirmed
    assert tr.decrypt(ti.encrypt(b"hello")) == b"hello" and tr.peer_confirmed
    assert ti.decrypt(tr.encrypt(b"now it may answer")) == b"now it may answer"
    # the same holds in datagram mode
    ti, tr, _ = run(*pair(pattern))
    di, dr = ti.datagram(), tr.datagram()
    with pytest.raises(NoiseError, match="not proven its static key"):
        dr.encrypt(b"too early")
    assert dr.decrypt(di.encrypt(b"x")) == b"x"
    assert di.decrypt(dr.encrypt(b"y")) == b"y"


def test_pq1_patterns_without_an_initiator_key_need_no_confirmation():
    for pattern in ("pqNN", "XX", "XXhfs", "IKhfs"):
        _, tr, _ = run(*pair(pattern))
        assert tr.peer_confirmed


def test_pq2_signatures_are_checked_once_per_connection_and_everything_else_every_time(monkeypatch):
    ids, pqs, chain = chain3()
    calls = []
    real = tk._check_sig
    monkeypatch.setattr(tk, "_check_sig", lambda tok: calls.append(1) or real(tok))
    cache = set()
    for _ in range(5):
        check(chain, ids, pqs, sig_cache=cache)
    assert len(calls) == 2  # two tokens, once each
    with pytest.raises(TokenError, match="outside"):  # limits are still checked on a cached chain
        verify_chain(chain, ids[0].public, ids[2].public, "call", "press.a.open", {"bar": 150},
                     require_pq=True, root_pq=pqs[0].id, holder_pq=pqs[2].id, sig_cache=cache)
    with pytest.raises(TokenError, match="peer's post-quantum key"):
        check(chain, ids, pqs, holder_pq=PQSigner().id, sig_cache=cache)
    with pytest.raises(TokenError, match="not valid at this time"):
        check(chain, ids, pqs, sig_cache=cache, now=time.time() + 10_000)
    # a changed token has another hash, so its signature is checked (and fails)
    bad = chain[1][:-1] + bytes([chain[1][-1] ^ 1])
    with pytest.raises(TokenError):
        check([chain[0], bad], ids, pqs, sig_cache=cache)
    # the cache is bounded
    for _ in range(tk.SIG_CACHE_MAX + 5):
        t = issue(ids[0], ids[2].public, "x", ["call"], time.time() + 60)
        verify_chain([t], ids[0].public, ids[2].public, "call", "x", sig_cache=cache)
    assert len(cache) <= tk.SIG_CACHE_MAX


def test_pq3_pins_on_the_command_line_must_be_32_bytes(tmp_path):
    key = str(tmp_path / "k.json")
    bridge_main(["keygen", key])
    with pytest.raises(SystemExit, match="32 bytes"):
        bridge_main(["serve-mcp", "--key", key, "--security", "pq",
                     "--peer", "lamp=127.0.0.1:9@" + "A" * 43 + "+" + "A" * 20])


def test_pq5_audit_log_names_the_post_quantum_identity(tmp_path):
    import json
    from volmandaat.bridge import AuditLog, verify_audit
    owner, me, agent = Signer(), Signer(), Signer()
    owner_pq, me_pq, agent_pq = PQSigner(), PQSigner(), PQSigner()
    path = str(tmp_path / "audit.jsonl")
    host = ToolHost(me, owner.public, audit=AuditLog(path), root_pq=owner_pq.id)
    host.add_tool("door.open", "Open.", "{}", lambda a: {"open": True})
    good = issue(owner, agent.public, "door.*", ["call"], time.time() + 60, pq=owner_pq, aud_pq=agent_pq.id)
    with serve("127.0.0.1", 0, me, KemKeyPair(), host.handle, security="pq", pq_signer=me_pq) as srv:
        cap = {"chain": ["b64:" + m.b64e(good)]}
        conn = connect(*srv.address, agent, security="pq", pq_signer=agent_pq, expect_peer_pq=me_pq.id)
        assert conn.request({"v": 1, "op": "call", "id": 1, "to": "door.open", "cap": cap})["op"] == "result"
        conn.close()
        # someone else presents the same Ed25519 identity with another post-quantum key
        impostor_pq = PQSigner()
        imp = connect(*srv.address, agent, security="pq", pq_signer=impostor_pq, expect_peer_pq=me_pq.id)
        assert imp.request({"v": 1, "op": "call", "id": 1, "to": "door.open", "cap": cap,
                            "meta": {"idem": "k1"}})["err"]["code"] == "denied"
        imp.close()
    ok, n, _ = verify_audit(path)
    entries = [json.loads(line) for line in open(path)]
    assert ok and n == 2
    assert entries[0]["peer_pq"] == "b64:" + m.b64e(agent_pq.id) and entries[0]["outcome"] == "ok"
    assert entries[1]["peer_pq"] == "b64:" + m.b64e(impostor_pq.id) and entries[1]["outcome"] == "denied"
    assert entries[0]["peer"] == entries[1]["peer"]  # same Ed25519 name, told apart by peer_pq
