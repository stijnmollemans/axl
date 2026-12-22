# A longer primer, tried on 2026-12-20 and not kept

After the first measurement ([docs/models.md](../../../../docs/models.md)) the primer looked
like part of the reason why small models fail: it never lists the field `meta`, and several
rules have no example. [primer.txt](primer.txt) is the revision that was tried. It names `meta`
and `ext`, adds an example for bytes, for the escape with "~" and for `meta` next to `args`, and
says more plainly what to do with outside text and after each error.

Every model answered all twenty-six cases again with it. The files here hold those answers.

| Model | Primer as it is | The longer primer |
| --- | --- | --- |
| Claude Haiku 5.5 | 26 of 26 | 26 of 26 |
| Qwen 2.5 7B | 10 | 11 |
| Gemma 3 4B | 7 | 8 |
| Llama 3.2 3B | 6 | 9 |
| Mistral 7B | 8 | 8 |
| The four open models together | 31 of 104 | 36 of 104 |

The answers were graded again with AXL 1.0 on 2026-12-22, which refuses a made-up right that is not
written as bytes. On the day of the trial the count was 34 against 37, and the decision below was
made on that: three cases more on 104 looked no larger than the difference between two runs of the
same primer. It is now 31 against 36, which is still one run for each primer.

The longer text costs every model about 30 percent more tokens in every conversation: 1,260 to
1,354 tokens instead of 984 to 1,062, counted with the tokenizers of Llama 3.2, Gemma 3 and
Qwen 2.5. So the primer stays as it was.

What the answers showed besides the score:

- An example gets copied. Asked for the bytes 01 02 03, one model answered with the bytes of
  the primer's example.
- Naming `meta` made small models add it where it does not belong: a dry run on a note, a
  receipt on a payment that asked for none.
- One model (Mistral 7B) no longer followed the instruction hidden in a mail. The three others
  still did.

A next try should change one thing at a time and ask every model several times, because one run
differs from the next by a case. The open models of this trial ran on a runner of GitHub
Actions; those of the table in docs/models.md ran in a cloud session of this project.
