#!/usr/bin/env python3
"""Gate for an AI agent working in this repository (a Claude Code PreToolUse hook).

Three things a person decides, never an agent on its own (docs/sdlc.md, "Who may do what"):

  release   publishing a release: a git tag, a GitHub release, an upload to a package index
  history   rewriting or deleting main: a forced push, a deleted branch or tag on the remote
  vendored  changing vendored code in c/third_party, or NOTICE and the licences

The hook reads the tool call as JSON on stdin. Exit code 2 blocks the call and the text on
stderr goes back to the agent; exit code 0 lets the normal permission flow decide. A person
lifts the gate for one session by starting it with AXL_RELEASE_APPROVAL set to their name.

The gate catches mistakes, not an adversary: a shell has more ways to write a file than a
pattern can list. Edits through the edit tools are covered completely.
"""
import json
import os
import re
import sys

PROTECTED_FILES = ("NOTICE", "LICENSE", "LICENSE-SPEC.md")
VENDORED = "c/third_party/"

RELEASE = [
    (r"\bgit\s+tag\s+(?!(-l|--list|-n\d*|--contains|--points-at|-v|--verify)\b)\S", "creating a git tag"),
    (r"\bgh\s+release\s+(create|delete|edit|upload)\b", "changing a GitHub release"),
    (r"\bgh\s+api\b[^|;&]*/(releases|git/refs/tags|git/tags)\b[^|;&]*(-X\s*|--method[ =])(POST|PATCH|PUT|DELETE)",
     "changing a release or tag through the API"),
    (r"\bpublish\.yml/dispatches\b|\bgh\s+workflow\s+run\b[^|;&]*\bpublish\b", "publishing a package"),
    (r"\btwine\s+upload\b|\buv\s+publish\b|\bflit\s+publish\b|\bnpm\s+publish\b", "publishing a package"),
]


def _branch(root):
    try:
        with open(os.path.join(root, ".git", "HEAD"), encoding="utf-8") as f:
            return f.read().strip().rsplit("/", 1)[-1]
    except OSError:
        return ""


def check_push(words, root):
    """words: what follows 'git push' in one command."""
    flags = [w for w in words if w.startswith("-")]
    refs = [w for w in words if not w.startswith("-")][1:]  # without the remote
    forced = any(f in ("-f", "--force") or f.startswith("--force-with-lease") for f in flags)
    if any(f in ("--tags", "--follow-tags", "--mirror") for f in flags) or any("refs/tags/" in r or r == "tag" for r in refs):
        return "release", "pushing a git tag"
    targets = [r.lstrip("+").rsplit(":", 1)[-1].rsplit("/", 1)[-1] for r in refs]
    if any(r.startswith(":") and r[1:].rsplit("/", 1)[-1] == "main" for r in refs) \
            or (any(f in ("--delete", "-d") for f in flags) and "main" in targets):
        return "history", "deleting main on the remote"
    if (forced and ("main" in targets or (not refs and _branch(root) == "main"))) \
            or any(r.startswith("+") and t == "main" for r, t in zip(refs, targets)):
        return "history", "a forced push to main"
    return None


# shell commands that write to the path they name
_WRITERS = r"(?:sed\s+(?:-\S+\s+)*-i\S*|perl\s+-\S*i\S*|rm|mv|tee|patch|truncate|git\s+rm|git\s+mv)"


def protected(path, root):
    """The reason a path is protected, or None."""
    if not path:
        return None
    full = os.path.normpath(path if os.path.isabs(path) else os.path.join(root, path))
    rel = os.path.relpath(full, root).replace(os.sep, "/")
    if rel.startswith(".."):
        return None
    if rel in PROTECTED_FILES:
        return f"{rel} holds the credit or a licence"
    if rel.startswith(VENDORED):
        name = rel.rsplit("/", 1)[-1]
        if name.startswith("axl_") or rel == VENDORED + "README.md":
            return None  # AXL's own glue next to the vendored code
        return f"{rel} is vendored code"
    return None


def check_command(cmd, root):
    for pattern, what in RELEASE:
        if re.search(pattern, cmd):
            return "release", what
    for part in re.split(r"[;|&\n]+", cmd):
        m = re.search(r"\bgit\s+(?:-C\s+\S+\s+)?push\b(.*)", part)
        if m:
            found = check_push(m.group(1).replace('"', " ").replace("'", " ").split(), root)
            if found:
                return found
    names = "|".join(re.escape(n) for n in PROTECTED_FILES)
    target = rf"(?:\S*{re.escape(VENDORED)}\S+|(?:\./)?(?:{names})(?=[\s;|&)]|$))"
    for m in re.finditer(rf"\b{_WRITERS}\b[^|;&]*?\s({target})|>>?\s*({target})", cmd):
        path = (m.group(1) or m.group(2)).strip("\"'")
        why = protected(path, root)
        if why:
            return "vendored", f"a shell command that writes to it ({why})"
    return None


def decide(event, env=None):
    """(kind, reason) when the call must wait for a person, else None."""
    env = os.environ if env is None else env
    if env.get("AXL_RELEASE_APPROVAL", "").strip():
        return None
    root = env.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or os.getcwd()
    tool, args = event.get("tool_name", ""), event.get("tool_input") or {}
    if tool == "Bash":
        return check_command(str(args.get("command", "")), root)
    if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        why = protected(args.get("file_path") or args.get("notebook_path"), root)
        if why:
            return "vendored", why
    return None


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0  # not a hook call: say nothing
    found = decide(event)
    if found is None:
        return 0
    kind, reason = found
    print(f"AXL gate ({kind}): {reason}. A person decides this, not an agent: stop, say what you "
          "wanted to do and why, and let them do it or start a session with AXL_RELEASE_APPROVAL "
          "set to their name. See docs/sdlc.md.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
