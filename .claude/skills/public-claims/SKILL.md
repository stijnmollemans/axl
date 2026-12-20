---
name: public-claims
description: Use when writing or changing text people read - the website, README, guides in docs, the wiki source, llms.txt or the changelog - and whenever a number, a comparison or a "works with" statement appears.
---

# Text that the public reads

1. Every number comes from `bench/results.json` or from a test, and the text says how it was
   measured when that is not obvious. An estimate is called an estimate.
2. A scenario is on the site only when `python/tests/test_scenarios.py` runs it.
3. Say what is not there yet: AXL is experimental, the audits are internal and AI-assisted, there
   is no independent external audit, hardware claims measured in a simulator say so.
4. A comparison with another protocol names the version compared and where the other is ahead.
5. Plain words, short sentences. Link to a report or a guide instead of repeating it.
6. English, Dutch and French say the same thing. Change all three, or say which one is behind.
7. No credit paragraph at the top of a document. The credit to Stijn Mollemans stays in NOTICE,
   the licences and the site footer, and is never removed.
8. Site data is generated: change the source (`PRIMER.md`, `python/axl`, `bench`), then run
   `python site/build.py`.

Before you report, run this and include its output:

```sh
python site/build.py && git checkout site/scenarios.json && git status --short
cd python && python -m pytest -q tests/test_cli.py tests/test_scenarios.py | tail -1
```
