"""What connect() says when the handshake does not complete (docs/intents/0001-mode-mismatch-hint)."""
import itertools

import pytest

from volmandaat import link
from volmandaat.noise import KemKeyPair, KeyPair, NoiseError, pattern_for
from volmandaat.token import Signer

try:
    from volmandaat.token import PQSigner
    PQSigner()
    KemKeyPair()
    MODES = ("classic", "hybrid", "pq")
except Exception:  # the hybrid and post-quantum modes need cryptography>=48
    MODES = ("classic",)

HINT = "the handshake did not complete. The usual cause is two ends set to different security modes or " \
       "patterns: this end uses mode '{mode}' (pattern {pattern}), the other end must use the same"


def end(mode):
    """Keyword arguments and a static key for one end in this mode."""
    kw = {"security": mode, "pq_signer": PQSigner() if mode == "pq" else None}
    return kw, (KemKeyPair() if mode == "pq" else KeyPair())


def handler(conn, msg):
    return None


@pytest.mark.parametrize("client, server", list(itertools.product(MODES, repeat=2)))
def test_every_pair_of_modes(client, server):
    skw, sstatic = end(server)
    ckw, cstatic = end(client)
    with link.Server("127.0.0.1", 0, Signer(), sstatic, handler, **skw) as srv:
        if client == server:
            link.connect("127.0.0.1", srv.address[1], Signer(), static=cstatic, timeout=5, **ckw).close()
            return
        with pytest.raises((NoiseError, link.LinkError)) as caught:
            link.connect("127.0.0.1", srv.address[1], Signer(), static=cstatic, timeout=5, **ckw)
    text = str(caught.value)
    assert HINT.format(mode=client, pattern=pattern_for("XX", client)) in text
    assert "docs/security-modes.md" in text
    # the first words are still the original ones, and the original error is kept
    assert text.split(":")[0] in ("truncated handshake message", "decryption failed", "connection closed")
    assert type(caught.value.__cause__) is type(caught.value) and str(caught.value.__cause__) == text.split(":")[0]


def test_another_pattern_gets_the_hint_too():
    with link.Server("127.0.0.1", 0, Signer(), KeyPair(), handler, pattern="XX") as srv:
        with pytest.raises((NoiseError, link.LinkError)) as caught:
            link.connect("127.0.0.1", srv.address[1], Signer(), pattern="NN", timeout=5)
    assert HINT.format(mode="classic", pattern="NN") in str(caught.value)


def test_a_wrong_pinned_key_keeps_its_own_text():
    with link.Server("127.0.0.1", 0, Signer(), KeyPair(), handler) as srv:
        with pytest.raises(NoiseError) as caught:   # XX with a key given beforehand: a pin
            link.connect("127.0.0.1", srv.address[1], Signer(), remote_static=KeyPair().public, timeout=5)
        assert str(caught.value) == "the peer's static key is not the expected one"
        with pytest.raises(link.LinkError) as caught:
            link.connect("127.0.0.1", srv.address[1], Signer(), expect_peer=Signer().public, timeout=5)
        assert str(caught.value) == "peer identity does not match the pinned key"


def test_nobody_listening_is_not_a_mode_problem():
    import socket
    with socket.socket() as probe:   # a port that was free a moment ago
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    with pytest.raises(OSError):
        link.connect("127.0.0.1", port, Signer(), timeout=2)


def test_a_closed_server_serves_nobody():
    """close() used to leave the thread in accept(): one more client got a full channel."""
    with link.Server("127.0.0.1", 0, Signer(), KeyPair(), handler) as srv:
        port = srv.address[1]
        link.connect("127.0.0.1", port, Signer(), timeout=5).close()
    for _ in range(2):
        with pytest.raises((OSError, link.LinkError, NoiseError)):
            link.connect("127.0.0.1", port, Signer(), timeout=2)
