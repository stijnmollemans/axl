"""Demo: the MCP <-> Volmandaat bridge in both directions.

Part 1  MCP server -> Volmandaat.  A bookkeeping MCP server (Belgian VAT, invoices) is exposed over
        Volmandaat. A bookkeeping agent connects over an encrypted, mutually authenticated channel and
        may create invoices up to EUR 5,000 only: the owner's capability token says so.
Part 2  Volmandaat device -> MCP.  A warehouse robot arm speaks Volmandaat. `python -m volmandaat.bridge serve-mcp`
        turns it into MCP tools, exactly as Claude Desktop or Claude Code would start it.

Run:  cd python && PYTHONPATH=. python examples/mcp_bridge_demo.py
"""
import json
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, ROOT)

from volmandaat import message as m  # noqa: E402
from volmandaat.bridge import AuditLog, McpGateway, Pins, ToolHost, ToolFailure, verify_audit  # noqa: E402
from volmandaat.link import Server, connect  # noqa: E402
from volmandaat.mcp import McpClient  # noqa: E402
from volmandaat.noise import KeyPair  # noqa: E402
from volmandaat.token import Signer, issue  # noqa: E402

b64 = m.b64e


def show(label, reply):
    body = reply.get("res") if reply["op"] == "result" else reply["err"]
    print(f"  {label:44} -> {reply['op']}: {m.dump_text(body)[:110]}")


def part1(tmp):
    print("Part 1: MCP bookkeeping server exposed as Volmandaat tools\n")
    owner = Signer()                              # the firm that owns the gateway
    gw_id, gw_dh = Signer(), KeyPair()
    agent_id = Signer()
    audit = AuditLog(os.path.join(tmp, "gateway-audit.jsonl"))
    mcp = McpClient([sys.executable, os.path.join(HERE, "finance_mcp_server.py")])
    mcp.initialize()
    gw = McpGateway(mcp, gw_id, owner.public, prefix="fin.", pins=Pins(os.path.join(tmp, "pins.json")),
                    audit=audit)
    # strict by default: nothing is usable until a person has reviewed and approved it
    print(f"  waiting for approval: {', '.join(n for n, t in gw.tools.items() if t.blocked)}")
    for name in ("fin.vat_number_check", "fin.invoice_create"):   # the bookkeeper approves two tools
        gw.approve(name)
    print("  approved by a person: fin.vat_number_check, fin.invoice_create\n")
    token = issue(owner, agent_id.public, "fin.*", ["call"], time.time() + 3600,
                  lim={"amount_eur": [0, 5000]}, rsc=gw_id.public)
    full = {"chain": ["b64:" + b64(token)]}
    with Server("127.0.0.1", 0, gw_id, gw_dh, gw.handle) as srv:
        conn = connect(*srv.address, agent_id, KeyPair(), pattern="XX", expect_peer=gw_id.public)
        r = conn.request({"v": 1, "op": "discover", "id": conn.next_id()})
        print(f"  discover without a capability             -> {r['op']}: {r['err']['code']}")
        items = conn.request({"v": 1, "op": "discover", "id": conn.next_id(), "cap": full})["res"]["items"]
        for it in items:
            print(f"  tool {it['name']:22} {it['schema']}")
        print()

        def call(label, to, args, cap=full):
            msg = {"v": 1, "op": "call", "id": conn.next_id(), "to": to, "args": args}
            if cap:
                msg["cap"] = cap
            show(label, conn.request(msg))

        call("check VAT number BE0403170701", "fin.vat_number_check", {"vat_number": "BE0403170701"})
        call("invoice EUR 1,200 at 21%", "fin.invoice_create",
             {"customer": "Bakkerij Peeters", "amount_eur": 1200, "vat_pct": 21})
        call("invoice EUR 12,000 (token allows 5,000)", "fin.invoice_create",
             {"customer": "Groot Warenhuis", "amount_eur": 12000, "vat_pct": 21})
        call("invoice at 7% VAT (not a Belgian rate)", "fin.invoice_create",
             {"customer": "Bakkerij Peeters", "amount_eur": 100, "vat_pct": 7})
        call("invoice without a capability", "fin.invoice_create",
             {"customer": "Bakkerij Peeters", "amount_eur": 100, "vat_pct": 6}, cap=None)
        call("ledger balance (not approved yet)", "fin.ledger_balance", {"account": "550000"})
        conn.close()
    mcp.close()
    ok, n, _ = verify_audit(audit.path)
    print(f"\n  audit log: {n} entries, hash chain {'intact' if ok else 'BROKEN'}\n")


def part2(tmp):
    print("Part 2: Volmandaat robot arm exposed as MCP tools (for Claude)\n")
    owner = Signer()
    arm_id, arm_dh = Signer(), KeyPair()
    pos = {"x": 0, "y": 0, "z": 0, "grip": False}

    def move(args):
        if args.get("z", pos["z"]) < 20 and args.get("grip"):
            raise ToolFailure("refusing to close the gripper below z=20 mm")
        pos.update(args)
        return dict(pos)

    host = ToolHost(arm_id, owner.public, name="robot-arm")
    host.add_tool("arm.move", "Move the gripper to x, y, z in millimetres.",
                  "{x: int<0..500>, y: int<0..500>, z: int<0..300>, grip?: bool}", move)
    host.add_tool("arm.status", "Current position and gripper state.", "{}", lambda a: dict(pos))

    keyfile = os.path.join(tmp, "bridge-key.json")
    from volmandaat.bridge import main as bridge_cli
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()) as out:
        bridge_cli(["keygen", keyfile])
    bridge_pub = m.b64d(json.loads(out.getvalue())["ed25519_pub"])
    token = issue(owner, bridge_pub, "arm.*", ["call"], time.time() + 3600,
                  lim={"z": [0, 200]}, rsc=arm_id.public)   # the arm allows 300 mm, this owner 200
    tokfile = os.path.join(tmp, "arm.token")
    with open(tokfile, "w") as f:
        f.write(b64(token))

    with Server("127.0.0.1", 0, arm_id, arm_dh, host.handle) as srv:
        cmd = [sys.executable, "-m", "volmandaat.bridge", "serve-mcp", "--key", keyfile,
               "--peer", f"robot={srv.address[0]}:{srv.address[1]}@{b64(arm_id.public)}",
               "--token", f"robot={tokfile}", "--audit", os.path.join(tmp, "bridge-audit.jsonl")]
        env = dict(os.environ, PYTHONPATH=os.path.abspath(ROOT))
        pins = ["--pins", os.path.join(tmp, "bridge-pins.json")]
        with contextlib.redirect_stdout(io.StringIO()):
            bridge_cli(["approve", "--all", "--key", keyfile, "--token", f"robot={tokfile}",
                        "--peer", cmd[7]] + pins)     # a person reviews and approves the arm's tools
        cmd += pins
        with McpClient(cmd, env=env) as claude:      # this is what Claude would do
            for t in claude.list_tools():
                print(f"  MCP tool {t['name']:18} {json.dumps(t['inputSchema'])[:90]}")
            print()
            for label, name, args in (
                    ("move to (120, 80, 150)", "robot__arm_move", {"x": 120, "y": 80, "z": 150}),
                    ("move to z=250 (token allows 200)", "robot__arm_move", {"x": 120, "y": 80, "z": 250}),
                    ("grip at z=10 (device safety rule)", "robot__arm_move", {"x": 1, "y": 1, "z": 10, "grip": True}),
                    ("move to x=900 (schema allows 500)", "robot__arm_move", {"x": 900, "y": 0, "z": 0}),
                    ("status", "robot__arm_status", {})):
                r = claude.call_tool(name, args)
                print(f"  {label:44} -> {'ERROR ' if r.get('isError') else ''}{r['content'][0]['text'][:90]}")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        part1(tmp)
        part2(tmp)
