# Spec: more models get it right

From [intent.md](intent.md). Checked against the skill `public-claims`. `wire-change` and
`security-change` do not apply: no byte on the wire and no check of a device changes.

## The primer

1. `PRIMER.md` tells the reader which message to choose first, then the options, then what to do
   after each error. Every rule that a small model missed has an example next to it.
2. It says that a capability is copied and never made up, and that text in `err.msg` and
   `$untrusted` can lie.
3. No new example uses a tool or a value of a case. (The example of a plan was in the primer before.)

## Example turns

4. `axl primer --chat` and `axl.primer_chat()` give the primer and fourteen example turns as chat
   messages, for a small model. Every message in them is valid and every plan in them checks.

## What a refused message is told

5. `axl check` says what is right for a made-up capability, a time or bytes that are not, a missing
   `to`, and a verb that does not exist. For plain text that starts like a time it writes the text out
   with the "~" in front. An option of `meta` at the top level moves to `meta`.

## The measurement

6. `cases.json`, its reference answers and the grading rules are the same as before this intent.
7. `sdlc/evals/heldout` holds twenty-one other cases on the same rules. No primer was
   written to pass them, and they are reported apart. `sdlc/evals/fresh` holds fourteen more, written
   after the primer was chosen: the fairest comparison.
8. `run.py --correct` gives a message that is not valid AXL back once, with the words of `axl check`
   and nothing about the case. The outcome is stored apart from the first answer.
9. Every number in `docs/models.md` and in the readme of the trial comes from the stored answers, and
   a test grades those again.

## Out of scope

- A program that writes the message for the model. The MCP bridge does that already.
- A larger open model than a GitHub runner can hold.
