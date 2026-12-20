# Measure the primer on other models than Claude

Author: Stijn Mollemans asked; written down by Claude
Status: built

## Problem

The site says that an assistant such as Claude speaks AXL and that "any other model can learn
the language from the primer". Stijn asked whether that was tested on Grok or Gemini. It was
not: the evals of the primer can only ask Claude, and no model had been measured at all.

## Outcome

The same sixteen situations can be asked of any model: behind an API (Grok, Gemini, Mistral,
OpenAI), or an open model on the computer itself without a key. What was measured stands in a
table on the site and in a guide, and the text claims no more than the table shows.

## Who and what it touches

- Readers of the site, the README and the guides: the claim about other models changes.
- `sdlc/evals`, a new workflow, `site/build.py`, `site/index.html`, `docs/models.md`.
- The wire format: no. The C core: no. The package `axl`: no.

## Constraints

- No new dependency for the package or for the evals themselves: the API is asked with the
  standard library. The open models need `llama-cpp-python`, for that job only.
- A key never stands in the repository or in a log; it is read from the environment.
- Every number on the site comes from a stored result that a test grades again.
- The cases hold no personal data, so they can be sent to any provider.

## Open questions

- Grok and Gemini need a key from Stijn (`XAI_API_KEY`, `GEMINI_API_KEY`). Until then they are
  named as not measured.
- Whether the primer should change so that small models do better. Not part of this intent.
