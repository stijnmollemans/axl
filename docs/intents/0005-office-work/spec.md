# Spec: office work

From [intent.md](intent.md). Checked against the skills `wire-change` (the binding of §7),
`security-change` (text from outside, limits, a local secret) and `public-claims`.

## 1. Invoices (`axl.invoice`)

1. `read_ubl(data)` turns a UBL 2.1 invoice or credit note (the syntax of Peppol BIS Billing 3)
   into a record: kind, number, dates, currency, seller and buyer with name and VAT number, one
   row per VAT rate, net, tax, total, payable, IBAN, payment reference, the number of lines.
2. Every text a sender chose freely (names, the note, the reference when it is not a checked
   number, line descriptions) is marked `$untrusted` in the record.
3. The XML reader refuses a document type declaration, entities, an encoding other than UTF-8,
   more than 1 MiB of input, a depth above 32 and more than 20,000 elements. Embedded
   attachments are counted and not read.
4. `check(record)` recomputes: net + tax = total; the VAT rows add up to net and tax; each row's
   tax is base times rate, rounded half up; payable = total - prepaid + rounding; the lines add
   up to the net amount. It checks a Belgian VAT number, an IBAN, a Belgian structured
   communication and an ISO 11649 reference by their check digits, and the dates. It returns
   `{ok, problems, notes}`; `ok` is true when `problems` is empty. A difference of at most
   0.05 between a row's tax and base times rate is a note, not a problem.
5. `key(record)` is the same for every copy of one invoice (seller, kind, number), and
   `digest(record)` changes when an amount, a date or the account changes.
6. `add_invoice_tools(host, inbox, work)` adds `inv.read` (XML in the call), `inv.check` (a
   record a model read from a scan) and, with an inbox folder, `inv.list`. A file name is never
   a path: only regular `.xml` files directly in the folder whose names hold letters, digits,
   dot, dash and underscore are read, at most 200 per call.
7. With a follow-up list (`work`), `inv.list` marks an invoice that is on the list as `known`,
   and gives a document that has the key of a listed invoice and another digest the problem
   `copy: ...`: it is not offered as clean.

## 2. Follow-up (`axl.followup`)

1. A `Worklist` keeps items by key. `todo.add` with a key that exists changes nothing: it
   returns the item's state, `new: false`, and the names of the data fields that differ.
2. `todo.step` moves an item to a state. A step the flow does not allow is refused with
   `tool_error`, and so is any step on a closed item. A caller may give the state it
   expects (`from`); when the item is elsewhere the step is refused, so two sessions cannot
   both do the same step.
3. `todo.open` lists open items, oldest due date first, at most 100 per call. `todo.get` gives
   one item with its history.
4. States come from the owner's flow and are returned as plain values, with the states that may
   follow. Every text a caller wrote (what, note, text inside data) is returned as `$untrusted`.
5. Every change is one line in a hash-chained file, written before the answer is sent. A file
   whose chain does not hold, or that holds a step its flow forbids, is refused when the list is
   opened. A change that cannot be written is not made in memory either, and every later change
   is refused until a person has looked.
6. Each step records the Ed25519 key of the caller, so the file shows which agent did what.

## 3. A door for the browser (`axl.desk`, SPEC §7)

1. `axl desk` connects to one door with the usual encrypted channel, and listens on the
   loopback address only. It makes a new secret of 32 random bytes at every start and prints
   one address that contains it.
2. `POST <address>/axl` with `Content-Type: application/json` carries one message in text form;
   the answer is the reply in text form. Only `call`, `discover` and `describe` are passed on.
   The desk sets `cap` and `id` itself and removes them from what the page sent, so the page
   never holds the capability.
3. A request is refused, and its body thrown away unseen, when the address is not the
   secret one (compared in constant time), the `Host` header is not the loopback address and
   port, an `Origin` header names another origin, `Sec-Fetch-Site` says `cross-site` or
   `same-site`, the content type is not JSON, or the body is larger than 65,519 bytes. The
   desk sends no CORS headers and answers `OPTIONS` with 403.
4. The page shows the open follow-up items and one box to send a message. It builds every
   value with `textContent`; its content security policy allows no inline or outside script
   except its own, by a nonce.
5. What the desk may do is what its capability allows: budgets, second signatures and
   withdrawals are checked by the door, as for any caller.

## Out of scope

- Optical character recognition, tax advice, sending invoices, Peppol transport.
- An encrypted HTTP or WebSocket binding to another computer; AXL inside the page.
- The C core.

## Concerns raised by the skills

- wire-change 1 and 6: the binding is written in SPEC §7 first. It is local, like the text form
  on stdio, and needs no change in a peer: the door sees an ordinary channel.
- security-change 1: tests for every refusal of §3.3, for the XML limits, for marked text and
  for the broken file are written with the code and fail without the check they test.
- security-change 4: a refused request gets a status and no reason.
- public-claims 1: sizes and times in the guides come from `python/tests/test_office.py`.
