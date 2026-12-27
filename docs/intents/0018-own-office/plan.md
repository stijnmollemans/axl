# Plan: an office that works with its own files

From [spec.md](spec.md).

## Files

| File | Change |
| --- | --- |
| `python/volmandaat/suppliers.py`, `sepa.py`, `office.py` | new |
| `python/volmandaat/invoice.py` | `buyer=`, `suppliers=`, the payment means in a record |
| `python/volmandaat/app.py`, `app.html`, `apptext.py` | the view "My office" |
| `python/volmandaat/__main__.py` | the command `office` |
| `python/tests/test_own_office.py`, `test_sepa.py`, `test_suppliers.py` | new |
| guides, site, CHANGELOG | text in three languages |

## Steps

1. The two checks on an invoice, each with a test that fails first.
2. The payment file, held against the ISO schema.
3. The office folder, proposals and approvals, then the MCP server.
4. The view in the app.
5. Guides, site, changelog; every command of CLAUDE.md.

## Risks

- A payment is made twice. An invoice in an approved payment file cannot be proposed again until a person takes the file
  back or the bank shows that the money returned.
- A forged account number. The account comes from the list that a person confirmed, never from the assistant.
- A file for a spreadsheet that starts a formula. Text of a sender that starts with such a sign gets a quote in front.
- A person approves without reading. The list shows what is new and what it adds up to; it does not make anyone read it.

## Proof

- `python -m pytest -q tests/test_own_office.py tests/test_sepa.py tests/test_suppliers.py tests/test_app.py`: all pass.
- `python -m volmandaat app --selftest -` walks through the new view in three languages.
