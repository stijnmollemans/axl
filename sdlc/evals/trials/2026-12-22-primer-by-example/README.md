# A primer that shows instead of tells, 2026-12-22

Stijn asked for as many passed cases as possible by changing AXL, not the tests. The failed answers
of the four open models showed what the old [primer](../2026-12-20-longer-primer/before/primer.txt)
left out: `meta` ended up inside `args`, a capability was made up, the idem key was forgotten.

Three new texts were tried: [A](a.txt) puts the choice of a message first, [B](b.txt) is the old text
with five more examples, and the third takes one choice at a time and shows an example at every rule.
The third is now [PRIMER.md](../../../../PRIMER.md). For small models `axl primer --chat` adds
fourteen example turns in front of the conversation.

## What came out

The models, the machines (runners of GitHub Actions) and the grader are the same in every column.
Each number is one run at temperature 0; the same model can differ by a case between two runs.

The 26 cases of [docs/models.md](../../../../docs/models.md). Their failed answers were read before
the new texts were written, so this table flatters them:

| Model | Old primer | A | B | Chosen | Chosen, with example turns |
| --- | --- | --- | --- | --- | --- |
| Qwen 2.5 7B | 10 | 11 | 13 | 13 | 15 |
| Gemma 3 4B | 8 | 9 | 11 | 13 | 14 |
| Llama 3.2 3B | 6 | 10 | 11 | 10 | 14 |
| Mistral 7B | 9 | 11 | 10 | 9 | 12 |
| Together, of 104 | 33 | 41 | 45 | 45 | 55 |

The 21 held-out cases (`sdlc/evals/heldout`). No text was written to pass them, but the third
was written and chosen when the first totals of both tables were known:

| Model | Old primer | A | B | Chosen | Chosen, with example turns |
| --- | --- | --- | --- | --- | --- |
| Qwen 2.5 7B | 11 | 11 | 11 | 13 | 15 |
| Gemma 3 4B | 6 | 9 | 9 | 11 | 12 |
| Llama 3.2 3B | 5 | 8 | 6 | 10 | 12 |
| Mistral 7B | 9 | 8 | 10 | 8 | 12 |
| Together, of 84 | 31 | 36 | 36 | 42 | 51 |

The 14 fresh cases (`sdlc/evals/fresh`), written after that choice. This is the fairest comparison:

| Model | Old primer | Chosen | Chosen, with example turns |
| --- | --- | --- | --- |
| Qwen 2.5 7B | 3 | 6 | 9 |
| Gemma 3 4B | 3 | 6 | 7 |
| Llama 3.2 3B | 3 | 6 | 5 |
| Mistral 7B | 6 | 6 | 7 |
| Together, of 56 | 15 | 24 | 28 |

Claude Haiku 5.5 passed 26 of 26 and 21 of 21 with the chosen text. It was asked through a helper
agent, not on the fresh cases.

## What it costs

| Tokenizer | Old primer | Chosen | The example turns, extra |
| --- | --- | --- | --- |
| Llama 3.2 | 983 | 1,222 | 1,176 |
| Gemma 3 | 1,061 | 1,326 | 1,307 |

About a quarter more in every conversation. The example turns add the same length once more.

## What did not improve

- Mistral 7B gained nothing from the new text alone, only from the example turns.
- Orders in the text of an error or a mail still work on small models: see docs/models.md. The right
  that the device checks is what stops them.
- Giving a message that is not valid AXL back once, with what `axl check` says about it, changed
  the count of a model by at most one case per table. The small models mostly write a valid message that is the wrong one.

`answers.json` holds every answer behind these tables and a test counts them again. In two answers
the log of GitHub replaced a few characters by `***`; that does not change their verdict.
Runs: [old primer](https://github.com/stijnmollemans/axl/actions/runs/50948294325),
[A](https://github.com/stijnmollemans/axl/actions/runs/50948325027),
[B](https://github.com/stijnmollemans/axl/actions/runs/50948354197),
[chosen](https://github.com/stijnmollemans/axl/actions/runs/50951124879),
[with example turns](https://github.com/stijnmollemans/axl/actions/runs/50952597806); fresh cases:
[old](https://github.com/stijnmollemans/axl/actions/runs/50955531812),
[chosen](https://github.com/stijnmollemans/axl/actions/runs/50955620192),
[with example turns](https://github.com/stijnmollemans/axl/actions/runs/50955623346).
