# Spec: measure the primer on other models than Claude

From [intent.md](intent.md). Checked against the skill `public-claims`; `wire-change` and
`security-change` do not apply: nothing on the wire and no security property changes.

## Behaviour

1. `python sdlc/evals/run.py --api <name or base URL> --model <id>` asks a server that speaks
   the chat completions API. The primer and the answer format are the system message, the
   situation is the user message, the temperature is 0.
2. `--api` knows the names `xai`, `gemini`, `mistral` and `openai`, each with its base URL and
   the environment variable of its key. Any other value is a base URL; `--key-env` names the
   variable. An empty key variable ends the run with exit code 2 before anything is sent.
3. A base URL must be `https://`, or `http://` on this computer. Anything else is refused.
4. A reply 429 or 5xx is tried again, at most five times, after the time the server names or a
   growing pause. A reply 400 that names the temperature is tried again without it. A server
   without `/chat/completions` (404 or 410) is asked through `/responses`.
5. Text between `<think>` and `</think>` is removed before grading.
6. `python sdlc/evals/fetch_model.py <repo:tag> <file>` fetches the one GGUF file of a model in
   Docker Hub's namespace `ai/`, refuses a file whose SHA-256 differs from the manifest or from
   `--sha256`, and does not send the registry token to the store it is redirected to.
7. `python sdlc/evals/local.py <repo:tag>` fetches the weights, starts the server of
   llama-cpp-python on 127.0.0.1, runs the sixteen cases and stops the server.
8. A result file names the model, how it was reached (`via`), the date, a hash of the primer as
   the model got it, and every answer.
9. `sdlc/evals/results/*.json` are the published results. A test grades their answers again and
   fails when a stored pass or share differs, or when the cases changed.
10. `python site/build.py` writes `site/models.json` and the table in `docs/models.md` from
    those files. A result made with another primer than today's is marked as such.
11. The site shows the table in English, Dutch and French, says which models are not measured,
    and no page says any more that any model can learn AXL.
12. The workflow `models` runs the open models without a key and Grok and Gemini when their
    secret exists. A low score does not fail a job; an unreachable model does.

## Out of scope

- Changing the primer or the cases.
- Measuring how often a model slips in long work.
- Committing results from CI by itself: a person or an agent adds a result file.

## Concerns raised by the skills

- public-claims rule 1: each number in the table comes from a stored result, graded by a test.
- public-claims rule 3: the page says what is not measured (Grok, Gemini) and how the open
  models ran (a processor, 4-bit).
- public-claims rule 6: the three languages say the same.
