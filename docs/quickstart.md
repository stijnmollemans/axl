# Quickstart for developers

In about ten minutes you have a device that checks an agent's rights itself. You need Python 3.10 or newer on
Windows, Linux or macOS. Do you only want to use an assistant? Then read the [first steps](first-steps.md)
([Nederlands](eerste-stappen.md), [français](premiers-pas.md)).

## 1. Install and look

```sh
git clone https://github.com/stijnmollemans/axl
cd axl/python
pip install -e ".[test]"
volmandaat demo                      # or: python -m volmandaat demo --lang nl
```

Without git, one line does the same:
`pip install "https://github.com/stijnmollemans/axl/archive/refs/heads/main.zip#subdirectory=python"`.
Without installing at all, run from `axl/python` with `PYTHONPATH=.`
(PowerShell: `$env:PYTHONPATH="."`), which needs only `pip install cryptography`.

The demo runs over a real encrypted channel on your machine. An owner gives an assistant a right to use a
lamp. The lamp refuses what is outside that right and signs a receipt. After the owner withdraws the right, it
refuses everything.

## 2. One message, three forms

```sh
volmandaat check   '{"v":1,"op":"call","id":7,"to":"lamp.set","args":{"pct":40}}'
volmandaat encode  '{"v":1,"op":"call","id":7,"to":"lamp.set","args":{"pct":40}}'    # 25 bytes, as hex
volmandaat explain '{"v":1,"op":"call","id":7,"to":"lamp.set","args":{"pct":40}}'    # the sentence a person reads
```

You will use `volmandaat check` a lot at first. It says what is wrong with a message and prints the repair,
also when the message is in the format of another protocol:

```
$ volmandaat check '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"lamp.set","arguments":{"pct":40}}}'
not valid Volmandaat:
  - this is a JSON-RPC request (tools/call), not a Volmandaat message: write op, to and args at the top level; no jsonrpc, method or params
repaired:
  {"v":1,"op":"call","id":3,"to":"lamp.set","args":{"pct":40}}
means: Call lamp.set with pct = 40 (#3).
```

It repairs the shape only (a field under another name, a number sent as text). It never guesses
which tool or verb you meant.

## 3. A device, a right and an agent

The whole program is forty lines, in [`python/examples/quickstart.py`](../python/examples/quickstart.py). These
are the parts:

```python
owner, device, agent = Signer(), Signer(), Signer()      # three parties, three keys

host = ToolHost(device, owner.public, name="lamp")       # the device trusts rights signed by the owner
host.add_tool("lamp.set", "Switch the lamp and set its brightness.",
              "{on?: bool, pct?: int<0..100>}", lamp_set)   # the schema is checked before your function runs
server = serve("127.0.0.1", 0, device, KeyPair(), host.handle)

token = issue(owner, agent.public, "lamp.*", ["call", "discover"], time.time() + 3600,
              lim={"pct": [0, 60]}, rsc=device.public)   # this agent, this device, up to 60 %, one hour

conn = connect("127.0.0.1", server.address[1], agent, static=KeyPair(), expect_peer=device.public)
conn.request({"v": 1, "op": "call", "id": conn.next_id(), "to": "lamp.set",
              "args": {"pct": 90}, "cap": {"chain": ["b64:" + m.b64e(token)]}})
# -> {"op": "error", "err": {"code": "denied", "msg": "argument 'pct'=90 outside [0, 60]"}}
```

- The device does the checking. A bridge or an agent in between cannot make a right larger.
- With `expect_peer` you say which key the device must have. Nobody can sit in the middle then.
- The right names the agent's key (`aud`) and the device's key (`rsc`). A copy does not work for another agent or
  on another device.

You can add these with one field each:

| You want | Add | Read |
| --- | --- | --- |
| Check without running | `"meta": {"dry": true}` | SPEC §15.2 |
| A retry that never runs twice | `"meta": {"idem": "<your key>"}` | SPEC §15.3 |
| Many steps in one message | call `axl.plan` with `steps` and `return` | SPEC §15.1 |
| Only some fields back | `"meta": {"pick": ["path"]}` | SPEC §15.4 |
| A budget over many calls | `issue(..., bud={"n": 5})` or `{"sum": {"amount": 5000}}` | [certainty](certainty.md) |
| A second signature on one call | `issue(..., apr={"k": approver_key})` | [certainty](certainty.md) |
| Proof signed by the device | `"meta": {"rcpt": true}` | [certainty](certainty.md) |
| Rights and budgets that survive a restart | `ToolHost(..., state="dir")` | [certainty](certainty.md) |
| Post-quantum or hybrid | `security="hybrid"` on both ends | [security modes](security-modes.md) |

## 4. Give it to a language model

The model writes JSON. Your code turns that into binary and encrypts it. These files help the model:

| File | What it is |
| --- | --- |
| `volmandaat primer`, or [primer.txt](https://stijnmollemans.github.io/axl/primer.txt) | the text for the system prompt, about 1,300 tokens |
| `volmandaat schema`, or [axl.schema.json](https://stijnmollemans.github.io/axl/axl.schema.json) | JSON Schema of a message, for structured output or a validator |
| `volmandaat errors --json`, or [errors.json](https://stijnmollemans.github.io/axl/errors.json) | every error code, what it means, what to do next, and whether a retry is safe |
| [llms.txt](https://stijnmollemans.github.io/axl/llms.txt) | the summary and the links, for a model that reads the site |

A loop that sends mistakes back to the model:

```python
from volmandaat import primer
from volmandaat.check import check
from volmandaat.explain import catalog_text

tools = conn.request({"v": 1, "op": "discover", "id": conn.next_id(), "cap": cap})["res"]["items"]
prompt = primer() + "\nTools:\n" + catalog_text(tools)      # one line per tool: far fewer tokens than JSON

report = check(model_output)                 # the model's JSON, as text
msg = report.get("message") or report.get("fixed")
if msg is None:
    feedback = report["problems"]            # hand these back to the model, each one names its fix
else:
    reply = conn.request(dict(msg, id=conn.next_id(), cap=cap))   # your code adds the right, never the model
```

The model never holds a key or a right, because your runtime adds `cap`. Text inside `{"$untrusted": ...}`
comes from outside, and the primer tells the model not to follow it. Should a person approve an action first?
Show them `explain(msg, "nl")`. That sentence is made from the message that you send.

## 5. Connect an assistant you already use

Claude Desktop and Claude Code speak MCP. The bridge shows Volmandaat devices to them as MCP tools, and
shows any MCP server to Volmandaat agents and chips. Steps and the configuration block:
[MCP bridge](mcp-bridge.md). For agents that speak A2A: [A2A bridge](a2a-bridge.md).

## 6. On a chip

The C core uses the same bytes. It is C99 without malloc, about 40 kB on a Cortex-M4:

```sh
cd c && make test && make example
```

Builds for ARM, RISC-V, Windows and old processors, and the examples for a lamp, a pump and an
8-bit freezer thermometer: [c/README.md](../c/README.md).

## When the first try fails

| You see | Cause | Do |
| --- | --- | --- |
| `discover needs a capability` | no `cap` in the message | add `"cap": {"chain": [...]}`; a device shows nothing to a stranger |
| `token not addressed to this peer` | the right names another agent key (`aud`) | issue the right for the key that opened the channel |
| `unknown capability hash` | `{"h": ...}` was sent before the full chain on this channel | send `{"chain": [...]}` once per channel, the hash after that |
| `denied: argument ... outside [...]` | the call is outside the limits of the right | if you want to allow it, issue a wider right |
| `changed` | a tool's description differs from what a person approved | approve it again (`volmandaat bridge approve`) |
| `... the handshake did not complete ...` at `connect` | the two ends use different security modes or patterns. The text names the mode of this end | set the same `security=` and `pattern=` on both ends, because they are not negotiated |
| tests skipped | optional packages are missing | `pip install -e ".[test]"`. Hybrid and post-quantum need `cryptography>=48` |

## Status

Volmandaat is experimental. We reviewed it ourselves with the help of AI, and there has been no independent audit
yet. The bank, the ledger, the lamp and the pump in the tests are simulated. The messages, rights, encryption and
logs are real. Do not use it where a mistake can put people in danger, and read the [disclaimer](../DISCLAIMER.md).
