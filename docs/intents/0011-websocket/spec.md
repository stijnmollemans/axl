# Spec: WebSocket

From [intent.md](intent.md). The binding itself is SPEC.md §7.3; this file says what is built beyond it.

1. `ws.connect(url, …)` and `ws.serve(host, port, …)` take what `link.connect` and `link.Server` take:
   all patterns, `classic`, `hybrid` and `pq`, pins, a pre-shared key, reopening.
2. `serve` speaks plain HTTP. TLS is the work of a web server in front of it.
3. A request head is at most 8,192 bytes and 64 lines. A message may arrive in 256 pieces.
4. A TLS context that does not check certificates is refused.
5. `expose-mcp --ws-listen HOST:PORT` listens next to the TCP door with the same mode and rights;
   `--ws-origin SITE` lets pages of one site connect. `--peer name=wss://host@key` works for
   `serve-mcp` and the other commands that take a peer.
6. Proxy settings of the system are not followed.

Out of scope: compression, `POST`, a page that speaks AXL, the C core.
