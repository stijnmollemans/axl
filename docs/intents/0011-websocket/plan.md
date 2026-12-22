# Plan: WebSocket

From [spec.md](spec.md).

## Files

| File | Change |
| --- | --- |
| `SPEC.md` | §7.3, the table of §7, §10, §16 |
| `python/axl/ws.py` | new |
| `python/axl/link.py` | a transport that keeps messages apart can take the place of the socket |
| `python/axl/bridge.py` | `--ws-listen`, `--ws-origin`, addresses with `ws://` and `wss://` |
| `python/tests/test_ws.py` | tests |
| `docs/websocket.md`, README, CHANGELOG, wiki source | text |

## Steps

1. The frames and the HTTP exchange, with every refusal tested.
2. The channel on top: patterns, modes, reopening, limits, the bridge.
3. Clients and servers that others made: Node, Chromium, the `websockets` package, nginx with TLS.

## Risks

- A page uses its visitor's place in the network. `Origin` is refused unless listed.
- A slow client keeps threads busy. One deadline for request and handshake together.
- Someone reads a certificate as proof of the device. SPEC and guide say to pin the key.

## Proof

- `python -m pytest -q tests/test_ws.py`.
- By hand on 2026-12-22: Node 22 and Chromium did the first step of a handshake with the server and
  Chromium was refused from a page of another site; a client reached the `websockets` 17.4 server; two
  channels, the second one reopened, ran through nginx 1.24 with TLS.
- Not done: a real company network, a hosting company, a proxy that inspects traffic.
