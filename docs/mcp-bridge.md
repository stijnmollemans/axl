# MCP ⇄ AXL bridge

Originated by **Stijn Mollemans** as part of AXL. Code: `python/axl/bridge.py`, `python/axl/mcp.py`,
`python/axl/schema.py`, `python/axl/link.py`. Standard library + `cryptography` only; the official
MCP SDK is not needed (it is used in the tests to prove interoperability).

The bridge works in both directions with one rule set:

| | MCP server → AXL (`McpGateway`) | AXL device → MCP (`DeviceBridge`) |
| --- | --- | --- |
| Who calls | robots, agents, devices speaking AXL | Claude or any MCP client |
| Who checks the capability | the gateway (owner's token, bound to the gateway with `rsc`) | the device (the bridge holds the token) |
| Schema check | before the MCP server sees the call | in the bridge and again on the device |
| Description pinning | MCP tool descriptions hashed and pinned; a change blocks the tool | device tools hashed and pinned; a change hides the tool |
| Untrusted text | MCP descriptions and text results are wrapped as `{"$untrusted": ...}` | results keep their `$untrusted` marker; descriptions carry a warning |
| Audit | hash-chained JSON lines log | hash-chained JSON lines log |

```
  robot / agent ──AXL (Noise XX/IK, hello, token)──▶ McpGateway ──MCP stdio──▶ any MCP server
  Claude ──MCP stdio──▶ DeviceBridge ──AXL (Noise, hello, token)──▶ robot arm, scanner, ERP, ...
```

## Try it

```sh
cd python
PYTHONPATH=. python examples/mcp_bridge_demo.py
```

```
Part 1: MCP bookkeeping server exposed as AXL tools

  tool fin.vat_number_check   {vat_number: text<9..14>, ...}
  tool fin.invoice_create     {customer: text<1..100>, amount_eur: num<0.01..1000000>, vat_pct: 0|6|12|21, vat_number?: text<9..14>, description?: text<..200>}
  tool fin.ledger_balance     {account: text}

  check VAT number BE0403170701                -> result: {"data":{"valid":true,"normalised":"BE0403170701"}}
  invoice EUR 1,200 at 21%                     -> result: {"data":{"ogm":"+++020/2600/00178+++","net_eur":1200.0,"vat_eur":252.0,...}}
  invoice EUR 12,000 (token allows 5,000)      -> error: {"msg":"argument 'amount_eur'=12000 outside [0, 5000]","code":"denied"}
  invoice at 7% VAT (not a Belgian rate)       -> error: {"msg":"args.vat_pct: must be one of [0, 6, 12, 21]","code":"invalid_args"}
  ledger balance without a capability          -> error: {"msg":"this tool needs a capability: ...","code":"denied"}

  audit log: 5 entries, hash chain intact

Part 2: AXL robot arm exposed as MCP tools (for Claude)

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
python -m axl.bridge keygen owner.json
python -m axl.bridge keygen gateway.json
python -m axl.bridge keygen agent.json

# 1. expose an MCP server over AXL
python -m axl.bridge expose-mcp --key gateway.json --owner-pub <owner ed25519_pub> \
    --listen 127.0.0.1:7400 --prefix fin. --pins pins.json --audit audit.jsonl \
    -- python examples/finance_mcp_server.py

# the owner gives the agent a capability: invoices up to EUR 5,000, only at this gateway, 8 hours
python -m axl.bridge issue --owner owner.json --holder <agent ed25519_pub> \
    --target "fin.invoice_create" --lim amount_eur=0:5000 --rsc <gateway ed25519_pub> --hours 8 > agent.token

# 2. expose AXL devices to Claude (MCP stdio server)
python -m axl.bridge serve-mcp --key bridge.json \
    --peer robot=192.168.1.40:7400@<robot ed25519_pub> --token robot=robot.token \
    --allow "robot.arm.*" --pins pins.json --audit audit.jsonl

python -m axl.bridge audit-verify audit.jsonl
```

Claude Desktop / Claude Code configuration for direction 2:

```json
{
  "mcpServers": {
    "axl": {
      "command": "python",
      "args": ["-m", "axl.bridge", "serve-mcp", "--key", "/path/bridge.json",
               "--peer", "robot=192.168.1.40:7400@<robot ed25519_pub>",
               "--token", "robot=/path/robot.token", "--audit", "/path/audit.jsonl"],
      "env": {"PYTHONPATH": "/path/axl/python"}
    }
  }
}
```

## Mapping rules

**Names.** MCP tool `invoice_create` behind prefix `fin.` is AXL tool `fin.invoice_create`. AXL tool
`arm.move` on peer `robot` is MCP tool `robot__arm_move` (MCP and the Claude API accept only
`[A-Za-z0-9_-]`, at most 64 characters).

**Schemas.** JSON Schema 2020-12 ⇄ AXL mini-notation (`python/axl/schema.py`, grammar in its docstring):

| Mini-notation | JSON Schema |
| --- | --- |
| `text<1..100>` | `{"type":"string","minLength":1,"maxLength":100}` |
| `int<0..500>`, `num<0.01..>` | `integer`/`number` with `minimum`/`maximum` |
| `bool`, `null`, `any` | `boolean`, `null`, `{}` |
| `bytes`, `time` | `string` + `contentEncoding: base64url`, `string` + `format: date-time` |
| `list<T, 1..10>`, `map<T>` | `array` + `items`/`minItems`/`maxItems`, `object` + `additionalProperties` |
| `{a: T, b?: U}` / `{a: T, ...}` | closed object (`additionalProperties: false`) / open object |
| `0\|6\|12\|21`, `"on"`, `T\|null` | `enum`, `const`, `anyOf` |

Annotations (`title`, `description`, `examples`, `default`) are dropped from the mini-notation; the JSON
Schema keeps them. Anything else the notation cannot say (`pattern`, `oneOf`, recursive `$ref`, ...)
makes `discover` mark the item `"exact": false`; `describe` then returns the full JSON Schema
(`jsonschema`), and the bridge always validates against the full JSON Schema.

**Values.** MCP sends plain JSON; AXL text form escapes strings starting with `~`, `b64:` or `t:` and
keys starting with `$` or `~` with one extra `~`. The bridge converts both ways, so values arrive
unchanged. Where the schema says `bytes` or `time`, the value becomes a real AXL byte string or time.

**Results.** MCP `structuredContent` becomes AXL `res.data`. Text content becomes
`res.text = {"$untrusted": ...}`. `isError` becomes AXL error `tool_error`.

**Error codes** returned by the gateway: `denied` (capability), `invalid_args` (schema),
`changed` (description changed or not yet approved), `not_found`, `tool_error`, `unavailable`
(MCP server failed).

**MCP versions.** Server side answers `initialize` (2024-11-05 to 2025-11-25) and the stateless
2026-07-28 revision (`server/discover`, per-request `_meta`). Client side uses `initialize` and falls
back to `server/discover`. Tested against the official MCP Python SDK in both eras and both roles.

## Security notes

- Description pinning is trust-on-first-use by default. Use `--strict` (or `Pins(tofu=False)`) in
  finance and legal settings so that every tool is approved by a person before first use.
- `discover` and `describe` need no capability, so tool names and schemas are visible to any
  authenticated peer. Put sensitive tools behind a separate gateway if names alone are confidential.
- Capability `lim` bounds only top-level numeric arguments. Use the schema for everything else.
- The audit log stores arguments in clear by default and results as a hash. Arguments can hold
  personal data: under the GDPR, use `AuditLog(path, log_args=False)` where clear arguments are not
  needed, and set a retention period. The hash chain makes edits and deletions detectable, not impossible;
  copy the last hash to a second place (for example a daily e-mail or a signed timestamp) to anchor it.
- The bridge process holds tokens (direction 2) or the gateway key (direction 1). Protect key files
  (`keygen` writes them with mode 0600) and give tokens short lifetimes (`--hours`).
