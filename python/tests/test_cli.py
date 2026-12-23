"""The `volmandaat` command, the message checker, the demo and the files a model can read."""
import io
import json
import os
import runpy

import pytest

from volmandaat import message as m
from volmandaat import primer_chat
from volmandaat.__main__ import ERRORS, main, primer
from volmandaat.plan import check_plan
from volmandaat.check import ALIASES, check, json_schema, render
from volmandaat.demo import T, run

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
GOOD = {"v": 1, "op": "call", "id": 7, "to": "lamp.set", "args": {"pct": 40}}


def test_a_valid_message_is_reported_with_its_sentence_and_size():
    r = check(json.dumps(GOOD), "nl")
    assert r == {"ok": True, "problems": [], "message": GOOD, "sentence": "Roep lamp.set aan met pct = 40 (#7).",
                 "bytes": len(m.to_binary(GOOD))}
    assert render(r).startswith("valid Volmandaat")


def test_a_jsonrpc_tool_call_is_rewritten_as_the_same_call():
    r = check({"jsonrpc": "2.0", "id": 7, "method": "tools/call",
               "params": {"name": "lamp.set", "arguments": {"pct": 40}}})
    assert not r["ok"] and r["fixed"] == GOOD
    r = check({"jsonrpc": "2.0", "id": "abc", "method": "tools/list"})
    assert r["fixed"] == {"v": 1, "op": "discover", "id": 1}
    r = check({"jsonrpc": "2.0", "id": 1, "method": "resources/read", "params": {}})
    assert not r["ok"] and "fixed" not in r


def test_fields_under_another_name_are_renamed_and_every_change_is_named():
    r = check('{"op":"Call","tool":"lamp.set","arguments":"{\\"pct\\":40}","id":"7"}')
    assert r["fixed"] == GOOD
    assert len(r["problems"]) == 6 and all(p["what"] and p["fix"] for p in r["problems"])
    for field, names in ALIASES.items():
        assert field in m.KEY and not set(names) & set(m.KEY)


def test_a_field_axl_does_not_know_moves_to_ext():
    r = check({"v": 1, "op": "result", "id": 2, "result": {"a": 1}, "trace": "x"})
    assert r["fixed"] == {"v": 1, "op": "result", "id": 2, "res": {"a": 1}, "ext": {"trace": "x"}}


def test_the_primer_as_a_conversation(capsys):
    assert main(["primer", "--chat"]) == 0
    chat = json.loads(capsys.readouterr().out)
    assert chat == primer_chat() and chat[0] == {"role": "system", "content": primer()}
    assert [t["role"] for t in chat[1:]] == ["user", "assistant"] * 14
    said = [t["content"] for t in chat if t["role"] == "assistant"]
    messages = [json.loads(s) for s in said if s.startswith("{")]
    assert len(messages) == 12 and all(check(msg)["ok"] for msg in messages)     # the two others say it in words
    for msg in messages:
        if msg.get("to") == "axl.plan":
            check_plan(msg["args"])
    assert main(["primer", "--chta"]) == 2 and not capsys.readouterr().out


def test_an_option_at_the_top_level_moves_to_meta():
    r = check({**GOOD, "idem": "k1", "meta": {"dry": True}})
    assert r["fixed"] == {**GOOD, "meta": {"dry": True, "idem": "k1"}} and "meta" in r["problems"][0]["fix"]
    # two values for one option: nobody guesses which one was meant, the stray one stays visible in ext
    r = check({**GOOD, "dry": True, "meta": {"dry": False}})
    assert r["fixed"]["meta"] == {"dry": False} and r["fixed"]["ext"] == {"dry": True}


def test_a_message_that_cannot_be_repaired_gets_a_reason_that_helps():
    for bad, hint in (({"v": 1, "op": "discover", "id": 1, "cap": {"h": "made-up"}}, 'leave out "cap"'),
                      ({**GOOD, "args": {"a": [1, {"text": "t: see below"}]}}, 'write "~t: see below"'),
                      ({**GOOD, "args": {"text": "b64: is a prefix"}}, 'write "~b64: is a prefix"')):
        r = check(bad)
        assert "fixed" not in r and hint in r["problems"][-1]["fix"]
    # what looks like a time or like bytes that went wrong is not called plain text
    for value in ("t:2026-13-01T00:00:00Z", "b64:AAE="):
        assert "plain text" not in check({**GOOD, "args": {"x": value}})["problems"][-1]["fix"]


@pytest.mark.parametrize("bad", ['{"v":1,', "[1]", '"call"', '{"v":1,"op":"call","id":1}',
                                 '{"v":1,"op":"dance","id":1}', '{"v":1,"op":"call","id":-1,"to":"x"}'])
def test_what_cannot_be_repaired_is_not_repaired(bad):
    r = check(bad)
    assert not r["ok"] and r["problems"] and "fixed" not in r
    assert render(r).startswith("not valid Volmandaat")


def test_every_repair_is_itself_valid():
    for src in ({"tool": "a.b"}, {"op": "invoke", "name": "a.b", "input": {"x": 1}}, {"version": 1, "op": "list"}):
        fixed = check(src)["fixed"]
        assert check(fixed)["ok"] and m.from_binary(m.to_binary(fixed)) == fixed


def test_the_schema_agrees_with_the_reference():
    jsonschema = pytest.importorskip("jsonschema")
    validator = jsonschema.Draft202012Validator(json_schema())
    cap = {"chain": ["b64:AA"]}
    cases = [GOOD, {"v": 1, "op": "discover", "id": 1, "cap": cap}, {"v": 1, "op": "call", "id": 1},
             {"v": 2, "op": "call", "id": 1, "to": "x"}, {"v": 1, "op": "run", "id": 1, "to": "x"},
             {"v": 1, "op": "call", "id": 1, "to": "x", "extra": 1}, {"v": 1, "op": "call", "id": "1", "to": "x"},
             {"v": 1, "op": "result", "id": 1}, {"v": 1, "op": "result", "id": 1, "res": None},
             {"v": 1, "op": "error", "id": 1, "err": {"code": "denied"}},
             {"v": 1, "op": "error", "id": 1, "err": {"code": "denied", "msg": "no"}},
             {"v": 1, "op": "call", "id": 1, "to": "x", "cap": {"h": "b64:AA", "chain": []}},
             {"v": 1, "op": "call", "id": 1, "to": "x", "args": [1]}, {"v": 1, "op": "delegate", "id": 1},
             {"v": 1, "op": "sub", "id": 3, "to": 4}, {"v": 1, "op": "hello", "id": 0}]
    for msg in cases:
        try:
            m.validate(msg)
            ok = True
        except m.VolmandaatError:
            ok = False
        assert validator.is_valid(msg) == ok, msg


def test_the_site_files_are_what_the_package_says():
    site = os.path.join(ROOT, "site")
    if not os.path.isdir(site):
        pytest.skip("installed without the repository")
    block = open(os.path.join(ROOT, "PRIMER.md"), encoding="utf-8").read().split("```text", 1)[1].split("```", 1)[0]
    assert primer() == block.strip() + "\n" == open(os.path.join(site, "primer.txt"), encoding="utf-8").read()
    assert json.load(open(os.path.join(site, "axl.schema.json"), encoding="utf-8")) == json_schema()
    assert json.load(open(os.path.join(site, "errors.json"), encoding="utf-8")) == ERRORS


def test_every_error_code_of_the_specification_has_advice():
    spec = os.path.join(ROOT, "SPEC.md")
    if not os.path.exists(spec):
        pytest.skip("installed without the repository")
    line = next(part for part in open(spec, encoding="utf-8").read().split("\n- ") if part.startswith("Error codes:"))
    named = [w.strip("`") for w in line.replace(",", " ").replace(".", " ").split() if w.startswith("`")]
    assert len(named) >= 10 and not set(named) - set(ERRORS)
    for advice in ERRORS.values():
        assert set(advice) == {"means", "do", "retry"} and isinstance(advice["retry"], bool)


@pytest.mark.parametrize("lang", sorted(T))
def test_the_demo_ends_every_step_the_way_it_says(lang):
    out = io.StringIO()
    checks = run(lang, out)
    assert [name for name, passed in checks if not passed] == [] and len(checks) == 8
    text = out.getvalue()
    assert T[lang]["title"] in text and "(denied)" in text and "(revoked)" in text
    assert set(T[lang]) == set(T["en"])


def test_the_commands(capsys):
    text = json.dumps(GOOD)
    assert main(["version"]) == 0 and capsys.readouterr().out.startswith("volmandaat ")
    assert main(["encode", text]) == 0
    hexed = capsys.readouterr().out.strip()
    assert bytes.fromhex(hexed) == m.to_binary(GOOD)
    assert main(["decode", hexed]) == 0 and json.loads(capsys.readouterr().out) == GOOD
    assert main(["explain", "--lang", "fr", text]) == 0
    assert capsys.readouterr().out.strip() == "Appelle lamp.set avec pct = 40 (#7)."
    assert main(["check", text]) == 0 and "valid Volmandaat" in capsys.readouterr().out
    assert main(["check", "--json", '{"tool":"lamp.set"}']) == 1
    assert json.loads(capsys.readouterr().out)["fixed"]["to"] == "lamp.set"
    assert main(["primer"]) == 0 and capsys.readouterr().out == primer()
    assert main(["errors", "--json"]) == 0 and json.loads(capsys.readouterr().out) == ERRORS
    assert main(["schema"]) == 0 and json.loads(capsys.readouterr().out) == json_schema()
    assert main(["encode", '{"v":1}']) == 1 and "volmandaat check" in capsys.readouterr().err
    assert main(["decode", "zz"]) == 1 and main(["nonsense"]) == 2
    assert main([]) == 0 and "volmandaat demo" in capsys.readouterr().out
    assert main(["demo", "--lang", "nl"]) == 0 and "Volmandaat-demo" in capsys.readouterr().out


def test_the_quickstart_example_runs(capsys):
    runpy.run_path(os.path.join(HERE, "..", "examples", "quickstart.py"), run_name="__main__")
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 4 and "(denied)" in lines[1] and "dry = true" in lines[2] and lines[3].endswith("pct = 30 (#4).")


def test_one_version_everywhere():
    """The C core once stayed at 0.3.0 while the project went to 0.8.1."""
    import os
    import re

    import volmandaat

    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    def find(pattern, *path):
        with open(os.path.join(root, *path), encoding="utf-8") as f:
            return re.search(pattern, f.read(), re.M).group(1)

    found = {
        "python/pyproject.toml": find(r'^version = "([^"]+)"', "python", "pyproject.toml"),
        "CITATION.cff": find(r"^version: (\S+)", "CITATION.cff"),
        "c/include/axl.h": find(r'#define AXL_LIB_VERSION "([^"]+)"', "c", "include", "axl.h"),
        "c/CMakeLists.txt": find(r"project\(axl VERSION (\S+)", "c", "CMakeLists.txt"),
    }
    # CMake knows three numbers only: a release candidate has the numbers of its release there
    want = dict.fromkeys(found, volmandaat.__version__)
    want["c/CMakeLists.txt"] = volmandaat.__version__.split("rc")[0]
    assert found == want
