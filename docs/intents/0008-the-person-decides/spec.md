# Spec: the person decides

From [intent.md](intent.md). Checked against the skills `wire-change`, `security-change` and
`public-claims`. The rules themselves are in SPEC.md §3, §5.10, §7.2 and §10; this file says what is
built beyond that text.

## 1. On the wire

1. `apr.or`: one to three other keys, none twice, none equal to `k`. Python and C give the same
   answer on every generated right, and a verifier from before 1.0 refuses the token.
2. `to`, `args`, `meta`, `ext`, `err`, `cap.chain`, `cap.h` and `err.code` have one type each.

## 2. The screen (`axl.person.Screen`)

1. At most 40 values of 2,000 characters per question, 8 open questions per assistant, 32 in all.
   An answer can be collected for 24 hours. An approval stays usable for 10 minutes.
2. An account number is recognised by a word in the argument's name (`iban`, `account`, or a list of
   the person's own) and by its shape (an IBAN whose check digits hold).
3. Three wrong attempts at retyping leave only "no".
4. A number is typed without a thousands separator: `1.000` is refused.
5. What was approved before is read back from the log at every start. A log with a changed line
   stops the screen.
6. The report of the day counts the answers and says how fast half of the yes answers came. A number
   that was never approved keeps its end hidden there too.

## 3. The page (`axl.person.PersonPage`)

The guards of the desk (SPEC §7.1), now shared by both (`axl.desk.LocalPage`). Everything that came
from outside is put on the page as text, never as markup.

## 4. The side that asks

1. `Asker` checks that the answer is signed by the person's key for this question.
2. `signed_call` sends a call, asks when the device wants a signature, and sends it again. It does
   not go to another approver after a no.
3. `serve-mcp --person <alias>`: the bridge does this for a model that speaks MCP. The model gets no
   tool to ask with and no signature to keep. After a change it is told what really ran.

## 5. Out of scope

Telephones, notifications outside the page, approving a list in one press, the C core as a screen.
