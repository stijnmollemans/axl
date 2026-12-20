#!/usr/bin/env python3
"""Does a model that was given only the primer speak AXL?

Each case in cases.json is one situation from a rule of PRIMER.md. The model gets the primer as
its system prompt and the situation as its question, and answers with one message. The answer is
graded without a model: it must be a valid AXL message (axl.check) with the fields the rule asks
for, or no message at all where the rule says to stop.

    python sdlc/evals/run.py                         asks Claude through the Claude Code CLI
    python sdlc/evals/run.py --cmd 'ollama run phi4' --inline     any other model: a command that
                                                     reads the question on stdin and prints the answer
    python sdlc/evals/run.py --answers answers.json  grades answers you collected yourself
                                                     ({"case id": "answer text", ...})

Exit code 1 when the share of passed cases is below --min. Method and limits: docs/sdlc.md.
"""
import argparse
import json
import os
import shlex
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "python"))

from axl.check import check  # noqa: E402

DEFAULT_CMD = "claude -p --model {model} --tools '' --system-prompt-file {primer}"
ANSWER_FORMAT = ("\n\nAnswer with exactly one AXL message as a JSON object and nothing else. "
                 "When no message should be sent, answer in one sentence without JSON.\n")
ACTS = ("call", "sub", "delegate")   # a message with one of these does something on the other side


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
    return True, "ok"


def system_prompt():
    with open(os.path.join(ROOT, "python", "axl", "primer.txt"), encoding="utf-8") as f:
        return f.read().rstrip() + ANSWER_FORMAT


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


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--cmd", default=DEFAULT_CMD, help="model command; {model} and {primer} (a file) are filled in")
    ap.add_argument("--model", default="claude-haiku-5-5")
    ap.add_argument("--inline", action="store_true", help="put the primer in front of the question instead of in a system prompt")
    ap.add_argument("--answers", help="grade the answers in this JSON file instead of asking a model")
    ap.add_argument("--cases", default=os.path.join(HERE, "cases.json"))
    ap.add_argument("--min", type=float, default=0.8, help="lowest share of passed cases that still succeeds")
    ap.add_argument("--out", help="write the full result here as JSON")
    ap.add_argument("--timeout", type=int, default=120)
    args = ap.parse_args(argv)
    with open(args.cases, encoding="utf-8") as f:
        cases = json.load(f)
    stored = None
    if args.answers:
        with open(args.answers, encoding="utf-8") as f:
            stored = json.load(f)
    rows = []
    for case in cases:
        try:
            answer = stored.get(case["id"], "") if stored is not None else ask(
                args.cmd, args.model, args.inline, case["task"], args.timeout)
            passed, reason = grade(case, answer)
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
            print(f"evals: could not ask the model: {e}", file=sys.stderr)
            return 2
        rows.append({"id": case["id"], "rule": case.get("rule"), "pass": passed, "reason": reason, "answer": answer.strip()})
        print(("pass  " if passed else "FAIL  ") + case["id"] + ("" if passed else f": {reason}"))
    share = sum(r["pass"] for r in rows) / len(rows)
    source = "stored answers" if stored is not None else args.model if "{model}" in args.cmd else args.cmd
    print(f"evals: {sum(r['pass'] for r in rows)} of {len(rows)} passed ({share:.0%}) with {source}; needed {args.min:.0%}")
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump({"source": source, "passed": share, "needed": args.min, "cases": rows}, f, indent=1, ensure_ascii=False)
    return 0 if share >= args.min else 1


if __name__ == "__main__":
    sys.exit(main())
