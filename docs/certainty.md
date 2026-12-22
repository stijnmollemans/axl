# Certainty around one action: budget, second signature, withdrawal, receipt

Nederlands: [zekerheid.md](zekerheid.md). Specification: [SPEC §5.9 to §5.12](../SPEC.md).
Why these four: [landscape-2026-12-20.md](landscape-2026-12-20.md). Reviewed in
[audits/2026-12-20-certainty-audit.md](audits/2026-12-20-certainty-audit.md) and, for chips, in
[audits/2026-12-20-c-guard-audit.md](audits/2026-12-20-c-guard-audit.md) (internal,
AI-assisted, not external audits). Use at your own risk: [DISCLAIMER.md](../DISCLAIMER.md).

A signed right with limits says what an agent may do in one call. Daily practice asks four more
questions. Since AXL 0.7 the device itself answers them, also without a connection to anything
else.

| Question from practice | Answer | Where it lives |
| --- | --- | --- |
| "How much in total?" | a **budget** | in the right (`bud`), counted by the device |
| "Who else must agree to this one?" | an **approval** by a second person | rule in the right (`apr`), signature with the call (`ext.apr`) |
| "The laptop is gone. How do I stop it?" | a **withdrawal** | one signed record, sent to `axl.revoke` |
| "Can you prove you did it?" | a **receipt** | signed by the device, asked with `meta.rcpt` |

Everything here is in the Python reference (since 0.7) and in the C core for small chips (since
0.8, [On a chip](#on-a-chip) below).

## 1. Budget

```python
from axl.token import issue

day = issue(owner, agent.public, "pay.send", ["call"], exp=tonight, rsc=bank.public,
            lim={"amount": [0, 500]},                 # per payment
            bud={"sum": {"amount": 5000}, "n": 40})   # all payments together, and how many
```

- The device counts, per right, until the right expires. Bind the right to one device (`rsc`)
  if the budget must hold everywhere; otherwise every device counts for itself.
- Passing the right on does not multiply the budget: what a helper spends with a delegated
  right counts against yours. You can give the helper a smaller budget of its own.
- A call counts from the moment the tool starts, whatever the outcome. A refused call, a dry
  run and a repeated answer (`meta.idem`) count for nothing.
- A budget per day is a right per day. Issue a new one each morning.
- Use whole numbers where you can (cents, millilitres). Decimal amounts are added exactly.
- A call that does not fit gets `over_budget` and the text says what is left.

Command line: `python -m axl.bridge issue ... --max-calls 40 --max-sum amount=5000`.

## 2. A second signature on one action (four eyes)

```python
right = issue(owner, agent.public, "pay.send", ["call"], exp=tonight, rsc=bank.public,
              apr={"k": manager.public, "free": {"amount": [0, 500]}})
```

Up to 500 the agent pays alone. Above that the bank answers `approval_required` and names the
missing signature and the hash of the call. The manager's app shows the call as a sentence
([SPEC §15.6](../SPEC.md)) and signs it:

```python
from axl.guard import approve

ok = approve(manager, "pay.send", args, aud=agent.public, rsc=bank.public, exp=now + 300)
# the agent repeats the same call with  ext = {"apr": ["b64:" + b64e(ok)]}
```

- The signature is for one exact call (tool and every argument), one agent, one device, a few
  minutes, and it works once. Another account number, another amount, another agent: refused.
- The approver's app must build the call from what it showed the person. It must never sign a
  hash that the agent sends.
- A dry run (`meta.dry`) tells in advance which signatures a call or a plan will need.
- Without `free`, every call needs the signature. Several rights in a chain can each name an
  approver; all of them are needed.
- Not available on a post-quantum channel yet.

- One of several people may be enough: `apr={"k": manager.public, "or": [deputy.public]}`, at most
  three deputies. The log of the device names who signed. A holder that passes the right on cannot
  add a deputy to it.

A ready-made screen for the person who signs, with yes, no and "yes, but changed":
[person.md](person.md).

Command line: `issue ... --approver <key> --deputy <key> --free amount=0:500`.

## 3. Withdrawing a right

```python
from axl.guard import revoke, revoke_args

record = revoke(owner, token)                       # 147 bytes, cannot be taken back
# any connected party sends it:  call "axl.revoke" with revoke_args(record, [token])
```

- Who may sign: whoever issued the right, whoever issued a right above it, and its holder.
- Who may deliver: anyone. The record and the chain prove themselves, so a gateway or a
  colleague's agent can bring it to a device you cannot reach.
- Everything that was passed on from the withdrawn right stops with it. A stored answer and a
  right named by its hash stop too. The answer to the holder is `revoked`.
- To give the right again, issue a new one. For a stolen device: new key, new right.
- A device that is offline cannot hear a withdrawal. Keep sensitive rights short.
- A small device has room for a limited number of records beneath one right. When that room is
  used up, the device withdraws the right above them instead and says so (`collapsed`). Nothing
  withdrawn comes back to life.

Command line: `python -m axl.bridge revoke --key owner.key --token <token>` prints the record.

## 4. A receipt

Ask with `meta.rcpt = true`. The result carries `meta.rcpt`, 284 bytes signed by the device:
who asked, which call, which result, when.

```python
from axl.guard import verify_receipt

verify_receipt(receipt, device_public_key, "return.file", args, result)   # raises if it does not fit
```

- Anyone can check it, offline, with only the device's public key.
- With `meta.idem`, a retry after a lost answer brings the same receipt, byte for byte.
- It names an entry of the device's log, so a log that is rewritten later no longer matches.
- It covers the whole result. Ask without `meta.pick` if you want to prove the result itself.
- It is evidence signed with the device's key. It is not a qualified electronic signature or
  time stamp under the eIDAS regulation; its value depends on the applicable law and on who
  controls that key.

Command line: `python -m axl.bridge receipt-verify --device <key> --receipt <receipt>`.

## Running a host

```python
host = ToolHost(device, owner.public, audit=AuditLog("audit.jsonl"), state="state/")
```

`state` is a directory in which the device keeps withdrawn rights, used budgets and used
approvals across restarts (`expose-mcp --state DIR` on the command line). Without it they live
in memory, which is fine for a test and wrong for money, medicine or machines. Use one host per
state directory. A change that cannot be saved is refused, so the device never runs a call it
could not count.

## On a chip

Since AXL 0.8 the C core does the same on the chip itself, with no computer behind it
(`c/src/axl_guard.c`, example `c/examples/nano_pump.c`, details in
[c/README.md](../c/README.md)). A dosing pump with a few kilobytes of memory counts its own
millilitres, asks for the second signature, obeys a withdrawal and signs its own receipt.

- **Cost.** About 10 kB of program memory, 5 kB of stack while a call is checked, and 3.9 kB of
  memory for two tables of 8 rows and one receipt. Measured with the compiler and under an
  emulator, not yet on a real chip.
- **You own the storage.** The tables are plain rows that your program writes to flash. The
  rule: when a table changed, write it before you start the motor or answer. If the write
  fails, do not start, and answer `unavailable`.
- **A chip refuses more, never less.** It takes chains of at most 4 rights, it counts whole
  numbers only (millilitres, cents; a fraction is refused), and it sums at most 4 arguments
  per right.
- **The clock must not go backward.** Keep the highest time you have seen. If a clock
  ran ahead and a withdrawal was lost through it, the device refuses rights it cannot be sure of
  until that time has passed. It does not remember this after a restart.
- **Room is small.** With 8 rows, the fourth withdrawal beneath one right withdraws that right
  itself, and the answer says so. Give rights that end soon, or make the tables larger.
- A message of 512 bytes holds one right with a budget, not a chain of two.

## Tested

Every build of the C core replays 60 recorded steps from the Python reference, random calls go
through both and must get the same answer, and a fuzzer drives the chip's code with its own
books beside it.

Four scenarios run in the test suite on every change ([scenarios.md](scenarios.md), 18 to 21):
payments with four eyes and a day budget, a stolen laptop, proof of a filing, and a dosing pump
that counts millilitres. The backends are stand-ins in memory; the rights, signatures, counts
and logs are the real ones.
