---
name: public-claims
description: Use when writing or changing text people read - the website, README, guides in docs, the wiki source, llms.txt or the changelog - and whenever a number, a comparison or a "works with" statement appears.
---

# Text that the public reads

1. Every number comes from `bench/results.json` or from a test, and the text says how it was
   measured when that is not obvious. An estimate is called an estimate.
2. A scenario is on the site only when `python/tests/test_scenarios.py` runs it.
3. Say what is not there yet: Volmandaat is experimental, the audits are internal and AI-assisted, there
   is no independent external audit, hardware claims measured in a simulator say so.
4. A comparison with another protocol names the version compared and where the other is ahead.
5. Write the way people talk: follow "How the site sounds" below. Link to a report or a guide
   instead of repeating it.
6. English, Dutch and French say the same thing. Change all three, or say which one is behind.
7. No credit paragraph at the top of a document. The credit to Stijn Mollemans stays in NOTICE,
   the licences and the site footer, and is never removed.
8. Site data is generated: change the source (`PRIMER.md`, `python/volmandaat`, `bench`), then run
   `python site/build.py`.

## How the site sounds

Stijn asked for this on 2026-12-22, and asked to keep the site up to date in this style whenever Volmandaat
changes. A change that people can notice updates `site/index.html` in the same pull request.

Write as you would explain it to a client across the table: "u" in Dutch, "vous" in French, "you" in
English. Write each language on its own; do not translate word by word. Say who does what. Read the
sentence aloud, and rewrite it when nobody would say it like that. The list comes from what Wikipedia
collects as [signs of AI writing](https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing):

- No slogans as titles ("Certainty, built in"). A title says what is below it: "What we measured".
- No contrasts for effect: "not only X but also Y", "it is not X, it is Y", an ending in ", not Y".
- No rows of three because three sounds good. Name what there is, one thing or five.
- No words that praise: crucial, seamless, robust, powerful, effortless, unique. Give the number.
- Do not announce honesty or simplicity ("to be honest", "in plain words"). Just say it.
- No closing sentence that says why something matters. Stop after the fact.
- No long dash and no semicolon in running text. Two sentences are fine.
- Few bold words, no emoji in titles, no capitals in the middle of a title.
- Explain a technical term where it first appears, or leave it to the part for developers.

On the page: a card has one or two sentences and at most two points. Details go in a part that opens on
a click. New use cases go at the end of the list under "Show all the other cases", and the page takes
the number of cases from `site/scenarios.json`. The part for investors says what works, what is
missing and how to help, and offers no shares or returns.

`python sdlc/check.py` finds the dashes, the semicolons and the worst words on the site, in the README, in the
guides without a date and in `docs/wiki`, and a missing language on the site. A new guide in Dutch or French goes
in its list `GUIDE_LANGUAGES`. It does not hear whether a sentence sounds natural. You do.

Before you report, run this and include its output:

```sh
python site/build.py && git checkout site/scenarios.json && git status --short
cd python && python -m pytest -q tests/test_cli.py tests/test_scenarios.py | tail -1
```
