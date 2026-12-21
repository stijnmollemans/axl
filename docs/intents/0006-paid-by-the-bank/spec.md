# Spec: paid means the bank says so

From [intent.md](intent.md). Nothing here changes SPEC.md: these are tools on a door.

## 1. Reading a statement (`axl.bank.read_coda`)

- Input: bytes, at most 4 MiB. Lines of exactly 128 positions, ended by LF or CR LF; UTF-8 or
  Latin-1. Anything else, a control character, a version other than 2, an unknown line type or
  lines out of order is refused with the line number (`BankError`, as a tool: `tool_error`).
- One record per statement: `account` (a valid IBAN, or outside text and then a problem), `cur`,
  `nr`, `date`, `old`, `new`, `out`, `in`, `count`, `holder`, `key`, and `ok`, `problems`, `notes`.
- Recomputed, each a problem when it fails: `old + in - out = new`; the totals and the number of
  lines of the last record; the sequence of the movements; the statement's account.
- A movement: `n` (and `d` for a part of a collective transfer), `amount` (negative is out),
  `date`, `value`, `code`, `bank`, `ref` or `text`, `iban`, `name`, `pay`. `ref` is set only for a
  structured communication (types 101, 102) or an ISO 11649 reference (type 100) whose check
  digits hold. Names and free text are `$untrusted`; an account is plain only when it is a valid IBAN.
- `pay` is false for a total (transaction type 1 or 2) and for a breakdown (8, 9): the parts of
  a collective transfer are the payments.

## 2. Settling (`axl.bank.settle`, tool `bank.settle`)

- Only statements from the door's folder, and only when every one adds up and is of one of the
  door's accounts. A file that fails is named under `held_back` and nothing is taken from it.
  `bank.settle` takes no statement from the caller (`invalid_args`).
- A payment (amount below zero, `pay`, with `ref`) is compared with the items of the follow-up
  list whose data holds that `ref`:

| Situation | Result |
| --- | --- |
| no item | counted under `unknown` |
| several items | flagged `reference` |
| the item already has a proof of this same line | counted under `known`, nothing changes |
| the item already has another proof | flagged `twice` |
| the item is not in state `booked` | flagged `state` |
| the amount is not the item's `payable` | flagged `amount` |
| the statement names the counterparty's account and it is not the item's `iban` | flagged `account` |
| otherwise | the item moves from `booked` to `paid` with the proof; counted under `paid` |

- A payment without `ref` is counted under `free`. Money coming in is counted under `in`, and
  flagged `returned` when it carries the reference of an item.
- The answer: counts, `sum`, at most 50 flagged payments (`for_a_person` is their number),
  `held_back`, and the `mark` of the list. Flagged texts never quote the statement.
- The proof: `account`, `statement` (year and number), `line`, `date`, `amount`, and `to` when
  the statement names the counterparty's account.

## 3. A state only the door sets (`Worklist(proven=...)`)

- A step to a proven state without proof is refused; `todo.step` cannot carry a proof, so no
  caller reaches that state. A proof on another state is refused.
- A proof is a flat object of at most eight numbers and short codes (letters, digits and
  `. / : _ + -`, no spaces). It is written in the file with the step and shown in `todo.get`.

## 4. The mark

- `todo.open` answers with `mark`: the number of the file's last line and the first 16
  hexadecimal digits of that line's hash. `since: <mark>` on `todo.open` is refused
  (`tool_error`) when the file does not hold that line with that hash.
- `verify_followup(path, flow, since=mark)` does the same check outside a door.

## 5. Two documents with one number (`inv.list`)

- All files of the inbox are read before any is answered. When two documents carry the same
  seller and number with different contents and that number is not on the follow-up list yet,
  both are flagged `copy`. When it is on the list, the list decides as before.
