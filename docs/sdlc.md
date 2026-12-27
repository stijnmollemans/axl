# How a change is made here

AI agents write most of Volmandaat, under the direction of one person. This page says how an idea
becomes a change on `main`, what an agent may do by itself, and where a person decides. It follows
Anthropic's [AI-native SDLC playbook](https://claude.com/blog/the-ai-native-sdlc-playbook). That is
a loop of six stages, and each stage leaves a file that the next one reads.

## The loop

| Stage | What it leaves behind | In this repository |
| --- | --- | --- |
| Plan | `intent.md`: what is wanted and why | [`docs/intents`](intents/README.md), one folder per change |
| Design | `spec.md`: what will be true afterwards, checked against the rules | the same folder. The rules are the skills in `.claude/skills` |
| Build | `plan.md`, then code and tests | [`CLAUDE.md`](../CLAUDE.md) for the agent, the skills, a gate hook, a verifier |
| Test | proof that the plan's last section holds | the commands in `CLAUDE.md`, CI on four systems, evals of the primer |
| Deploy | a reviewed change on `main` | [`REVIEW.md`](../REVIEW.md). Pushes to `main` build the website and the [app](../app/README.md). A numbered release waits for a person |
| Maintain | a finding, which becomes a new intent | weekly fuzzing, CodeQL, Scorecard, Dependabot, size limits for chips |

A fix (a test that fails, then passes) needs no intent. Anything larger starts with one.
The first change that went through the whole loop is
[0001](intents/0001-mode-mismatch-hint/intent.md).

## The files an agent follows

| File | What it is |
| --- | --- |
| [`CLAUDE.md`](../CLAUDE.md) | One page: the map, the commands that prove a change, the rules, the mistakes made before. `AGENTS.md` points other models to it |
| `.claude/skills/wire-change` | The order of work when bytes on the wire change |
| `.claude/skills/security-change` | The rules when a security property is touched |
| `.claude/skills/public-claims` | The rules for text and numbers the public reads |
| `.claude/agents/verifier.md` | A helper that checks a change against its plan and reports. It never fixes anything |
| `.claude/hooks/gate.py` | A gate that runs before every command and edit of an agent (below) |

When an agent makes a mistake twice, the mistake goes into `CLAUDE.md`. That file may not grow past
one page. `python sdlc/check.py` fails when it does, and also when it names a file that is gone.

## Who may do what

| What | Who | How it is enforced |
| --- | --- | --- |
| Text, tests, tools, examples, a fix | an agent, through a pull request it merges once the proof passes | GitHub, see below |
| The wire format, a handshake, rights, the C core | an agent, with intent, spec, plan and a failing test first. Stijn Mollemans reviews afterwards | CI, the skills, `REVIEW.md` |
| A release: a tag, a GitHub release, a package upload (`.github/workflows/publish.yml`, started by hand) | a person | the gate refuses it |
| The app's installers (the release `app`, replaced on every change of `main`) | a workflow, asked for by Stijn Mollemans | `.github/workflows/app.yml` installs and runs each file first |
| Rewriting or deleting `main` | a person | GitHub and the gate refuse it |
| Vendored code in `c/third_party`, `NOTICE`, the licences | a person | the gate refuses it |

GitHub takes nothing on `main` except a pull request that is up to date with `main` and in which
these checks are green: CodeQL, the static analyses, the audit tests and the sanitizers. They are
the ones that run on every pull request. The other workflows run only when their files change, so
GitHub cannot require them. Look at them yourself before you merge. A job that gets another name
must also get it in the [rule](https://github.com/stijnmollemans/axl/rules/30072122), or every pull
request waits for the old one.

The gate is a Claude Code hook (`.claude/settings.json`). It works when Claude Code is started in
the repository folder. A person lifts it for one session by starting that session with
`AXL_RELEASE_APPROVAL` set to their name. It catches mistakes. It does not stop someone who wants to
get around it, because a shell has more ways to write a file than a pattern can list.

## Evals: does a model learn Volmandaat from the primer?

The primer ([PRIMER.md](../PRIMER.md)) is the text from which a model learns Volmandaat. The evals test how
well that works with twenty-six situations, sixteen on single rules of the primer and ten complex ones
(`sdlc/evals/cases.json`). The model gets the primer and one situation, and answers with one
message. A program grades the answer. It must be a valid message with the fields
the rule asks for, or no message where the rule says to stop.

```sh
python sdlc/evals/run.py                                   # Claude, through the Claude Code CLI
python sdlc/evals/run.py --api xai --model <name>          # Grok, Gemini or any chat completions API
python sdlc/evals/local.py ai/llama3.2:3B-Q4_K_M           # an open model on this computer, no key
python sdlc/evals/run.py --answers answers.json            # answers you collected yourself
```

Which models were measured, with every answer, is in [models.md](models.md). The bar for Claude in
CI is 80 percent. The cases show whether a model understands a rule. They do not measure how often
it slips in long work.

In CI (`.github/workflows/sdlc.yml`) the evals run every Monday and whenever the primer or the
agent files change, once the repository has a secret named `CLAUDE_CODE_OAUTH_TOKEN` (from
`claude setup-token`, uses a Claude subscription) or `ANTHROPIC_API_KEY`. The same secret turns
on a review by Claude on pull requests (`.github/workflows/claude-review.yml`). Without it both
are skipped and say so. Other models have a workflow of their own (`models.yml`, see
[models.md](models.md)). Every mistake a model makes in real use becomes a new case.

## What we watch

| Sign | Where to read it |
| --- | --- |
| A change passes CI the first time | Actions, the run of the commit |
| The same mistake twice | a new line under "Mistakes made before" in `CLAUDE.md` |
| Share of eval cases passed | the `evals` job, artifact `evals-result`, and per model in [models.md](models.md) |
| A finding became a fix | the audit reports in [`docs/audits`](audits), each finding with its test |

## Not done, and why

- A model that watches production. Volmandaat is a library and runs no service of its own. There is
  nothing to watch except CI, and CI already gives the same answer every time.
- Managed settings that an engineer cannot override. They suit an organisation with a platform team.
  Here the gate lives in the repository, where a contributor can read it.
