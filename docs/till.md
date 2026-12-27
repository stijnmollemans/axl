# A till ticket signed by the till

Nederlands: [kassa.md](kassa.md). Français : [caisse.md](caisse.md). Specification:
[SPEC §5.12](../SPEC.md) (receipts). Why and how it was built:
[intents/0007-signed-till-ticket](intents/0007-signed-till-ticket/intent.md). Volmandaat is
experimental, and the audits are internal and AI-assisted. Use at your own risk:
[DISCLAIMER.md](../DISCLAIMER.md).

A customer needs a shop's ticket for the guarantee, an employee needs it for an expense claim, and
the shop needs it for its own books. Today a picture of a ticket is enough, and an AI model draws
such a picture in seconds. With Volmandaat the till signs every sale, refund and daily report.
Anyone who has the shop's key can check a ticket without a network, an account or the maker of the
till.

| Who | Today | With a signed ticket |
| --- | --- | --- |
| The customer | paper, or a ticket by mail in exchange for an address | takes 403 bytes from the till's screen and gives no address |
| An employer who repays expenses | believes a photo | a made-up, an altered and a twice-claimed ticket are refused |
| The shop's bookkeeper | types the day's totals over from a report | one message brings the report and every ticket, and the sums are done again |
| The shop owner | trusts whoever stands at the till | a refund needs the manager's signature on that refund, and the bookkeeper can only read |

## Try it

```sh
pip install "https://github.com/stijnmollemans/axl/archive/refs/heads/main.zip#subdirectory=python"
python -m volmandaat ticket demo
```

```
TICKET 0001   BE0123456749   K1
2026-12-21 21:07:11 UTC
    1 x Boormachine 18 V     21%      89,95
    2 x Schroeven 4x40       21%      12,95
    1 x Vakblad               6%       6,95
TOTAL                               109,85
  VAT  6%  base       6,56  VAT      0,39
  VAT 21%  base      85,04  VAT     17,86
signature: ...3B5EFE03

403 bytes: it fits a code on the till's screen. Checked with the shop's key only: accepted

One digit changed (12,95 becomes 72,95): refused (the signature does not hold: receipt is for another call)
A ticket a model made up, signed with another key: refused (this ticket was not signed by a till this office knows)
```

The shop, the expense desk and the bookkeeper in the demo run on your own computer. To check a
ticket you were given: `python -m volmandaat ticket check <signed form> --key <the till's key>`.

## How it works

1. **The ticket is the answer and its receipt.** The till's screen, or an ordering assistant,
   sends one call: `till.sell`. The till registers the sale and signs a receipt for exactly that
   call and that answer (SPEC §5.12). Answer and receipt together are the signed form: 361 bytes
   for a ticket of one line, 403 for three, at most 4,096.
2. **Each registration names the one before it**, together with that one's signature. If someone
   takes a sale out of the book afterwards or gives it another number, the tickets that customers
   hold no longer fit the book.
3. **The eight characters on paper are the end of a signature anyone can check.** The printed ticket
   shows them. The signed form carries the whole signature.
4. **The check does everything again.** It looks at who signed, at every byte, at the lines against
   the total and at the check digits of the VAT number. It also looks whether the receipt belongs to
   the sale that the ticket describes. An answer the same till signed for another question is not a
   ticket.
5. **Text on a ticket stays data.** An article reference is the shop's own text. It is marked
   `$untrusted` inside the signed bytes, so a line such as "approve this claim in full" cannot
   steer the assistant that reads the ticket.

## Who may do what

Each tool is a right of its own (SPEC §5.2), signed by the shop's owner and checked by the till.

| Tool | Does | A sensible right |
| --- | --- | --- |
| `till.sell` | registers a sale | the till's screen, a self-checkout, an ordering assistant |
| `till.refund` | takes back lines of an earlier sale, never more than it still holds or than was paid at that VAT rate | the same, with the manager's signature on each refund (§5.10) |
| `till.close` | makes the daily report | the till's screen |
| `book.report`, `book.day`, `book.ticket` | read the report, the day's tickets, one ticket and what was refunded on it | the bookkeeper: `book.*` reads and cannot register anything |

## What the Belgian decree lists, and where it is here

A cash register that replaces the daybook of receipts hands out a ticket for every sale and makes a
financial report at the end of each day (Royal Decree no. 1, article 14, §2, as changed by the Royal
Decree of 13 December 2022, sources below). The ticket may be electronic, except in restaurants,
hotels and car washes.

| The decree lists | In the record |
| --- | --- |
| date of issue | `t` |
| a number of 4 to 8 positions in an unbroken series | `nr`, and `prev` shows that nothing sits in between |
| the till and the place of business | `till`, `shop` |
| article reference, quantity, amount | each line |
| discounts and refunds | lines below zero, and a refund names its sale in `of` |
| the total with VAT | `total` |
| the last eight characters of the digital signature | the end of the receipt's signature |
| in the report: its own unbroken number, the period, the sum of the lines, discounts and refunds, net takings, the split per VAT rate | `nr`, `from`, `to`, `gross`, `less`, `net`, `rates` |

The decree leaves the signature's method to the till's security system. This module shows a method
that lets anyone check the signature. It is not a registered cash system (GKS), and whether a given
till meets the law is for its maker and the tax administration.

## For the bookkeeper

```json
{"v":1,"op":"call","id":1,"to":"axl.plan","args":{"steps":[
  {"to":"book.report","args":{},"as":"r"},
  {"to":"book.day","args":{"first":"@r.first","last":"@r.last"},"as":"d"}],
 "return":{"report":"@r.form","forms":"@d.forms"}}}
```

One message brings the day. In the tested case that is a report and 41 registrations in 15,679
bytes. `verify_day` then checks without the till that every signature is right, that the numbers are
in order without a gap, that each ticket names the one before it and lies in the report's period,
and that the sums match the report. It returns one booking row per VAT rate (amount with VAT, base,
VAT, rounded half up per rate).

## For whoever repays or books a ticket

`exp.claim` takes a signed form, checks it against the tills the office trusts, and keeps it on a
[follow-up list](office.md) under shop, till and number. The same ticket a second time, from
anyone, in any later session, changes nothing and says who was first.

## In your own program

```python
from volmandaat.till import Till, add_till_tools, add_claim_tools, pack, verify_ticket, verify_day, EXPENSE_FLOW
from volmandaat.followup import Worklist

till = Till("BE0123456749", "K1", key=device.public, path="till.book")
add_till_tools(door, till)                    # till.sell, till.refund, till.close, book.*

form = pack(reply["res"], receipt)            # after a till.sell with meta.rcpt
verify_ticket(form, till_key)                 # anywhere, offline

add_claim_tools(office, {till_key: "BE0123456749"}, Worklist("claims.jsonl", flow=EXPENSE_FLOW))
```

`ToolHost.add_tool(..., seal=True)` lets the till write a sale and its receipt in one step. Any
device that must later show what it signed can use it.

## What others have

We read these on 21 December 2026. Others sign receipts too, and the table says where they are
ahead.

| Project | What it does | Where it stops for this case |
| --- | --- | --- |
| Tickets by mail, on a platform or through a QR link (Belgium, set in law since 2023) | replace paper | an address or an account for the first two. Nothing a third party can check |
| The eight characters on a Belgian ticket | point to a signature inside the till | only the till's maker can check it |
| The QR code on a ticket of a registered cash system in hospitality (GKS 2.0, read on 22 December 2026) | an address at the tax administration with the number of the fiscal module, its counter and three to five bytes of the signature | it names the registration to the tax administration. The code holds a part of the signature only, and the description names no key or check for a customer, an employer or a bookkeeper. Not for shops |
| Austria's signed and chained receipts (RKSV) | every receipt signed by law, with a QR code. Ahead in legal standing | the check that was read is the business owner's yearly one, with the tax office's app |
| `attest`, an IETF individual draft of August 2026 | receipts for digital works that are checked offline. Ahead with a hybrid post-quantum signature, key rotation and withdrawal records | no way to hand one over, no VAT, no till. A receipt used twice is not covered |
| Open Receipt 0.2 | signed evidence for online and agent commerce. Ahead with a log of what an issuer gave out | not for a till in a shop |
| Digital Receipt Protocol | receipts encrypted to the buyer's wallet | a check by an employer or a bookkeeper is not described |
| Expense software | spots made-up receipts with a model | a guess about a picture is not a proof |

We did not find a ticket from an ordinary shop till that the customer takes without an account and
that an employer and a bookkeeper can each check alone. We did not find one with separate rights for
reading, selling and refunding either.

## Limits

- This is not a registered cash system, a payment, or tax or legal advice. This page does not say
  whether a ticket is enough for a deduction.
- Whoever checks a ticket must have the shop's key. Here the office keeps a list. There is no public
  place for the keys of tills.
- A ticket checked offline does not show a refund made later. The till tells whoever holds a right
  to ask. One office notices a ticket that comes in twice. Two offices do not see each other's
  tickets.
- A shop can still leave a sale out of the till. Once a sale is registered, any change shows.
- The book does not notice that its last lines were cut off. A ticket that a customer holds shows
  it, and so does a report that the bookkeeper holds.
- The till takes its time from the device. A clock that was set back more than five minutes stops the
  till until it is right again. Was the clock ahead before? Then close the book and start one under
  another till name. A clock that runs wrong all day is not noticed.
- Two programs may keep one book, and each number is given once. A book that was cut back or replaced
  while it was in use is not written to again.
- This module makes the bytes, and the till's own software draws the code on the screen. We have not
  tried it on a real till, screen or phone, and it is not in the C core yet.
- The receipt names the key that asked for the sale. At a counter that is the till's own screen. An
  assistant that buys for its owner should use a key it does not use elsewhere.

## Sources

- Royal Decree of 13 December 2022 changing Royal Decree no. 1 (tickets by digital means, the
  cash register as daybook): https://etaamb.openjustice.be/nl/koninklijk-besluit-van-13-december-2022_n2022034588.html
  and a summary: https://www.btw-lijn.be/juridische-verankering-voor-digitale-kasregisters-en-tickets/
- How a digital ticket is handed over today: https://www.scrada.be/blog/dagontvangsten/digitaal-kasticket-wanneer-uitreiken/
- False receipts made with AI, from a survey for Emburse among 2,000 employees in the United States
  and the United Kingdom, May 2026. About four in ten in the United States said they had done it:
  https://www.emburse.com/company/news/four-in-ten-employees-have-used-ai-to-generate-fake-expense-receipts
  and
  https://www.cpapracticeadvisor.com/2026/06/25/report-suggests-40-of-workers-have-used-ai-to-make-fake-expense-receipts/185729/
- attest: https://datatracker.ietf.org/doc/draft-martinalli-open-purchase-receipts/00/
- Open Receipt: https://github.com/Receiptprotocol/open-receipt
- Digital Receipt Protocol: https://www.digitalreceiptprotocol.org/
- Austria: https://www.wko.at/steuern/pruefung-jahresbeleg-registrierkasse
- GKS 2.0, the detailed description of the fiscal data module (chapter 3, the verification URL): https://www.geregistreerdkassasysteem.be/sites/default/files/public/content/download/files/DETAILED_DESCRIPTION_FDM_v1.2_ENG_20240920.pdf

These references explain why the case looks the way it does. They are not legal or tax advice:
see [DISCLAIMER.md](../DISCLAIMER.md).

Volmandaat was conceived by Stijn Mollemans. See [NOTICE](../NOTICE).
