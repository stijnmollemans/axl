# Spec: an office that works with its own files

From [intent.md](intent.md). Nothing here changes SPEC.md: these are tools on a door, and a window for the person.

## 1. Whose invoice it is (`add_invoice_tools(..., buyer=)`)

- `buyer` is the VAT number of the client file. An invoice that names another number gets the problem `buyer: addressed
  to another company`. One that names no number gets `buyer: no number of the customer on the invoice`.

## 2. The supplier list (`suppliers.py`)

- A list of numbers, each with the accounts that a person confirmed, in a hash-chained file.
- With `add_invoice_tools(..., suppliers=)` an invoice gets a problem when its sender has no number, is not on the list,
  or asks for money on an account that was not confirmed for it. An invoice without an account passes the account check.
- `import_csv` reads an export of a bookkeeping package: a column with the number and one with the IBAN, found by their
  titles. A row with wrong check digits is left out and counted.
- No tool for an assistant adds to the list.

## 3. The office folder (`office.py`)

- `office.json` holds the client files: number, name, VAT number, own accounts, and whether the assistant may see it.
- Each client file has its own folder with invoices, statements, a follow-up list, a supplier list and proposals.
- Every tool of the door takes `client`, a whole number. A right with `lim` on `client` is a right to one client file.
  A client file that is closed for the assistant answers as one that does not exist.

## 4. Proposals

- `book.propose`: up to 100 invoices with a ledger account. Only an invoice without problems, or one a person
  accepted, can be proposed, and not one that is booked or waits in another proposal.
- `pay.propose`: up to 100 booked invoices. Name and account come from the supplier list, amount and reference from the
  checked invoice. Refused: a credit note, another currency, a direct debit, a card payment, no confirmed account, an
  invoice that was put in a payment file and did not come back.
- A person approves all or some of the lines. Each line is checked again at that moment. A change since the proposal
  stops the whole approval.
- Approved bookings give one CSV file and move the invoices to `booked`. Approved payments give one SEPA file
  (pain.001.001.09). An invoice becomes `paid` only by a bank statement.
- A person can take back a payment file that was not sent to the bank.

## 5. The payment file (`sepa.py`)

- One debtor account, one day, amounts in euro, letters of the SEPA set only. It is valid against the ISO 20022 schema.

## 6. The window and Claude

- The app has a view "My office" for all of this. It can show a notification when a proposal comes in.
- `volmandaat office mcp` is the MCP server for Claude. The app shows the settings to paste.
