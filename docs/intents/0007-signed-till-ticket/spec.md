# Spec: a till ticket that proves itself

From [intent.md](intent.md). Checked against the skills `security-change` (receipts, text from
outside, limits) and `public-claims`. Nothing on the wire changes.

## 1. A tool that keeps its own receipt (`axl.bridge`)

1. `add_tool(..., seal=True)`: the handler is called as `handler(args, caller, seal)`.
   `seal(result)` signs the receipt of this run for that result (SPEC §5.12) and returns it.
2. The result the handler sealed is the result that is sent, and the receipt in `meta.rcpt` is
   the one the handler got: one run, one receipt. It is sent only when the call asks for it.
3. `seal` works once per run, and only for a caller with a key; otherwise the call fails with
   `tool_error` and the tool decides what it had already done.
4. A sealed receipt carries no `log` field: the entry of this call is not in the log yet.
5. A dry run does not reach the handler. A plan step is sealed for the step's own call.
6. SPEC §5.12 says so, and says what a verifier must do who needs to know which tool answered:
   check the receipt against the call as well as the result.

## 2. The till's book (`axl.till.Till`)

1. A registration is a sale or a refund. Each gets the next number of one unbroken series, the
   shop's VAT number, the till's name, the time, its lines, its total and `prev`: sixteen bytes
   that name the registration before it together with that one's receipt.
2. A line is `[reference, quantity, amount, rate]`, all four always present: the amount is
   the line's total in cents, VAT included; a discount is a line with a negative amount. The
   rate is 0, 6, 12 or 21. A caller writes a line as `{ref, qty, amount, rate}`.
3. A registration is written to a hash-chained file together with its receipt, in one write,
   before it is answered. Before writing, the till checks its own signed form the way a
   stranger would (§4); a form that does not pass is not written and not answered. A file
   whose chain does not hold stops the till; a file that could not be written refuses every
   later registration.
4. A refund names the sale it takes back. It is refused when that number is not a sale of this
   book, and when it takes back more of a reference at a rate than the sale still holds.
5. `close` makes the daily report: till, time, its own unbroken number, the period, the first
   and last registration, the sum of the lines, the total of discounts and refunds, the net
   takings with VAT, the same per VAT rate, and the last eight characters of the signature of
   the last registration. A report is signed and kept like a registration.
6. Limits: 64 lines per registration, amounts under 100 million cents, references of 1 to 32
   characters without control characters, numbers of at most eight positions (then a new
   book starts), a signed form of at most 4,096 bytes.
7. A report is not part of the chain of registrations. A report taken out of the file shows at
   the next report, not before.

## 3. Tools (`add_till_tools`)

1. `till.sell`, `till.refund` and `till.close` register and are sealed. `book.ticket {nr}`
   gives a stored registration in its signed form with what was refunded on it since;
   `book.report {nr?}` gives a stored report in its signed form; `book.day {first, last}`
   gives the signed forms of a run of registrations, at most 64 per call.
2. Each is a tool of its own, so a right can cover selling without refunding, and a right on
   `book.*` reads and nothing else.
3. The names are fixed, because a ticket is checked against the call that made it. One host
   serves one till, and the till's key is the key the host signs with.

## 4. Checking (`verify_ticket`, `verify_report`, `verify_day`)

1. `pack(record, receipt)` is the signed form: one deterministic CBOR item. `verify_ticket`
   takes it and the till's public key and needs nothing else.
2. The receipt must be the one of exactly the call that makes this record: `till.sell` with
   these lines, `till.refund` with these lines and that number, or `till.close`
   (`call_of(record)`). A receipt the same key gave for another call is not a ticket. Without
   this, a plan that returns a map shaped like a ticket would get a signature that passes.
3. It refuses: another signer, a changed byte anywhere, a second encoding of the same values,
   a record whose lines do not add up to its total, a Belgian VAT number whose check digits
   fail, a form larger than 4,096 bytes.
4. It returns the record, the eight characters, and one booking row per VAT rate (amount with
   VAT, base, VAT; rounded half up per rate).
5. `verify_day(report, forms, key)` also checks that the registrations are the ones the report
   names, in order, without a gap, each chained to the one before, that the last one is the
   one the report ends at and carries its eight characters, and that their sums are the
   report's.

## 5. Claims (`add_claim_tools`)

1. `exp.claim {ticket}` checks a signed form against the tills the office trusts, each with
   the shop it may sign for, and puts it on a follow-up list under shop, till and number.
2. The same ticket a second time changes nothing and says who was first. A refund is not a
   claim. A ticket of an unknown till, or of a till that signs for another shop, is refused.
3. Text from the ticket (references) comes back marked as outside data.

## 6. Out of scope

Drawing a QR code, payment, a customer's identity, registered cash systems (GKS), the C core.
