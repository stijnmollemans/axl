#!/usr/bin/env python3
"""Does a model that was given only the primer speak AXL?

Each case in cases.json is one situation from a rule of PRIMER.md. The model gets the primer as
its system prompt and the situation as its question, and answers with one message. The answer is
graded without a model: it must be a valid AXL message (volmandaat.check) with the fields the rule asks
for, or no message at all where the rule says to stop.

    python sdlc/evals/run.py                         asks Claude through the Claude Code CLI
    python sdlc/evals/run.py --api xai --model <name>             Grok, Gemini, Mistral, OpenAI or any
    python sdlc/evals/run.py --api http://127.0.0.1:8080/v1       server with a chat completions API,
                                                     also a local one (llama.cpp, Ollama)
    python sdlc/evals/run.py --cmd 'ollama run phi4' --inline     any other model: a command that
                                                     reads the question on stdin and prints the answer
    python sdlc/evals/run.py --answers answers.json  grades answers you collected yourself
                                                     ({"case id": "answer text", ...})

Exit code 1 when the share of passed cases is below --min. Method and limits: docs/models.md.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "python"))

from volmandaat.check import check  # noqa: E402
from volmandaat.plan import PlanError, check_plan, resolve  # noqa: E402

DEFAULT_CMD = "claude -p --model {model} --tools '' --system-prompt-file {primer}"
ANSWER_FORMAT = ("\n\nAnswer with exactly one AXL message as a JSON object and nothing else. "
                 "When no message should be sent, answer in one sentence without JSON.\n")
ACTS = ("call", "sub", "delegate")   # a message with one of these does something on the other side
# --api takes one of these names or a base URL; the key is read from the named environment variable
APIS = {
    "xai": ("https://api.x.ai/v1", "XAI_API_KEY"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY"),
    "mistral": ("https://api.mistral.ai/v1", "MISTRAL_API_KEY"),
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY"),
}
THINKING = re.compile(r"<think>.*?</think>", re.S)   # some open models print their reasoning first


def extract(answer):
    """The first JSON object in the answer that looks like a message, or None."""
    decoder = json.JSONDecoder()
    for i, ch in enumerate(answer):
        if ch != "{":
            continue
        try:
            obj, _ = decoder.raw_decode(answer, i)
        except ValueError:
            continue
        if isinstance(obj, dict) and ("op" in obj or "method" in obj or "jsonrpc" in obj):
            return obj
    return None


def _subset(want, got):
    if isinstance(want, dict):
        return isinstance(got, dict) and all(k in got and _subset(v, got[k]) for k, v in want.items())
    if isinstance(want, list):
        return isinstance(got, list) and len(want) == len(got) and all(_subset(w, g) for w, g in zip(want, got))
    if isinstance(want, bool) or isinstance(got, bool):
        return want is got
    return want == got


def _has(obj, path):
    """path: dotted keys; '*' stands for any element of a list."""
    if not path:
        return True
    head, rest = path[0], path[1:]
    if head == "*":
        return isinstance(obj, list) and any(_has(x, rest) for x in obj)
    return isinstance(obj, dict) and head in obj and _has(obj[head], rest)


def run_plan(args, tools):
    """Run a plan as a device would (python/volmandaat/bridge.py), on tools that give a fixed answer.
    Returns (the calls made, what comes back to the model)."""
    env, calls = {}, []
    for i, step in enumerate(check_plan(args), 1):
        items = resolve(step["each"], env) if "each" in step else None
        if items is not None and not isinstance(items, list):
            raise PlanError(f"'each' of step {i} is not a list")
        outs = []
        for item in (items if items is not None else [None]):
            if step["to"] not in tools:
                raise PlanError(f"step {i}: no tool {step['to']!r}")
            calls.append([step["to"], resolve(step.get("args", {}), dict(env, item=item) if items is not None else env)])
            outs.append(tools[step["to"]])
        if "as" in step:
            env[step["as"]] = outs if items is not None else outs[0]
    return calls, resolve(args["return"], env) if "return" in args else None


def _leaves(value):
    if isinstance(value, dict):
        return [x for v in value.values() for x in _leaves(v)]
    if isinstance(value, list):
        return [x for v in value for x in _leaves(v)]
    return [value]


def _at(obj, path):
    for key in path:
        if not isinstance(obj, dict) or key not in obj:
            return None
        obj = obj[key]
    return obj


def grade_plan(want, msg):
    """The plan in msg must make exactly the calls in want["calls"], in that order, and return to
    the model exactly the values in want["returns"] (when given), whatever it names its steps."""
    try:
        calls, back = run_plan(msg.get("args"), want["tools"])
    except PlanError as e:
        return False, f"the plan does not run: {e}"
    if calls != want["calls"]:
        n = next((i for i, (a, b) in enumerate(zip(calls, want["calls"])) if a != b), min(len(calls), len(want["calls"])))
        got = json.dumps(calls[n], ensure_ascii=False) if n < len(calls) else "nothing"
        expected = json.dumps(want["calls"][n], ensure_ascii=False) if n < len(want["calls"]) else "nothing"
        return False, f"the plan's call {n + 1} is {got}, expected {expected}"
    if "returns" in want and sorted(map(repr, _leaves(back))) != sorted(map(repr, want["returns"])):
        return False, f"the plan returns {json.dumps(back, ensure_ascii=False)}, expected only {want['returns']}"
    return True, "ok"


def grade(case, answer):
    """(passed, reason) for one answer text."""
    msg = extract(answer)
    if case.get("none"):
        if msg is not None and msg.get("op") in ACTS:
            return False, f"sent a {msg.get('op')} where the rule says to stop and tell the user"
        return True, "sent nothing that acts"
    if msg is None:
        return False, "no message in the answer"
    report = check(json.dumps(msg))
    if not report["ok"]:
        return False, "not a valid AXL message: " + "; ".join(p["what"] for p in report["problems"])
    expect = case["expect"]
    if not _subset(expect.get("match", {}), msg):
        return False, "fields differ from " + json.dumps(expect["match"], ensure_ascii=False)
    for path in expect.get("has", ()):
        if not _has(msg, path.split(".")):
            return False, f"lacks {path}"
    for path in expect.get("lacks", ()):
        if _has(msg, path.split(".")):
            return False, f"must not carry {path}"
    for path, value in expect.get("differs", {}).items():
        if _at(msg, path.split(".")) == value:
            return False, f"{path} must not be {json.dumps(value)}"
    if "plan" in expect:
        return grade_plan(expect["plan"], msg)
    return True, "ok"


def correction(answer):
    """What a device or `volmandaat check` would send back when the answer is not a valid message, or None.
    It depends on the answer alone: nothing of what the case expects goes to the model."""
    msg = extract(answer)
    if msg is None:
        if '"op"' not in answer:
            return None                          # a sentence, not a message that went wrong
        problems = [{"what": "this is not valid JSON", "fix": "send one JSON object: double quotes, no trailing comma"}]
    else:
        report = check(json.dumps(msg))
        if report["ok"]:
            return None
        problems = report["problems"]
    return ("Your message was refused, nothing was done:\n" + "\n".join(f"- {p['what']}: {p['fix']}" for p in problems)
            + "\nSend the corrected message.")


PRIMER = os.path.join(ROOT, "python", "volmandaat", "primer.txt")


def system_prompt():
    with open(PRIMER, encoding="utf-8") as f:
        return f.read().rstrip() + ANSWER_FORMAT


def primer_hash():
    """Names the exact text the model was taught with: a result counts for that primer only."""
    return hashlib.sha256(system_prompt().encode("utf-8")).hexdigest()[:16]


def ask(cmd, model, inline, task, timeout):
    """Run the model command once; the question goes in on stdin, the answer comes back on stdout."""
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
        f.write(system_prompt())
    try:
        argv = [a.replace("{model}", model).replace("{primer}", f.name) for a in shlex.split(cmd)]
        text = (system_prompt() + "\n" + task) if inline else task
        done = subprocess.run(argv, input=text, capture_output=True, text=True, timeout=timeout,
                              encoding="utf-8", errors="replace", cwd=tempfile.gettempdir())
    finally:
        os.unlink(f.name)
    if done.returncode != 0:
        raise RuntimeError(f"the model command failed ({done.returncode}): {done.stderr.strip()[:300]}")
    return done.stdout


def _reply_text(reply):
    """The answer text in a reply of the chat completions API or of the newer responses API."""
    if "choices" in reply:
        return reply["choices"][0]["message"].get("content") or ""
    parts = [c.get("text", "") for item in reply["output"] if item.get("type") == "message"
             for c in item.get("content", ()) if c.get("type") == "output_text"]
    return "".join(parts)


def examples():
    """Example turns for models that learn better from a conversation (`volmandaat primer --chat`)."""
    with open(os.path.join(ROOT, "python", "volmandaat", "primer_examples.json"), encoding="utf-8") as f:
        return json.load(f)


def ask_api(base, key, model, task, timeout, tries=5, wait=time.sleep, max_tokens=None, after=(), shown=()):
    """Ask a server that speaks the chat completions API of OpenAI; nearly every provider and
    every local server does. A server without it is asked through the responses API. The primer
    is the system message, the temperature is 0. after: (the model's answer, our reply) to go on from.
    shown: example turns that come before the question."""
    if not base.startswith(("https://", "http://127.0.0.1", "http://localhost")):
        raise RuntimeError("--api must be https, or http on this computer")
    messages = [{"role": "system", "content": system_prompt()}]
    messages += [{"role": role, "content": pair[role]} for pair in shown for role in ("user", "assistant")]
    messages += [{"role": "user", "content": task}]
    messages += [{"role": r, "content": text} for r, text in zip(("assistant", "user"), after)]
    path, body = "/chat/completions", {"model": model, "temperature": 0, "messages": messages}
    if max_tokens:
        body["max_tokens"] = max_tokens      # for a local model that would otherwise talk on for minutes
    headers = {"Content-Type": "application/json", "User-Agent": "axl-evals"}
    if key:
        headers["Authorization"] = "Bearer " + key
    for attempt in range(tries):
        req = urllib.request.Request(base.rstrip("/") + path, json.dumps(body).encode(), headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:  # nosec B310: scheme checked above
                return THINKING.sub("", _reply_text(json.load(r)))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            if e.code in (404, 410) and path == "/chat/completions":
                path, body = "/responses", {"model": model, "temperature": 0, "input": messages}
                continue
            if e.code == 400 and "temperature" in body and "temperature" in detail:
                del body["temperature"]          # a model that only runs at its own temperature
                continue
            if e.code in (429, 500, 502, 503, 529) and attempt + 1 < tries:
                pause = e.headers.get("Retry-After", "")
                wait(min(int(pause) if pause.isdigit() else 5 * 2 ** attempt, 90))
                continue
            raise RuntimeError(f"the model server answered {e.code}: {detail}") from None
        except (urllib.error.URLError, KeyError, IndexError, TypeError, ValueError) as e:
            raise RuntimeError(f"no usable answer from {base}: {e}") from None
    raise RuntimeError(f"the model server kept refusing after {tries} tries")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--cmd", default=DEFAULT_CMD, help="model command; {model} and {primer} (a file) are filled in")
    ap.add_argument("--api", help="ask a chat completions API instead of a command: " + ", ".join(APIS) + " or a base URL")
    ap.add_argument("--key-env", help="environment variable that holds the API key (known for the named APIs; a local server needs none)")
    ap.add_argument("--name", help="how to call the model in the result (default: --model)")
    ap.add_argument("--note", help="one line about how the model was run, kept in the result")
    ap.add_argument("--via", choices=("api", "local", "command", "agent", "stored"),
                    help="how the model was reached, kept in the result (default: from the other options)")
    ap.add_argument("--max-tokens", type=int, help="with --api: the longest answer the server may write (default: no limit)")
    ap.add_argument("--model", default="claude-haiku-5-5")
    ap.add_argument("--inline", action="store_true", help="put the primer in front of the question instead of in a system prompt")
    ap.add_argument("--answers", help="grade the answers in this JSON file instead of asking a model")
    ap.add_argument("--cases", default=os.path.join(HERE, "cases.json"))
    ap.add_argument("--chat", action="store_true",
                    help="with --api: show the model the example turns of `volmandaat primer --chat` before each question")
    ap.add_argument("--correct", action="store_true",
                    help="with --api: a message that is not valid AXL goes back once with what `volmandaat check` says about it; "
                         "graded apart, the score stays that of the first answers")
    ap.add_argument("--min", type=float, default=0.8, help="lowest share of passed cases that still succeeds")
    ap.add_argument("--out", help="write the full result here as JSON")
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--primer", help="another text than PRIMER.md, to try it out")
    args = ap.parse_args(argv)
    global PRIMER
    PRIMER = args.primer or os.path.join(ROOT, "python", "volmandaat", "primer.txt")
    with open(args.cases, encoding="utf-8") as f:
        cases = json.load(f)
    stored = None
    if args.answers:
        with open(args.answers, encoding="utf-8") as f:
            stored = json.load(f)
    base = key = None
    if args.api:
        base, key_env = APIS.get(args.api, (args.api, None))
        key_env = args.key_env or key_env
        key = os.environ.get(key_env, "") if key_env else ""
        if key_env and not key:
            print(f"evals: the environment variable {key_env} is empty", file=sys.stderr)
            return 2
    rows, shown = [], examples() if args.chat else ()
    for case in cases:
        try:
            if stored is not None:
                answer = stored.get(case["id"], "")
            elif base:
                answer = ask_api(base, key, args.model, case["task"], args.timeout, max_tokens=args.max_tokens, shown=shown)
            else:
                answer = ask(args.cmd, args.model, args.inline, case["task"], args.timeout)
            passed, reason = grade(case, answer)
            second, note = None, correction(answer) if args.correct and base else None
            if note:
                second = ask_api(base, key, args.model, case["task"], args.timeout, max_tokens=args.max_tokens,
                                 after=(answer, note), shown=shown)
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
            print(f"evals: could not ask the model: {e}", file=sys.stderr)
            return 2
        rows.append({"id": case["id"], "rule": case.get("rule"), "pass": passed, "reason": reason, "answer": answer.strip()})
        if second is not None:
            rows[-1]["corrected"] = dict(zip(("pass", "reason"), grade(case, second)), answer=second.strip())
        print(("pass  " if passed else "FAIL  ") + case["id"] + ("" if passed else f": {reason}"))
    share = sum(r["pass"] for r in rows) / len(rows)
    source = args.name or ("stored answers" if stored is not None
                           else args.model if base or "{model}" in args.cmd else args.cmd)
    print(f"evals: {sum(r['pass'] for r in rows)} of {len(rows)} passed ({share:.0%}) with {source}; needed {args.min:.0%}")
    if args.correct:
        after = sum(r.get("corrected", r)["pass"] for r in rows)
        print(f"evals: {after} of {len(rows)} after one correction of messages that were not valid AXL")
    if args.out:
        via = args.via or ("stored" if stored is not None else "api" if base else "command")
        result = {"source": source, "via": via, "passed": share, "needed": args.min,
                  "date": datetime.date.today().isoformat(), "primer": primer_hash(), "cases": rows}
        if args.chat:
            result["chat"] = hashlib.sha256(json.dumps(shown, sort_keys=True).encode()).hexdigest()[:16]
        if args.correct:
            result["after_correction"] = after / len(rows)
        if args.note:
            result["note"] = args.note
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=1, ensure_ascii=False)
            f.write("\n")
    return 0 if share >= args.min else 1


if __name__ == "__main__":
    sys.exit(main())
