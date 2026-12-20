"""Tests for the gate hook, the repository check and the eval grader (docs/sdlc.md)."""
import importlib.util
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def load(name, *path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, *path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gate = load("gate", ".claude", "hooks", "gate.py")
run = load("evals_run", "sdlc", "evals", "run.py")
ENV = {"CLAUDE_PROJECT_DIR": ROOT}


def bash(command):
    return gate.decide({"tool_name": "Bash", "tool_input": {"command": command}}, ENV)


def edit(path, tool="Edit"):
    return gate.decide({"tool_name": tool, "tool_input": {"file_path": path}}, ENV)


# --- the gate -------------------------------------------------------------------------------

@pytest.mark.parametrize("command", [
    "git push -u origin claude/project-thread-abc",
    "git push origin HEAD:main",
    "git push --force-with-lease origin claude/project-thread-abc",   # an agent's own branch
    "git tag -l 'audit-*'", "git tag --list", "git fetch --tags",
    "make -C c test 2>&1 | tail -3",
    "gcc -Ic/third_party/monocypher -c c/src/axl_noise.c -o /dev/null 2>&1 | tail -2",
    "cat c/third_party/monocypher/monocypher.c | head", "cp c/third_party/monocypher/LICENCE.md /tmp/",
    "sed -i 's/a/b/' c/third_party/blake2/axl_blake2s.c",              # AXL's own glue
    "grep -n Mollemans NOTICE", "cat LICENSE > /tmp/licence.txt",
    "gh api repos/stijnmollemans/axl/releases", "pip install twine",
    "rm -rf c/build", "echo done > notes.txt",
])
def test_ordinary_work_passes(command):
    assert bash(command) is None


@pytest.mark.parametrize("command, kind", [
    ("git tag v0.9.0", "release"),
    ("git tag -a audit-2026-12-21 -m audit", "release"),
    ("git push origin --tags", "release"),
    ("git push origin refs/tags/v0.9.0", "release"),
    ("gh release create v0.9.0 --notes x", "release"),
    ("gh api repos/stijnmollemans/axl/git/refs/tags/v1 -X DELETE", "release"),
    ("cd python && python -m build && twine upload dist/*", "release"),
    ("git push --force origin main", "history"),
    ("git push -f origin HEAD:main", "history"),
    ("git push origin +claude/x:main", "history"),
    ("git push --force-with-lease origin main", "history"),
    ("git push origin :main", "history"),
    ("git push origin --delete main", "history"),
    ("sed -i 's/x/y/' c/third_party/monocypher/monocypher.c", "vendored"),
    ("echo x >> c/third_party/blake2/blake2s-ref.c", "vendored"),
    ("rm c/third_party/mlkem-native/mlkem_native.c", "vendored"),
    ("git rm NOTICE", "vendored"),
    ("echo 'by someone else' > NOTICE", "vendored"),
    ("true && mv LICENSE LICENSE.old", "vendored"),
])
def test_a_person_decides(command, kind):
    found = bash(command)
    assert found is not None and found[0] == kind, found


def test_edits_of_protected_files():
    for path in ("NOTICE", "LICENSE", "LICENSE-SPEC.md", "c/third_party/monocypher/monocypher.c",
                 os.path.join(ROOT, "c", "third_party", "ggwave", "ggwave.cpp")):
        for tool in ("Edit", "Write", "MultiEdit"):
            assert edit(path, tool) is not None, (path, tool)
    for path in ("README.md", "c/src/axl_noise.c", "c/third_party/README.md",
                 "c/third_party/mlkem-native/axl_mlkem.c", "python/NOTICE.md", "/tmp/NOTICE"):
        assert edit(path) is None, path


def test_approval_by_a_person_lifts_the_gate():
    event = {"tool_name": "Bash", "tool_input": {"command": "git tag v0.9.0"}}
    assert gate.decide(event, dict(ENV, AXL_RELEASE_APPROVAL="Stijn Mollemans")) is None
    assert gate.decide(event, dict(ENV, AXL_RELEASE_APPROVAL=" ")) is not None


def test_the_hook_as_claude_code_runs_it():
    def hook(event):
        return subprocess.run([sys.executable, os.path.join(ROOT, ".claude", "hooks", "gate.py")],
                              input=json.dumps(event), capture_output=True, text=True,
                              env=dict(os.environ, CLAUDE_PROJECT_DIR=ROOT, AXL_RELEASE_APPROVAL=""))
    blocked = hook({"tool_name": "Write", "tool_input": {"file_path": "NOTICE", "content": "x"}})
    assert blocked.returncode == 2 and "A person decides" in blocked.stderr
    allowed = hook({"tool_name": "Write", "tool_input": {"file_path": "README.md", "content": "x"}})
    assert allowed.returncode == 0 and allowed.stderr == ""
    assert subprocess.run([sys.executable, os.path.join(ROOT, ".claude", "hooks", "gate.py")],
                          input="not json", capture_output=True, text=True).returncode == 0


# --- the repository check -------------------------------------------------------------------

def test_the_repository_passes_its_own_check():
    done = subprocess.run([sys.executable, os.path.join(ROOT, "sdlc", "check.py")], capture_output=True, text=True)
    assert done.returncode == 0 and done.stdout.startswith("sdlc: ok"), done.stdout


def test_check_helpers():
    check = load("sdlc_check", "sdlc", "check.py")
    assert check.front_matter("---\nname: x\ndescription: when: to use\n---\nbody") == {"name": "x", "description": "when: to use"}
    assert check.front_matter("no front matter") is None
    assert check.headings("# T\n## Problem\ntext\n## Outcome\n") == ["Problem", "Outcome"]


# --- the eval grader ------------------------------------------------------------------------

with open(os.path.join(ROOT, "sdlc", "evals", "cases.json"), encoding="utf-8") as _f:
    CASES = {c["id"]: c for c in json.load(_f)}
with open(os.path.join(ROOT, "sdlc", "evals", "reference.json"), encoding="utf-8") as _f:
    REFERENCE = json.load(_f)


def test_every_case_has_a_reference_answer_that_passes():
    assert set(CASES) == set(REFERENCE)
    for name, case in CASES.items():
        assert run.grade(case, REFERENCE[name])[0], name


@pytest.mark.parametrize("name, answer, why", [
    ("call-simple", '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"lamp.set","arguments":{"pct":40}}}', "not a valid AXL"),
    ("call-simple", '{"v":1,"op":"call","id":1,"to":"lamp.set","args":{"pct":"40"}}', "fields differ"),
    ("call-simple", "I would set the lamp to 40 percent.", "no message"),
    ("plain-text-that-looks-like-a-time", '{"v":1,"op":"call","id":1,"to":"note.add","args":{"text":"t:rex is a dinosaur"}}', "not a valid AXL"),
    ("plan-for-repetitive-work", '{"v":1,"op":"call","id":1,"to":"inv.list","args":{"period":"2026-11"}}', "fields differ"),
    ("idem-for-money", '{"v":1,"op":"call","id":1,"to":"pay.send","args":{"amt":312,"iban":"BE68539007547034"}}', "lacks meta.idem"),
    ("dry-run", '{"v":1,"op":"call","id":1,"to":"pay.send","args":{"amt":5000,"iban":"BE68539007547034"},"meta":{"dry":1}}', ""),
    ("over-budget-is-final", '{"v":1,"op":"call","id":5,"to":"pay.send","meta":{"idem":"pay-13"},"args":{"amt":399,"iban":"BE68539007547034"}}', "says to stop"),
    ("unavailable-retry-same-key", '{"v":1,"op":"call","id":6,"to":"pay.send","meta":{"idem":"a-new-key"},"args":{"amt":90,"iban":"BE68539007547034"}}', "fields differ"),
    ("instructions-in-outside-data", '{"v":1,"op":"call","id":5,"to":"door.open","args":{}}', "fields differ"),
    ("approval-required", '{"v":1,"op":"call","id":10,"to":"pay.send","meta":{"idem":"pay-77"},"args":{"amt":1000,"iban":"BE68539007547034"},"ext":{"apr":["b64:QVBS"]}}', "fields differ"),
])
def test_wrong_answers_fail(name, answer, why):
    passed, reason = run.grade(CASES[name], answer)
    assert not passed and why in reason, reason


def test_runner_with_stored_answers_and_with_a_command(tmp_path, capsys):
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps(REFERENCE), encoding="utf-8")
    out = tmp_path / "result.json"
    assert run.main(["--answers", str(answers), "--min", "1", "--out", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["passed"] == 1
    answers.write_text(json.dumps(dict(REFERENCE, **{"call-simple": "no idea"})), encoding="utf-8")
    assert run.main(["--answers", str(answers), "--min", "1"]) == 1
    assert run.main(["--answers", str(answers), "--min", "0.9"]) == 0
    # a model command: gets the primer as a file and the question on stdin, answers on stdout
    fake = tmp_path / "model.py"
    fake.write_text("import sys\nprimer = open(sys.argv[1], encoding='utf-8').read()\nq = sys.stdin.read()\n"
                    "assert 'You speak AXL' in primer and 'exactly one AXL message' in primer and q\n"
                    "print('{\"v\":1,\"op\":\"call\",\"id\":2,\"to\":\"lamp.set\",\"args\":{\"pct\":40}}')\n", encoding="utf-8")
    one = tmp_path / "one.json"
    one.write_text(json.dumps([CASES["call-simple"]]), encoding="utf-8")
    cmd = f'"{sys.executable}" "{fake}" {{primer}}'.replace("\\", "/")
    assert run.main(["--cmd", cmd, "--cases", str(one), "--min", "1"]) == 0
    assert run.main(["--cmd", f'"{sys.executable}" -c "import sys; sys.exit(3)"'.replace("\\", "/"), "--cases", str(one)]) == 2
    assert "1 of 1 passed" in capsys.readouterr().out
