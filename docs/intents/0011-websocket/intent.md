# The encrypted channel over a WebSocket

Author: Stijn Mollemans (asked on 2026-12-22 for missing functions; this choice and text by Claude)
Status: built

## Problem

SPEC.md had a WebSocket in its table since the first version, and nothing implemented it. In an
office or a shop the network often lets web traffic through and nothing else, and a hosted server often
has one open port with a web server on it. An assistant there could not reach a device over TCP.

## Outcome

The same encrypted channel runs inside a WebSocket, directly or behind a web server with TLS.
Keys, rights, budgets and signatures are untouched: the WebSocket only carries.

## Who and what it touches

- Whoever connects an assistant to a server or a gateway in another network.
- New: `python/axl/ws.py`. The bridge gets `--ws-listen` and `ws://` or `wss://` in `--peer`.
- The wire format: a binding is added (SPEC.md §7.3), the messages do not change. The C core: no.

## Constraints

- Standard library only.
- A web page may not reach a device in its visitor's network unless the owner listed its site.
- Nothing on the way (proxy, hosting company, certificate) is trusted with content or identity.

## Open questions

- AXL inside a web page: needs the handshake in the browser and a safe place for a key.
- The `POST` binding, for networks that break WebSockets too.
- A WebSocket in the C core, for a chip that has to call out.
