# Volmandaat over a WebSocket

Specification: [SPEC §7.3](../SPEC.md). Code: `python/volmandaat/ws.py`. It works in Python only,
and it is experimental in 1.0, so it may still change. Use at your own risk:
[DISCLAIMER.md](../DISCLAIMER.md).

Use this when a network lets only web traffic through, or when a server has one open port with a web
server on it. The same encrypted channel then runs inside a WebSocket. Keys, rights, budgets and
signatures do not change.

## Two programs

```python
from volmandaat import ws

ws.serve("127.0.0.1", 7401, signer, static, handler)          # the device, as with volmandaat.link.serve
conn = ws.connect("wss://office.example/.well-known/axl", signer, expect_peer=device_key)
```

Pin the device (`expect_peer`). The certificate of `wss` says who runs the web server. It does not
say who the device is.

## A gateway for an assistant

```bash
python -m volmandaat.bridge expose-mcp --key gw.json --owner-pub <owner> --ws-listen 127.0.0.1:7401 -- <MCP server>
python -m volmandaat.bridge serve-mcp --key me.json --peer office=wss://office.example@<gateway key> --token office=right.txt
```

## Behind nginx

`ws.serve` speaks plain HTTP, and the web server in front of it does the TLS. We tested this with
nginx 1.24:

```nginx
location = /.well-known/axl {
    proxy_pass http://127.0.0.1:7401;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_set_header Host $host;
    proxy_read_timeout 1h;
    limit_conn axl 8;       # with, outside the server block:  limit_conn_zone $binary_remote_addr zone=axl:1m;
}
```

Keep the last line. The gateway sees one address, that of nginx, so only nginx can stop one visitor from
taking all 256 places.

## Good to know

- **What the web server sees**: the HTTP request, how large each message is and when it passes. It cannot
  read or change a message.
- **Pages**: a browser names the site of a page. Such a request is refused, unless you allow the
  site with `--ws-origin https://office.example`. That gives no rights. A page still needs a key and
  a right, and Volmandaat inside a page is not built. For a page or an assistant in a browser there
  is the [desk](office.md).
- **Cost**: opening takes 378 bytes more than over TCP (with a port of five digits in the address).
  After that a short message costs 4 bytes more from the client and none from the server. TLS comes on
  top.
- **Not here**: proxy settings of the system, compression, the HTTP `POST` binding.

## Tested

`python/tests/test_ws.py` runs on every change. On 2026-12-22 we also tested by hand. Node 22 and
Chromium completed the first step of a handshake, and Chromium was refused from a page of another
site. A client exchanged messages with the `websockets` 17.4 package, and channels ran through nginx
1.24 with TLS. We have not tested a real company network or a proxy that inspects traffic.
