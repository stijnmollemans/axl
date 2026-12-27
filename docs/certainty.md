# Budgets, second signatures, withdrawals and receipts

Nederlands: [zekerheid.md](zekerheid.md). Specification: [SPEC §5.9 to §5.12](../SPEC.md). Why we
chose these four: [landscape-2026-12-20.md](landscape-2026-12-20.md). Reviewed in
[audits/2026-12-20-certainty-audit.md](audits/2026-12-20-certainty-audit.md) and, for chips, in
[audits/2026-12-20-c-guard-audit.md](audits/2026-12-20-c-guard-audit.md) (internal, AI-assisted, not
external audits). Use at your own risk: [DISCLAIMER.md](../DISCLAIMER.md).

You give an agent a right, signed by you, with limits on what it may do in one call. In daily work
four more questions come up. Since Volmandaat 0.7 the device answers them itself, also when it has
no connection to anything else.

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
from volmandaat.token import issue

day = issue(owner, agent.public, "pay.send", ["call"], exp=tonight, rsc=bank.public,
            lim={"amount": [0, 500]},                 # per payment
            bud={"sum": {"amount": 5000}, "n": 40})   # all payments together, and how many
```

- The device counts, per right, until the right expires. Bind the right to one device (`rsc`) if the
  budget must hold everywhere. Otherwise every device counts for itself.
- Passing the right on does not make the budget larger. What a helper spends with a right you passed
  on counts against yours. You can give the helper a smaller budget of its own.
- A call counts from the moment the tool starts, whatever the outcome. A refused call, a dry
  run and a repeated answer (`meta.idem`) count for nothing.
- **Per day, week or month**: add `"per"`. `bud={"sum": {"amount": 500}, "per": 86400}` is 500 euro
  a day in a right that can last a year. `per` is a number of seconds or `"month"` (a calendar month
  in UTC). What was left over is not carried along. The refusal says when the call fits again
  (`meta.again`). A clock that is set back opens no period twice. If the clock ran months ahead, the
  right has a single budget left until that date, so give the device a clock it can trust.
- A day starts at `nbf`, so set that to your local midnight. The command line does it for you. When
  the clocks change for summer time, that day starts an hour earlier or later.
- Use whole numbers where you can (cents, millilitres). Decimal amounts are added exactly.
- A call that does not fit gets `over_budget` and the text says what is left.

Command line: `python -m volmandaat.bridge issue ... --max-calls 40 --max-sum amount=5000 --per day`.

## 2. A second signature on one action (four eyes)

```python
right = issue(owner, agent.public, "pay.send", ["call"], exp=tonight, rsc=bank.public,
              apr={"k": manager.public, "free": {"amount": [0, 500]}})
```

Up to 500 the agent pays alone. Above that the bank answers `approval_required` and names the
missing signature and the hash of the call. The manager's app shows the call as a sentence
([SPEC §15.6](../SPEC.md)), and the manager signs it:

```python
from volmandaat.guard import approve

ok = approve(manager, "pay.send", args, aud=agent.public, rsc=bank.public, exp=now + 300)
# the agent repeats the same call with  ext = {"apr": ["b64:" + b64e(ok)]}
```

- The signature is for one exact call, with every argument, by one agent on one device. It lasts a
  few minutes and works once. With another account number, another amount or another agent it is
  refused.
- The approver's app must build the call from what it showed the person. It must never sign a
  hash that the agent sends.
- A dry run (`meta.dry`) tells in advance which signatures a call or a plan will need.
- Without `free`, every call needs the signature. Several rights in a chain can each name an
  approver, and then all of them must sign.
- Not available on a post-quantum channel yet.

- One of several people may be enough: `apr={"k": manager.public, "or": [deputy.public]}`, at most
  three deputies. The log of the device names who signed. A holder that passes the right on cannot
  add a deputy to it.
- Or ask for several: `apr={"k": anna.public, "or": [bram.public, chris.public], "n": 2}` is "two of
  these three". With `n` = 3 every one of them must release, as with locks on a machine in
  maintenance. The device only sees keys, so someone who holds two keys can sign twice. The
  signatures go along in one call, so all must still be valid at that moment.

A ready-made screen for the person who signs, with yes, no and "yes, but changed":
[person.md](person.md).

Command line: `issue ... --approver <key> --deputy <key> --signatures 2 --free amount=0:500`.

## 3. Withdrawing a right

```python
from volmandaat.guard import revoke, revoke_args

record = revoke(owner, token)                       # 147 bytes, cannot be taken back
# any connected party sends it:  call "axl.revoke" with revoke_args(record, [token])
```

- The withdrawal can be signed by whoever issued the right, whoever issued a right above it, and its
  holder.
- Anyone may deliver it. The device can check the record on its own, so a gateway or a colleague's
  agent can bring it to a device you cannot reach.
- Every right that was passed on from the withdrawn right stops with it. A stored answer and a right
  named by its hash stop too. The answer to the holder is `revoked`.
- To give the right again, issue a new one. After a theft, make a new key as well.
- A device that is offline cannot hear a withdrawal. Keep sensitive rights short.
- A small device has room for a limited number of records beneath one right. When that room is
  used up, the device withdraws the right above them instead and says so (`collapsed`). Nothing
  withdrawn comes back to life.

Command line: `python -m volmandaat.bridge revoke --key owner.key --token <token>` prints the record.

## 4. A receipt

Ask for it with `meta.rcpt = true`. The result then carries `meta.rcpt`, 284 bytes signed by the
device. They say who asked, which call it was, what the result was and when.

```python
from volmandaat.guard import verify_receipt

verify_receipt(receipt, device_public_key, "return.file", args, result)   # raises if it does not fit
```

- Anyone can check it, offline, with only the device's public key.
- With `meta.idem`, a retry after a lost answer brings the same receipt, byte for byte.
- It names an entry of the device's log, so a log that is rewritten later no longer matches.
- It covers the whole result. Ask without `meta.pick` if you want to prove the result itself.
- It is evidence signed with the device's key. It is not a qualified electronic signature or time
  stamp under the eIDAS regulation. Its value depends on the applicable law and on who controls that
  key.

Command line: `python -m volmandaat.bridge receipt-verify --device <key> --receipt <receipt>`.

## Running a host

```python
host = ToolHost(device, owner.public, audit=AuditLog("audit.jsonl"), state="state/")
```

`state` is a directory in which the device keeps withdrawn rights, used budgets and used approvals
across restarts (`expose-mcp --state DIR` on the command line). Without it the device only keeps
them in memory and forgets them at a restart. That is fine for a test, and dangerous with money,
medicine or machines. Use one host per state directory. A change that cannot be saved is refused, so
the device never runs a call it could not count.

## On a chip

Since Volmandaat 0.8 the C core does the same on the chip itself, with no computer behind it
(`c/src/axl_guard.c`, example `c/examples/nano_pump.c`, details in
[c/README.md](../c/README.md)). A dosing pump with a few kilobytes of memory counts its own
millilitres, asks for the second signature, obeys a withdrawal and signs its own receipt.

- **Cost.** About 13 kB of program memory, 5 kB of stack while a call is checked, and 3.9 kB of
  memory for two tables of 8 rows and one receipt. Measured with the compiler and under an
  emulator, not yet on a real chip.
- **Your program stores the tables.** They are plain rows that it writes to flash. When a table
  changed, write it before you start the motor or answer. If the write fails, do not start, and
  answer `unavailable`.
- **A chip is stricter than the Python version.** It takes chains of at most 4 rights. It counts
  whole numbers only, such as millilitres or cents, and refuses a fraction. It sums at most 4
  arguments per right.
- **The clock must not go backward.** Keep the highest time you have seen. If a clock
  ran ahead and a withdrawal was lost through it, the device refuses rights it cannot be sure of
  until that time has passed. It does not remember this after a restart. A budget per period that
  was used at that moment stays in that later period.
- **There is little room.** With 8 rows, the fourth withdrawal beneath one right withdraws that
  right itself, and the answer says so. Give rights that end soon, or make the tables larger.
- A message of 512 bytes holds one right with a budget. A chain of two does not fit.

## Tested

Every build of the C core repeats 80 recorded steps from the Python reference. Random calls go
through both and must get the same answer. A fuzzer also sends random input to the chip's code and
keeps its own books to compare.

Six scenarios run in the test suite on every change ([scenarios.md](scenarios.md), 18 to 21, 37 and
38): payments with four eyes and a day budget, a stolen laptop, proof of a filing, a dosing pump
that counts millilitres, a year of orders with a budget per day, and two of three partners who sign. The backends are stand-ins in memory. The rights, signatures, counts
and logs are the real ones.
