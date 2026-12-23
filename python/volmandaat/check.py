"""Check one Volmandaat message in text form and say how to repair it.

Written for the two readers who get a message wrong most often: a developer on the first day,
and a language model that was trained on other tool-call formats. check() never guesses about
content: it only repairs the shape (a field under another name, a number sent as text, a
JSON-RPC envelope around the call) and it always says what it changed.

    >>> r = check('{"jsonrpc":"2.0","id":3,"method":"tools/call",'
    ...           '"params":{"name":"lamp.set","arguments":{"pct":40}}}')
    >>> r["ok"], r["fixed"]
    (False, {'v': 1, 'op': 'call', 'id': 3, 'to': 'lamp.set', 'args': {'pct': 40}})

Command line: python -m volmandaat check '<json message>'   (or the message on stdin; --json for a model)

Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import json

from . import message as m
from .explain import explain

# Names other formats use for the same field. Only names that cannot mean anything else.
ALIASES = {
    "to": ("tool", "name", "target", "tool_name", "function"),
    "args": ("arguments", "params", "parameters", "input"),
    "res": ("result", "output"),
    "err": ("error",),
    "op": ("verb", "action", "type"),
    "v": ("version",),
}
_JSONRPC = {"tools/call": "call", "tools/list": "discover"}
# Words other formats use for a verb.
_OPS = {"invoke": "call", "run": "call", "execute": "call", "tool_call": "call", "tool_use": "call",
        "function_call": "call", "list": "discover", "list_tools": "discover", "response": "result"}


_META = ("idem", "dry", "pick", "rcpt")   # options of a call that belong in meta (SPEC §15, §5.12)

# What to write instead, for the reasons message.py gives. The reader is often a model that gets one
# chance to correct its message, so each says what is right, not only what is wrong.
_FIXES = (
    ("cap must be", 'send the capability you were given, exactly as you got it; if you were given none, leave out "cap"'),
    ("time must look like", 'a time is written as "t:2026-12-18T23:00:00Z", in UTC'),
    ("base64url", 'bytes are "b64:" and then base64url without "=" at the end'),
    ("requires field 'to'", 'add "to": the name of the tool, and "args": its arguments'),
    ("unknown op 'plan'", 'a plan is a call: "op":"call", "to":"axl.plan", with the steps in "args"'),
    ("unknown op", 'to run a tool, "op" is "call"; options such as dry, idem, pick and rcpt go in "meta" next to "args"'),
)


def _marked(value, depth=0):
    """The first text in value that starts like a time or like bytes and is neither, or None."""
    if isinstance(value, str) and value.startswith(("t:", "b64:")):
        try:
            m._to_wire(value)
        except m.VolmandaatError:
            return value
    children = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    if depth > 32:                       # deeper than any message may be
        return None
    return next((found for found in (_marked(x, depth + 1) for x in children) if found is not None), None)


def _fix_for(text, obj):
    fix = next((fix for start, fix in _FIXES if start in text), "see SPEC.md section 3 for the fields of a message")
    bad = _marked(obj.get("args")) if "time must" in text or "base64url" in text else None
    # "t:rex is a dinosaur" is plain text for a reader; the code only knows that it is not a time
    return fix + (f"; if you mean this plain text, write {json.dumps('~' + bad, ensure_ascii=False)}"
                  if bad is not None and " " in bad and len(bad) <= 200 else "")


def _problem(what, fix):
    return {"what": what, "fix": fix}


def _is_id(v):
    """Is v a number written as text, one that fits an id?"""
    return isinstance(v, str) and v.isascii() and v.isdigit() and len(v) <= 20


def _from_jsonrpc(obj, problems):
    """An MCP-style JSON-RPC request, rewritten as the Volmandaat message that means the same."""
    method, params = obj.get("method"), obj.get("params")
    params = params if isinstance(params, dict) else {}
    op = _JSONRPC.get(method) if isinstance(method, str) else None
    if op is None:
        problems.append(_problem(f"this is a JSON-RPC request ({method!r}), not a Volmandaat message",
                                 "Volmandaat has no such method; use op call, discover or describe"))
        return None
    out = {"v": 1, "op": op, "id": obj.get("id", 1)}
    if type(out["id"]) is not int:
        problems.append(_problem(f"the JSON-RPC id is {out['id']!r}", "a Volmandaat id is a number you choose"))
        out["id"] = int(out["id"]) if _is_id(out["id"]) else 1
    if op == "call":
        out["to"] = params.get("name")
        out["args"] = params.get("arguments", {})
    problems.append(_problem(f"this is a JSON-RPC request ({method}), not a Volmandaat message",
                             "write op, to and args at the top level; no jsonrpc, method or params"))
    return out


def _repair(obj, problems):
    out = dict(obj)
    for field, names in ALIASES.items():
        for alias in names:
            if alias in out and field not in out:
                out[field] = out.pop(alias)
                problems.append(_problem(f"field {alias!r} is not a Volmandaat field", f"name it {field!r}"))
    if "v" not in out:
        out = {"v": m.VERSION, **out}
        problems.append(_problem("field 'v' is missing", "add \"v\": 1"))
    elif out["v"] != m.VERSION or type(out["v"]) is not int:
        problems.append(_problem(f"'v' is {out['v']!r}", "write the number 1 (not text, not 1.0)"))
        out["v"] = m.VERSION
    op = out.get("op")
    if isinstance(op, str) and op not in m.OP_CODE:
        # a known synonym or another spelling of the same word; never a guess at a different verb
        near = _OPS.get(op.lower()) or (op.strip().lower() if op.strip().lower() in m.OP_CODE else None)
        if near:
            problems.append(_problem(f"op {op!r} does not exist", f"write {near!r}"))
            out["op"] = near
    elif op is None and "to" in out:
        out["op"] = "call"
        problems.append(_problem("field 'op' is missing", "add \"op\": \"call\" to run a tool"))
    if _is_id(out.get("id")):
        problems.append(_problem(f"'id' is text ({out['id']!r})", "write it as a number"))
        out["id"] = int(out["id"])
    elif "id" not in out:
        out["id"] = 1
        problems.append(_problem("field 'id' is missing",
                                 "add a number you choose; the answer carries the same id"))
    if isinstance(out.get("args"), str):
        try:
            parsed = json.loads(out["args"])
        except (ValueError, RecursionError):
            parsed = None
        if isinstance(parsed, dict):
            problems.append(_problem("'args' is a JSON string", "write the object itself, without quotes"))
            out["args"] = parsed
    options = [k for k in out if k in _META]
    if options and isinstance(out.get("meta", {}), dict) and not set(options) & set(out.get("meta", {})):
        problems.append(_problem(f"{options} at the top level", 'put it in "meta", next to "args"'))
        out["meta"] = {**out.get("meta", {}), **{k: out.pop(k) for k in options}}
    unknown = [k for k in out if k not in m.KEY]
    if unknown:
        problems.append(_problem(f"unknown field(s) {unknown}", "leave them out, or put them inside 'ext'"))
        ext = dict(out.get("ext") or {}) if isinstance(out.get("ext", {}), dict) else {}
        for k in unknown:
            ext[k] = out.pop(k)
        out["ext"] = ext
    return {k: out[k] for k in m.FIELDS if k in out}


def check(source, lang="en"):
    """Check a message given as JSON text or as a dict.

    Returns a dict: ok (the message is valid Volmandaat as it stands), problems (a list of
    {"what", "fix"}), and for a valid or repairable message: message (as given, if valid),
    fixed (the repaired message, if it needed repair), sentence (what it means, in lang) and
    bytes (its size in binary form, before encryption)."""
    problems = []
    if isinstance(source, (str, bytes)):
        try:
            obj = json.loads(source)
        except RecursionError:
            return {"ok": False, "problems": [_problem("the JSON is nested too deep", "send one flat JSON object")]}
        except ValueError as e:
            return {"ok": False, "problems": [_problem(f"not valid JSON: {e}",
                                                       "send one JSON object: double quotes, no trailing comma")]}
    else:
        obj = source
    if not isinstance(obj, dict):
        return {"ok": False, "problems": [_problem("a message is one JSON object",
                                                   "wrap it in { } with the fields v, op and id")]}
    try:
        if isinstance(source, (str, bytes)):
            m.parse_text(source)  # also refuses a field that is written twice
        wire = m.to_binary(obj)
        return {"ok": True, "problems": [], "message": obj, "sentence": explain(obj, lang), "bytes": len(wire)}
    except m.VolmandaatError as e:
        first = str(e)
    candidate = _from_jsonrpc(obj, problems) if "jsonrpc" in obj or "method" in obj else _repair(obj, problems)
    out = {"ok": False, "problems": problems}
    if candidate is not None:
        try:
            wire = m.to_binary(candidate)
            out.update(fixed=candidate, sentence=explain(candidate, lang), bytes=len(wire))
        except m.VolmandaatError as e:
            problems.append(_problem(str(e), _fix_for(str(e), candidate)))
    if not problems:
        problems.append(_problem(first, _fix_for(first, obj)))
    return out


def render(report):
    """The report of check() as a few lines of text."""
    if report["ok"]:
        return f"valid Volmandaat, {report['bytes']} bytes in binary form\nmeans: {report['sentence']}"
    lines = ["not valid Volmandaat:"]
    lines += [f"  - {p['what']}: {p['fix']}" for p in report["problems"]]
    if "fixed" in report:
        lines += ["repaired:", "  " + m.dump_text(report["fixed"]),
                  f"means: {report['sentence']}", f"       ({report['bytes']} bytes in binary form)"]
    return "\n".join(lines)


def json_schema():
    """A JSON Schema (2020-12) for one message in text form, built from the tables in
    message.py, for tools and models that check their output against a schema. It describes the
    shape; the values inside args, res and meta follow the text conventions of SPEC §3."""
    cap = {"oneOf": [
        {"type": "object", "additionalProperties": False, "required": ["chain"], "properties": {
            "chain": {"type": "array", "minItems": 1, "items": {"type": "string", "pattern": "^b64:"}}}},
        {"type": "object", "additionalProperties": False, "required": ["h"], "properties": {
            "h": {"type": "string", "pattern": "^b64:"}}}]}
    plain, a_map = "^(?!b64:|t:)", {"type": "object", "not": {"required": ["$untrusted"]}}
    props = {
        "v": {"const": m.VERSION, "description": "always 1"},
        "op": {"enum": list(m.OPS)},
        "id": {"type": "integer", "minimum": 0, "maximum": 2 ** 64 - 1,
               "description": "a number the sender chooses; the answer carries the same id"},
        "to": {"type": ["string", "integer"], "minimum": 0, "pattern": plain, "description": "tool, resource or topic"},
        "cap": dict(cap, description="the capability: the whole chain the first time, its hash after that"),
        "args": {**a_map, "description": "arguments of a call"},
        "res": {"description": "the result (in result and event)"},
        "err": {**a_map, "required": ["code", "msg"], "properties": {
            "code": {"type": "string", "pattern": plain},
            "msg": {"anyOf": [{"type": "string", "pattern": plain},
                              {"type": "object", "additionalProperties": False, "required": ["$untrusted"],
                               "properties": {"$untrusted": {"type": "string"}}}]}}},
        "meta": {**a_map, "description": "dry, idem, pick, rcpt (SPEC §15, §5.12)"},
        "ext": {**a_map, "description": "extensions, for example apr (SPEC §5.10)"},
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://stijnmollemans.github.io/volmandaat/axl.schema.json",
        "title": "Volmandaat message, text form, version 1",
        "type": "object", "additionalProperties": False, "required": ["v", "op", "id"],
        "properties": {k: props[k] for k in m.FIELDS},
        "allOf": [{"if": {"properties": {"op": {"const": op}}, "required": ["op"]}, "then": {"required": list(need)}}
                  for op, need in m.REQUIRED.items()],
    }
