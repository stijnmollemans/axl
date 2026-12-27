# MCP ⇄ Volmandaat bridge

MCP is the protocol through which Claude and other assistants use tools. This bridge connects it to
Volmandaat in both directions. An agent that speaks Volmandaat can use an MCP server, and Claude can
use a Volmandaat device. The same rules hold both ways, as the table shows.

The code is in `python/volmandaat/bridge.py`, `mcp.py`, `schema.py` and `link.py`. It needs only the
standard library and `cryptography`. The tests use the official MCP SDK to show that the two work
together, but you do not have to install it.

| | MCP server → Volmandaat (`McpGateway`) | Volmandaat device → MCP (`DeviceBridge`) |
| --- | --- | --- |
| Who calls | robots, agents, devices speaking Volmandaat | Claude or any MCP client |
| Who checks the capability | the gateway (owner's token, bound to the gateway with `rsc`) | the device (the bridge holds the token) |
| Schema check | before the MCP server sees the call | in the bridge and again on the device |
| Who sees which tools | `discover`/`describe` list only tools the peer's capability covers | the bridge discovers with its own tokens |
| Approval by a person | every MCP tool is blocked until approved, and a changed description blocks it again | every device tool is hidden until approved, and a change hides it again |
| Untrusted text | MCP descriptions and text results are wrapped as `{"$untrusted": ...}` | results keep their `$untrusted` marker, and descriptions carry a warning |
| Audit | hash-chained JSON lines log | hash-chained JSON lines log |

```
  robot / agent ──Volmandaat (Noise XX/IK, hello, token)──▶ McpGateway ──MCP stdio──▶ any MCP server
  Claude ──MCP stdio──▶ DeviceBridge ──Volmandaat (Noise, hello, token)──▶ robot arm, scanner, ERP, ...
```

## Try it

```sh
cd python
PYTHONPATH=. python examples/mcp_bridge_demo.py
```

```
Part 1: MCP bookkeeping server exposed as Volmandaat tools

  waiting for approval: fin.vat_number_check, fin.invoice_create, fin.ledger_balance
  approved by a person: fin.vat_number_check, fin.invoice_create

  discover without a capability             -> error: denied
  tool fin.vat_number_check   {vat_number: text<9..14>, ...}
  tool fin.invoice_create     {customer: text<1..100>, amount_eur: num<0.01..1000000>, vat_pct: 0|6|12|21, vat_number?: text<9..14>, description?: text<..200>}

  check VAT number BE0403170701                -> result: {"data":{"valid":true,"normalised":"BE0403170701"}}
  invoice EUR 1,200 at 21%                     -> result: {"data":{"ogm":"+++020/2600/00178+++","net_eur":1200.0,"vat_eur":252.0,...}}
  invoice EUR 12,000 (token allows 5,000)      -> error: {"msg":"argument 'amount_eur'=12000 outside [0, 5000]","code":"denied"}
  invoice at 7% VAT (not a Belgian rate)       -> error: {"msg":"args.vat_pct: must be one of [0, 6, 12, 21]","code":"invalid_args"}
  invoice without a capability                 -> error: {"msg":"this tool needs a capability: ...","code":"denied"}
  ledger balance (not approved yet)            -> error: {"msg":"tool 'fin.ledger_balance' is blocked (unapproved): ...","code":"changed"}

  audit log: 6 entries, hash chain intact

Part 2: Volmandaat robot arm exposed as MCP tools (for Claude)

  move to (120, 80, 150)                       -> {"x": 120, "y": 80, "z": 150, "grip": false}
  move to z=250 (token allows 200)             -> ERROR denied: argument 'z'=250 outside [0, 200]
  grip at z=10 (device safety rule)            -> ERROR tool_error: refusing to close the gripper below z=20 mm
  move to x=900 (schema allows 500)            -> ERROR invalid arguments: arguments.x: 900 is above maximum 500
```

The bookkeeping server (`examples/finance_mcp_server.py`) is demo data: Belgian VAT rates 0/6/12/21 %,
enterprise-number check digits and the structured communication (OGM, mod 97).

## Command line

```sh
# keys (Ed25519 identity + X25519 Noise key, file mode 0600)
python -m volmandaat.bridge keygen owner.json
python -m volmandaat.bridge keygen gateway.json
python -m volmandaat.bridge keygen agent.json

# 1. a person reviews the MCP server's tools and approves them (writes pins.json)
python -m volmandaat.bridge approve --pins pins.json --prefix fin. -- python examples/finance_mcp_server.py
#    fin.invoice_create  [unapproved]
#      description: Create an invoice: net amount, Belgian VAT rate, structured communication.
#      schema:      {customer: text<1..100>, amount_eur: num<0.01..1000000>, vat_pct: 0|6|12|21, ...}
#      approve? [y/N]

#    expose the MCP server over Volmandaat (approvals made later are picked up while it runs)
python -m volmandaat.bridge expose-mcp --key gateway.json --owner-pub <owner ed25519_pub> \
    --listen 127.0.0.1:7400 --prefix fin. --pins pins.json --audit audit.jsonl \
    -- python examples/finance_mcp_server.py

# the owner gives the agent a capability: invoices up to EUR 5,000, only at this gateway, 8 hours
python -m volmandaat.bridge issue --owner owner.json --holder <agent ed25519_pub> \
    --target "fin.invoice_create" --lim amount_eur=0:5000 --rsc <gateway ed25519_pub> --hours 8 > agent.token

# 2. expose Volmandaat devices to Claude (MCP stdio server); approve the device tools first
python -m volmandaat.bridge approve --key bridge.json --peer robot=192.168.1.40:7400@<robot ed25519_pub> \
    --token robot=robot.token --pins pins.json
python -m volmandaat.bridge serve-mcp --key bridge.json \
    --peer robot=192.168.1.40:7400@<robot ed25519_pub> --token robot=robot.token \
    --allow "robot.arm.*" --pins pins.json --audit audit.jsonl

python -m volmandaat.bridge audit-verify audit.jsonl
```

Claude Desktop / Claude Code configuration for direction 2:

```json
{
  "mcpServers": {
    "volmandaat": {
      "command": "python",
      "args": ["-m", "volmandaat.bridge", "serve-mcp", "--key", "/path/bridge.json",
               "--peer", "robot=192.168.1.40:7400@<robot ed25519_pub>",
               "--token", "robot=/path/robot.token", "--audit", "/path/audit.jsonl"],
      "env": {"PYTHONPATH": "/path/axl/python"}
    }
  }
}
```

## Mapping rules

**Names.** MCP tool `invoice_create` behind prefix `fin.` is Volmandaat tool `fin.invoice_create`. Volmandaat tool
`arm.move` on peer `robot` is MCP tool `robot__arm_move` (MCP and the Claude API accept only
`[A-Za-z0-9_-]`, at most 64 characters).

**Schemas.** JSON Schema 2020-12 ⇄ Volmandaat mini-notation (`python/volmandaat/schema.py`, grammar in its docstring):

| Mini-notation | JSON Schema |
| --- | --- |
| `text<1..100>` | `{"type":"string","minLength":1,"maxLength":100}` |
| `int<0..500>`, `num<0.01..>` | `integer`/`number` with `minimum`/`maximum` |
| `bool`, `null`, `any` | `boolean`, `null`, `{}` |
| `bytes`, `time` | `string` + `contentEncoding: base64url`, `string` + `format: date-time` |
| `list<T, 1..10>`, `map<T>` | `array` + `items`/`minItems`/`maxItems`, `object` + `additionalProperties` |
| `{a: T, b?: U}` / `{a: T, ...}` | closed object (`additionalProperties: false`) / open object |
| `0\|6\|12\|21`, `"on"`, `T\|null` | `enum`, `const`, `anyOf` |

Annotations (`title`, `description`, `examples`, `default`) are dropped from the mini-notation. The
JSON Schema keeps them. Anything else the notation cannot say (`pattern`, `oneOf`, recursive `$ref`,
...) makes `discover` mark the item `"exact": false`. `describe` then returns the full JSON Schema
(`jsonschema`), and the bridge always validates against the full JSON Schema.

**Values.** MCP sends plain JSON. The text form of Volmandaat escapes strings starting with `~`,
`b64:` or `t:` and keys starting with `$` or `~` with one extra `~`. The bridge converts both ways,
so values arrive unchanged. Where the schema says `bytes` or `time`, the value becomes a real
Volmandaat byte string or time.

**Results.** MCP `structuredContent` becomes Volmandaat `res.data`. Text content becomes
`res.text = {"$untrusted": ...}`. `isError` becomes Volmandaat error `tool_error`. All words from an
MCP server count as text from outside. The text of an error and every text value inside
`structuredContent` are therefore marked `{"$untrusted": ...}` as well. Numbers and booleans stay
plain. For an MCP server you run yourself, `McpGateway(..., mark_data=False)` leaves structured data
unmarked. In the other direction the bridge builds each MCP result itself. A device value that looks
like an MCP result (content blocks, resource links) is shown as data and never passed through.

**A call is never repeated without telling you.** If the device closed the connection, the bridge
opens a new one before it sends anything. When a `call` has left and no reply comes back, the bridge
does not send it again. It tells the model that the call may or may not have run. Use `idem` in a
plan, or check the state, before repeating. `discover`, `describe` and dry runs are repeated once.

**Error codes** returned by the gateway: `denied` (capability), `invalid_args` (schema),
`changed` (description changed or not yet approved), `not_found`, `tool_error`, `unavailable`
(MCP server failed).

**MCP versions.** The server side answers `initialize` (2024-11-05 to 2025-11-25) and the stateless
2026-07-28 revision (`server/discover`, per-request `_meta`). The client side uses `initialize` and
falls back to `server/discover`. We tested both roles against the official MCP Python SDK, with the
old and the new revision.

## Plans through MCP (v0.4)

For every device with approved tools the bridge also offers one MCP tool `<alias>__axl_plan`.
Claude, or any MCP client, sends a whole routine in one call and no longer needs dozens of tool
calls. The device runs the steps and sends back only what `return` asks for. Most of the savings in
tokens and time come from this (see `bench/`).

```json
{"steps": [
   {"to": "inv.list", "args": {"period": "2026-11"}, "as": "inv"},
   {"to": "ledger.book", "each": "@inv.items", "args": {"nr": "@item.nr", "amount": "@item.net"}}],
 "return": {"count": "@inv.count"},
 "idem": "2026-11-books"}
```

- Step targets use the Volmandaat names listed in the tool description (`inv.list`, not `books__inv_list`).
- Only tools that are exposed and approved may appear in a plan. Others are refused before the
  device is contacted. One capability must cover every step.
- `dry: true` and `idem: "<key>"` map to `meta.dry` and `meta.idem` (SPEC §15).

## Security notes

- Every tool must be approved by a person before first use (`approve`), and again after any change
  to its description or schema. `approve` shows a short schema. It computes that itself from the
  JSON Schema that the pinned hash covers, and never takes a short form from the device. It shows
  the full JSON Schema when the short form leaves something out, or when the schema holds
  descriptions or defaults, because a model reads those too. Names and texts from the other side are
  shown with control and direction characters escaped. `--tofu` (trust on first use) exists for
  low-risk set-ups only. Do not use it for finance, legal work or tools that can hurt someone.
- `discover` and `describe` show a tool only to a peer whose capability covers it (ops `call`,
  `discover` or `describe`). A token with only `discover` lets an agent see tools without calling
  them. A `call` without rights is answered `denied` before the tool is looked up, so unknown and
  hidden tools look the same. `ToolHost.add_tool(..., public=True)` lists a tool without a capability.
- Capability `lim` bounds only top-level numeric arguments. Use the schema for everything else.
- The audit log stores arguments in clear by default and results as a hash. Arguments can hold
  personal data. Under the GDPR, use `AuditLog(path, log_args=False)` where you do not need them in
  clear, and set a retention period. The text of a refusal is then stored as a hash too, because it
  can quote the refused value.
- The hash chain shows edits and deletions afterwards, but does not stop them. Copy the last hash to
  a second place, for example in a daily e-mail or a signed timestamp. If an entry cannot be
  written, the finished call still gets its true answer and the failure is reported on stderr. No
  further tool runs until the log is repaired and the host restarted.
- A `--peer` needs a real pin (`@` followed by the 32-byte Ed25519 key). An empty pin is refused.
- A JSON Schema from an MCP server or device is applied within a work budget, and a `pattern` only
  when its worst case is bounded. `^(a+)+$` and similar patterns make every value fail with a clear
  message, so that they cannot stall the host. Rewrite such a pattern on the server.
- `link.Server` closes a connection after 300 s of silence and takes at most 32 connections from one
  IP address (256 in total). Anyone who can reach the port can complete a handshake, so put a
  firewall or allow-list in front of a host that must stay reachable.
- The bridge process holds tokens (direction 2) or the gateway key (direction 1). Protect key files
  (`keygen` writes them with mode 0600) and give tokens short lifetimes (`--hours`).
