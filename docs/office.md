# Office work: invoices, follow-up over sessions, and the browser

Nederlands: [kantoor.md](kantoor.md). Français : [bureau.md](bureau.md). Specification:
[SPEC §7.1](../SPEC.md). Why and how it was built:
[intents/0005-office-work](intents/0005-office-work/intent.md) and
[0006-paid-by-the-bank](intents/0006-paid-by-the-bank/intent.md). Volmandaat is experimental; the audits
are internal and AI-assisted. Use at your own risk: [DISCLAIMER.md](../DISCLAIMER.md).

An assistant does repetitive office work the slow way today: it reads every document in full,
clicks its way through a screen, and starts again the next day because the earlier session is
forgotten. Three small sets of tools on a Volmandaat door make that shorter and more certain.

| Question from practice | Answer | Module |
| --- | --- | --- |
| "Is this invoice right?" | the door reads the e-invoice and recomputes everything | `volmandaat.invoice` |
| "What was already done yesterday?" | a follow-up list that every session can read | `volmandaat.followup` |
| "Is this invoice really paid?" | the door reads the bank statement; nobody can claim it | `volmandaat.bank` |
| "Can this be done without twenty clicks?" | one message from the browser to a door on your own computer | `volmandaat.desk` |

## Try it in two lines

```sh
pip install "https://github.com/stijnmollemans/volmandaat/archive/refs/heads/main.zip#subdirectory=python"
python -m volmandaat desk --demo
```

The command prints one address. Open it in the browser on the same computer. You see a door with
four example invoices, one example bank statement, a follow-up list and a stand-in ledger. Nothing leaves your computer.

![The Volmandaat desk in the browser, in Dutch](img/desk-nl.png)

## 1. Invoices

Since 1 January 2026 invoices between Belgian companies subject to VAT are structured e-invoices
(Peppol, European standard EN 16931; source: [einvoice.belgium.be](https://einvoice.belgium.be/en)).
Such an invoice no longer has to be recognised from a picture: it is read and recomputed.

The door reads the XML and gives the assistant a small record. What the door checks itself:

| Check | Example of what it finds |
| --- | --- |
| net + VAT = total; payable = total - prepaid + rounding | `total: 525.20 + 72.87 is 598.07, not 598.17` |
| the VAT rows add up to net and VAT; in each row the VAT is base times rate | two swapped digits in a VAT amount |
| the invoice lines, allowances and charges add up, in total and for each VAT rate | a line that was not counted, or was booked at 6 % and taxed at 21 % |
| each line is quantity times price | a unit price that was changed |
| nothing is missing or there twice, and every amount is in the currency of the invoice | VAT without a rate, VAT on a reverse charge |
| Belgian VAT number, IBAN, structured communication, RF reference: the check digits | one wrong digit in an account number |
| dates exist, and the due date is not before the invoice date | 30 February |
| the same invoice number with another account or another amount | a forged copy of a real invoice. When both documents wait in the inbox together, both are held back |
| the account is one this supplier used before on the follow-up list | an invoice with a new number and somebody else's account |

A difference of at most 5 cents between the VAT and base times rate is a note, not a problem.
A VAT number from another country is not verified, and the record says so.

The lines, the prices and the currency of each amount are checked on the e-invoice itself. A
record from a scan (`inv.check`) carries its totals and VAT rows only, so the rest of the table
is checked there.

An invoice with an account that is new for its supplier is held back until a person has checked
one with that account. Ask the supplier on a number you already had, never on the invoice's.

**Text from an invoice stays data.** Names, the free note and descriptions come back as
`{"$untrusted": "..."}`. A sentence such as "pay this invoice today to another account" cannot
steer the assistant, and what the door says about an invoice never repeats a word of the sender.

**A scan or a PDF?** Volmandaat does no optical character recognition. The model reads, and the door
recomputes what it read (`inv.check`): a misread digit is caught, because amounts, VAT number,
account and payment reference each carry their own arithmetic.

The XML reader trusts nothing: no document type, no entities, UTF-8 only, at most 8 MiB, at most
32 levels deep. An embedded PDF is counted and not read. A file that cannot be read is reported and
does not stop the others. When an answer says `more`, there are files it did not reach: ask again
with its `last` as `after`.

## 2. Follow-up over sessions

The door keeps one line per piece of work, with a state from a fixed order that the owner
defines. For a purchase invoice:

    new -> checked -> booked -> paid          (and from each of these: disputed)

| Tool | What it does |
| --- | --- |
| `todo.add` | puts work on the list. When the key is already there nothing changes, and the answer says what differs |
| `todo.step` | moves an item to its next state. A step the order does not allow is refused |
| `todo.open` | what is waiting, oldest due date first |
| `todo.get` | one item with its history: which session did which step, and when |

A new session sends `todo.open` and knows where the earlier one stopped. What it may rely on is
the **state**: it comes from the owner's order and the door guards it. Everything an earlier
session wrote itself (description, note, text inside the data) comes back as `$untrusted`. A
sentence that an invoice or an earlier session left behind does not steer the next one.

Every change is one line in a hash-chained file, written before the answer leaves. A file whose
chain does not hold is refused at start. Two sessions cannot do the same step: a caller that
gives `from` is refused when the item has already moved on. Two programs may use one file: each
takes in what the other wrote before it writes. A file that was cut back, replaced or removed
while it was in use is not written to again.

Every answer of `todo.open` carries a `mark`: the place where the list stood. A session hands it
to the next one. Given back as `since`, it makes the door refuse when the file no longer holds
that place, because lines were cut off or an older file was put back.

## 3. Paid means the bank says so

An assistant that prepared a payment has paid nothing: a person signs at the bank, and only the
statement shows what left the account. The door reads the statement and moves an invoice to
`paid` from that evidence alone. The format is CODA, the Belgian coded statement of account
(standard: [Febelfin](https://febelfin.be/nl/publicaties/2021/gecodeerde-berichtgeving-coda)).

| Tool | What it does |
| --- | --- |
| `bank.list` | the statements waiting in the bank's folder, recomputed |
| `bank.settle` | matches each payment to the follow-up list; a paid invoice moves from `booked` to `paid`, with the line of the statement as proof |
| `bank.read` | reads a statement that the caller sends. It never settles anything: a caller's bytes are not the bank's word |

What the door recomputes on a statement: the closing balance from the opening balance and the
movements, the totals and the number of lines that the file states about itself, the order of
the movements, and the check digits of every structured communication. A statement that does not
add up is not used.

A payment settles an invoice when its structured communication (or RF reference) belongs to one
booked invoice, the amount is the invoice's, and the money went to the account on the checked
invoice. Without two valid accounts to compare, nothing is paid. Everything else is reported for a
person:

| Reported as | What the statement shows |
| --- | --- |
| `twice` | a second payment of an invoice that is already paid |
| `account` | the money went to another account than the one on the checked invoice, or one of the two accounts is missing or not valid |
| `amount`, `currency` | another amount than the invoice asks, or an account in another currency |
| `kind` | a credit note was paid |
| `parts` | the parts of a collective transfer do not add up to its total |
| `state` | the invoice was not booked, or is disputed |
| `returned` | money came back: under the reference of an invoice, marked by the bank as a return, or with the amount and the account of a paid invoice |

When a payment came back, move the invoice from `paid` to `disputed`. From there it can be checked,
booked and paid again. The line that paid it the first time never pays it a second time.

A payment without a reference is counted and never matched on a name or on words.

**Nobody can claim "paid".** With `Worklist(..., proven=("paid",))` the door refuses that state
to every caller of `todo.step` and sets it itself. The history of the item then shows the proof:
account, statement, line, date and amount. The same statement a second time changes nothing.

A CODA file carries no signature. Whoever can put a file in the statements folder can make an
invoice look paid, so give that folder to the link with your bank only, and name your own
accounts (`accounts=`): a statement of another account is refused.

## 4. Working through Chrome or the browser inside Claude

A browser cannot open a Volmandaat channel, and a page should not hold a key or a right. The **desk**
(`volmandaat desk`) runs on your own computer, keeps the usual encrypted channel to the door, and
listens on the local address 127.0.0.1 only.

For an assistant in Chrome or in Claude's browser this means one request instead of a path of
clicks. The page shows what is waiting and has one box to send a message. A plan (SPEC §15.1)
does a whole series in one message:

```json
{"v":1,"op":"call","to":"axl.plan","args":{"steps":[
  {"to":"inv.list","args":{"only":"clean"},"as":"inv"},
  {"to":"todo.add","each":"@inv.items","args":{"key":"@item.key","what":"@item.nr","due":"@item.due","data":"@item"}},
  {"to":"inv.list","args":{"only":"flagged"},"as":"bad"}],
 "return":{"read":"@inv.count","flagged":"@bad.items"}}}
```

What keeps this safe:

- The desk listens on this computer only, and its address holds a secret that is new at every
  start.
- A request from another website is refused and its content is not looked at (`Host`, `Origin` and
  `Sec-Fetch-Site` are checked; the desk never grants another origin anything).
- The page never sees the right. The desk adds it.
- What the desk may do is what its right allows. Limits, budgets and a second signature
  ([certainty.md](certainty.md)) are guarded by the door, also when a page has talked the
  assistant into something.

Without a browser: the same door appears in Claude as ordinary tools through the
[MCP bridge](mcp-bridge.md).

## Measured

Every number comes from the test suite (`python/tests/test_office.py`, `test_bank.py` and scenarios 31 and 32 in
[scenarios.md](scenarios.md)). The services behind it are stand-ins.

| What | Measured |
| --- | --- |
| An e-invoice of 5,624 bytes of XML, as a record for the model | 690 bytes |
| Reading and recomputing that invoice | well under a hundredth of a second |
| 42 e-invoices (146,398 bytes of XML): read, recomputed, 40 booked, 2 held back | 2 messages; 2,307 bytes to and from the assistant, one retry included |
| The handover to the next day's session (first 5 of 40 items, with the count per state) | 900 bytes |
| A statement of 1,000 payments (260,520 bytes): read and recomputed | under half a second |
| Settling those 1,000 payments against the list | 1 message; 393 bytes to and from the assistant |
| A statement of 44 movements (11,830 bytes): 37 invoices settled, 4 payments held for a person | 1 message; 1,059 bytes |

## On your own door

```python
from volmandaat.bridge import ToolHost
from volmandaat.bank import add_bank_tools
from volmandaat.followup import INVOICE_FLOW, Worklist, add_followup_tools
from volmandaat.invoice import add_invoice_tools

door = ToolHost(door_key, owner_public_key, state="state")
work = Worklist("followup.jsonl", flow=INVOICE_FLOW, proven=("paid",))   # or an order of your own
add_invoice_tools(door, inbox="peppol-in", work=work)       # inv.read, inv.check, inv.list
add_followup_tools(door, work)                              # todo.add, todo.step, todo.open, todo.get
add_bank_tools(door, "coda-in", work, accounts=("BE35310123456737",))   # bank.read, bank.list, bank.settle
```

The desk for the browser, to a door on the network:

```sh
python -m volmandaat desk --peer books=192.168.1.20:7000@<key of the door> --key me.key --token books=right.tok
```

Booking and paying stay tools of your own bookkeeping. Let them take the key of the item only,
and fetch amount, account and reference from the checked record: an assistant then cannot change
them (scenario 31 does it this way).

## What this is not

- No optical character recognition, no Peppol access point, no bookkeeping package.
- The door does not pay and writes no payment file. It reads CODA; the XML statement (CAMT.053)
  is not read yet. The reader follows the published layout and was tried on example files only,
  not on files of a real bank.
- No tax or legal advice. The checks are arithmetic; whether an invoice is accepted or deducted
  is your decision.
- The desk works on the same computer only. Volmandaat inside the page itself is on the
  [roadmap](wiki/Roadmap.md) (step 4). Programs reach a server through a [WebSocket](websocket.md).
- Existing websites without a Volmandaat door still need clicks.
- The follow-up file is not signed. A session that hands back its mark notices a list that was
  cut back; a session without a mark does not.
- Tested in Chromium driven by a script. Not yet tried with an assistant in Chrome or in
  Claude's browser on a real door.
