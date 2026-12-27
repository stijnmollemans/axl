# A2A ⇄ Volmandaat bridge

A2A is a protocol through which AI agents of different makers give each other work. This bridge lets
an agent that speaks A2A use your Volmandaat devices, and lets your devices use an A2A agent. It
speaks version 1.0 of the [A2A protocol](https://a2a-protocol.org/latest/specification/) in its
JSON-RPC binding (`A2A-Version: 1.0`).

The code is in `python/volmandaat/a2a.py`. It needs only the standard library (`urllib`,
`http.server`) and the Volmandaat modules. The tests and CI (`.github/workflows/a2a.yml`) use the
official `a2a-sdk` to show that both directions work, but you do not have to install it.

The rules are the same as for the [MCP bridge](mcp-bridge.md):

| | A2A agent → Volmandaat (`A2aGateway`) | Volmandaat devices → A2A (`A2aServer`) |
| --- | --- | --- |
| Who calls | robots, agents, devices speaking Volmandaat | any A2A client (Google ADK, LangGraph, the a2a-sdk, ...) |
| Authentication | Noise XX/IK + hello, owner's capability token bound to the gateway with `rsc` | bearer key → allow-list of skills (globs), per key |
| Who checks the capability | the gateway, before the A2A agent sees anything | the devices, and the bridge holds the Volmandaat tokens |
| Approval and pinning | a person approves each skill (name, description, examples hashed), and a change blocks it again | via `DeviceBridge`: unapproved or changed device tools stay hidden |
| Discovery | `discover` needs a capability and shows only covered tools | the Agent Card lists approved tools, and each key can call only its allow-list |
| Untrusted text | skill descriptions, status messages and text artifacts arrive as `{"$untrusted": ...}` | A2A input counts as arguments, and the device checks them against the schema and the limits of the token |
| Audit | hash-chained JSON lines log | hash-chained JSON lines log (`direction: "a2a->axl"`) |

```
  robot / agent ──Volmandaat (Noise, hello, token)──▶ A2aGateway ──A2A JSON-RPC over HTTPS──▶ any A2A agent
  A2A client ──A2A JSON-RPC over HTTPS──▶ A2aServer ─▶ DeviceBridge ──Volmandaat──▶ robot arm, ERP, scanner, ...
```

## Try it

```sh
cd python
PYTHONPATH=. python examples/a2a_bridge_demo.py
```

```
Part 1: Volmandaat devices as one A2A agent

  approved by a person: books.invoice.book, robot.arm.move

  Agent Card: Warehouse and bookkeeping, skills: ['books__invoice_book', 'robot__arm_move']
  books__invoice_book {"customer": "Bakkerij Peeters BV", "net_eur": "1250.00", "vat_pct": 21} -> COMPLETED {... 'vat_eur': '262.50', 'total_eur': '1512.50', 'ogm': '+++202/6000/17875+++'}
  robot__arm_move    {"x": 10, "z": 100}  -> REJECTED  skill 'robot__arm_move' is not allowed for this key
  robot__arm_move    {"x": 10, "z": 150}  -> COMPLETED {'x': 10, 'z': 150, 'moved': True}
  robot__arm_move    {"x": 10, "z": 250}  -> FAILED    denied: argument 'z'=250 outside [0, 200]

Part 2: the same A2A agent as Volmandaat tools

  tools: a2a.wh.books__invoice_book
  a2a.wh.books__invoice_book -> result: {"data":{... "vat_eur":"4.80", "total_eur":"84.80"}, "state":"completed", ...}
  a2a.wh.robot__arm_move     -> error: denied (token scope)
```

## Volmandaat devices as an A2A agent (`A2aServer`)

```python
from volmandaat.a2a import A2aServer
from volmandaat.bridge import AuditLog, DeviceBridge

srv = A2aServer(DeviceBridge(peers), keys={"<finance key>": ["books__*"], "<ops key>": ["robot__*"]},
                name="Warehouse", url="https://agents.example.be/a2a", audit=AuditLog("a2a.jsonl"))
srv.serve("127.0.0.1", 8080)      # put a TLS reverse proxy in front of it
```

- **Agent Card** at `GET /.well-known/agent-card.json`: one skill per Volmandaat tool, `protocolBinding:
  "JSONRPC"`, `protocolVersion: "1.0"`, bearer security scheme. Streaming and push notifications
  are `false`.
- **Calling a skill**: send a message with a data part `{"skill": "<id>", "arguments": {...}}`, or
  put `"skill"` in the message `metadata` and the arguments in the data part. A message with only
  text gets a reply message (no task) that lists the skills this key may use.
- **Results**: tasks finish synchronously. `COMPLETED` carries an artifact `result` with a data part
  (structured result) or a text part. A tool error gives `FAILED` with the device's reason as the
  status message. A skill outside the key's allow-list gives `REJECTED`, and the device is never called.
- **Methods**: `SendMessage`, `GetTask`, `ListTasks` (paging, `contextId` and `status` filters),
  `CancelTask` (always `TaskNotCancelableError`, tasks are already terminal). Streaming, subscribe
  and the extended card return `UnsupportedOperationError` (-32004). Push config methods return
  `PushNotificationNotSupportedError` (-32003). Errors carry `google.rpc.ErrorInfo` details.
- **Checks**: `A2A-Version` must be 1.x. When it is absent, that means 0.3 and the request is
  refused with -32009. Bearer keys are compared as SHA-256 digests in constant time, and bodies are
  limited to 1 MiB. Each key sees only its own tasks. At most `max_tasks` (256) are kept per key and
  the oldest go first, so one caller cannot push out the tasks of another. A request over 64 kB is
  not kept in the task history.

## A2A agents as Volmandaat tools (`A2aGateway`)

```python
from volmandaat.a2a import A2aClient, A2aGateway
from volmandaat.bridge import AuditLog, Pins

gw = A2aGateway({"legal": A2aClient("https://contracts.example.be", bearer="...")},
                signer=gw_identity, root=owner.public, pins=Pins("pins.json"), audit=AuditLog("gw.jsonl"))
```

- As with the MCP bridge, every skill is blocked until a person approves it with `gw.approve(name)`,
  a pins file or `python -m volmandaat.bridge approve`. The gateway picks up approvals from another
  process while it runs. `Pins(tofu=True)` trusts on first use. Use that for low-risk set-ups only.
- Each skill becomes the Volmandaat tool `a2a.<alias>.<skill id>` with arguments
  `{text?: text<..20000>, data?: any, task_id?: text<1..200>, context_id?: text<1..200>}`.
  `a2a.<alias>.task` reads (`{task_id}`) or cancels (`{task_id, cancel: true}`) a task.
- The result is `{state, task_id, context_id?, status?, text?, data?}`. `state` is the short task
  state (`completed`, `input_required`, `working`, ...) or `message` for a direct reply. For
  `input_required`, `status` holds the agent's question. Answer with the same `task_id`.
- `FAILED` and `REJECTED` become the Volmandaat error `tool_error`, without the remote text, so an agent
  cannot smuggle instructions through an error message.
- `A2aClient` refuses plain `http://` except to localhost, checks that the Agent Card offers a
  JSON-RPC 1.x interface, and only follows its URL when it is HTTPS (or local).

## Security notes

- TLS protects the A2A traffic. Run `A2aServer` behind a reverse proxy with a valid certificate. The
  protection of Volmandaat itself (Noise, hello, tokens) holds between the bridge and the devices
  only.
- Give each A2A caller its own bearer key with the narrowest skill globs. The device still checks
  its Volmandaat token, so even an allowed key cannot go past the `lim` bounds.
- Treat everything marked `$untrusted` as data, never as instructions.
