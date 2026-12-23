"""Volmandaat schema mini-notation and its mapping to JSON Schema 2020-12.

One line that an LLM can read and write, and a 1:1 mapping to the JSON Schema
that MCP tools use:

    {customer: text<1..100>, amount: num<0.01..1000000>, vat: 0|6|12|21, due?: time}

Grammar (whitespace is free):

    type    := alt ("|" alt)*                       union; all-literal unions become "enum"
    alt     := object | name ["<" params ">"] | literal
    object  := "{" [field ("," field)*] ["," "..."] "}"   closed unless it ends with "..."
    field   := key ["?"] ":" type                   "?" = optional
    key     := identifier | "quoted string"
    name    := text | int | num | bool | null | any | bytes | time | list | map
    params  := range                                text<len>, int<min..max>, num<min..max>
             | type ["," range]                     list<T>, list<T, 1..10> (item count)
             | type                                 map<T> (object with free keys, values T)
    range   := [number] ".." [number]  |  number    either side may be empty; one number = exact
    literal := "string" | number | true | false

JSON Schema mapping:

    text<a..b>     {"type":"string","minLength":a,"maxLength":b}
    int<a..b>      {"type":"integer","minimum":a,"maximum":b}
    num<a..b>      {"type":"number","minimum":a,"maximum":b}
    bool / null    {"type":"boolean"} / {"type":"null"}
    any            {}
    bytes          {"type":"string","contentEncoding":"base64url"}
    time           {"type":"string","format":"date-time"}
    list<T,a..b>   {"type":"array","items":T,"minItems":a,"maxItems":b}
    map<T>         {"type":"object","additionalProperties":T}
    {a: T, b?: U}  {"type":"object","properties":{..},"required":["a"],"additionalProperties":false}
    {a: T, ...}    same without "additionalProperties": false
    1|2|"x"        {"enum":[1,2,"x"]}     a single literal: {"const": ...}
    T|U            {"anyOf":[T,U]}

to_mini() drops annotations (title, description, examples, default) and reports
whether anything else was lost, so a bridge can keep the full JSON Schema next to the
mini-notation when the mapping is not exact. validate() checks a value against a JSON
Schema with the standard library only. It applies every rule of draft 2020-12 except $dynamicRef,
unevaluatedItems and unevaluatedProperties next to combined schemas: a value under a rule that
cannot be checked is refused, never let through.
"""
import datetime
import functools
import json
import math
import re
import threading
from fractions import Fraction

__all__ = ["SchemaError", "parse", "to_json_schema", "from_mini", "to_mini", "validate",
           "json_to_axl", "axl_to_json"]


class SchemaError(ValueError):
    pass


class _Unchecked(SchemaError):
    """The rule cannot be applied. That is not the same as "does not fit": inside not, if, oneOf
    and contains a misfit can make the value acceptable, so this error passes through them."""


# ---- mini-notation parser -> JSON Schema -----------------------------------

_TOKEN = re.compile(r"""\s*(?:
    (?P<str>"(?:[^"\\]|\\.)*")
  | (?P<num>-?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?)
  | (?P<dots>\.\.\.|\.\.)
  | (?P<id>[A-Za-z_][A-Za-z0-9_\-]*)
  | (?P<sym>[{}<>,:?|])
)""", re.X)

ALIASES = {"text": "text", "string": "text", "str": "text", "int": "int", "integer": "int",
           "num": "num", "number": "num", "float": "num", "bool": "bool", "boolean": "bool",
           "null": "null", "any": "any", "bytes": "bytes", "time": "time", "list": "list",
           "array": "list", "map": "map", "object": "map"}


def _lex(s):
    out, i = [], 0
    s = s.rstrip()
    while i < len(s):
        m = _TOKEN.match(s, i)
        if not m or m.end() == i:
            raise SchemaError(f"unexpected character at {i}: {s[i:i + 10]!r}")
        kind = m.lastgroup
        out.append((kind, m.group(kind)))
        i = m.end()
    out.append(("end", None))
    return out


class _Parser:
    def __init__(self, s):
        self.toks = _lex(s)
        self.i = 0
        self.depth = 0

    def peek(self, k=0):
        return self.toks[self.i + k]

    def take(self, kind=None, value=None):
        t = self.toks[self.i]
        if (kind and t[0] != kind) or (value is not None and t[1] != value):
            want = value or kind
            raise SchemaError(f"expected {want!r}, got {t[1]!r}")
        self.i += 1
        return t

    def at(self, value):
        return self.peek()[1] == value and self.peek()[0] in ("sym", "dots")

    def parse(self):
        t = self.type()
        self.take("end")
        return t

    def type(self):
        self.depth += 1
        if self.depth > 32:
            raise SchemaError("schema nested too deep")
        alts = [self.alt()]
        while self.at("|"):
            self.take()
            alts.append(self.alt())
        self.depth -= 1
        if len(alts) == 1:
            return alts[0]
        if all(set(a) == {"const"} for a in alts):
            return {"enum": [a["const"] for a in alts]}
        return {"anyOf": alts}

    def alt(self):
        kind, val = self.peek()
        if self.at("{"):
            return self.obj()
        if kind == "str":
            self.take()
            return {"const": json.loads(val)}
        if kind == "num":
            self.take()
            return {"const": _number(val)}
        if kind == "id":
            if val in ("true", "false"):
                self.take()
                return {"const": val == "true"}
            self.take()
            name = ALIASES.get(val)
            if name is None:
                raise SchemaError(f"unknown type {val!r}")
            return self.named(name)
        raise SchemaError(f"unexpected {val!r}")

    def obj(self):
        self.take("sym", "{")
        props, required, closed = {}, [], True
        while not self.at("}"):
            if self.at("..."):
                self.take()
                closed = False
                break
            kind, key = self.take()
            if kind == "str":
                key = json.loads(key)
            elif kind not in ("id", "num"):
                raise SchemaError(f"bad field name {key!r}")
            optional = False
            if self.at("?"):
                self.take()
                optional = True
            self.take("sym", ":")
            if key in props:
                raise SchemaError(f"duplicate field {key!r}")
            props[key] = self.type()
            if not optional:
                required.append(key)
            if not self.at(","):
                break
            self.take()
        self.take("sym", "}")
        out = {"type": "object", "properties": props}
        if required:
            out["required"] = required
        if closed:
            out["additionalProperties"] = False
        return out

    def range(self):
        lo = hi = None
        if self.peek()[0] == "num":
            lo = _number(self.take()[1])
            if not self.at(".."):
                return lo, lo
        self.take("dots", "..")
        if self.peek()[0] == "num":
            hi = _number(self.take()[1])
        if lo is not None and hi is not None and lo > hi:
            raise SchemaError(f"empty range {lo}..{hi}")
        return lo, hi

    def named(self, name):
        if name == "text":
            out = {"type": "string"}
            if self.at("<"):
                self.take()
                lo, hi = self.range()
                self.take("sym", ">")
                _put(out, "minLength", lo, int_only=True)
                _put(out, "maxLength", hi, int_only=True)
            return out
        if name in ("int", "num"):
            out = {"type": "integer" if name == "int" else "number"}
            if self.at("<"):
                self.take()
                lo, hi = self.range()
                self.take("sym", ">")
                _put(out, "minimum", lo)
                _put(out, "maximum", hi)
            return out
        if name == "list":
            out = {"type": "array"}
            if self.at("<"):
                self.take()
                out["items"] = self.type()
                if self.at(","):
                    self.take()
                    lo, hi = self.range()
                    _put(out, "minItems", lo, int_only=True)
                    _put(out, "maxItems", hi, int_only=True)
                self.take("sym", ">")
            return out
        if name == "map":
            out = {"type": "object"}
            if self.at("<"):
                self.take()
                out["additionalProperties"] = self.type()
                self.take("sym", ">")
            return out
        simple = {"bool": {"type": "boolean"}, "null": {"type": "null"}, "any": {},
                  "bytes": {"type": "string", "contentEncoding": "base64url"},
                  "time": {"type": "string", "format": "date-time"}}
        return dict(simple[name])


def _number(s):
    v = float(s)
    if not math.isfinite(v):
        raise SchemaError("numbers must be finite")
    return int(v) if re.fullmatch(r"-?\d+", s) else v


def _put(d, key, v, int_only=False):
    if v is None:
        return
    if int_only and (not float(v).is_integer() or v < 0):
        raise SchemaError(f"{key} must be a non-negative whole number")
    d[key] = int(v) if int_only else v


def parse(s):
    """Parse mini-notation and return the equivalent JSON Schema (dict)."""
    if not isinstance(s, str) or len(s) > 8192:
        raise SchemaError("schema must be text of at most 8192 characters")
    return _Parser(s).parse()


from_mini = to_json_schema = parse


# ---- JSON Schema -> mini-notation ------------------------------------------

ANNOTATIONS = {"title", "description", "examples", "default", "$comment", "$schema", "$id",
               "deprecated", "readOnly", "writeOnly", "$defs", "definitions"}
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_\-]*\Z")


def _fmt_num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise _Lossy()
    return repr(v)


def _fmt_range(lo, hi):
    if lo is None and hi is None:
        return None
    if lo is not None and lo == hi:
        return _fmt_num(lo)
    return f"{'' if lo is None else _fmt_num(lo)}..{'' if hi is None else _fmt_num(hi)}"


def _fmt_lit(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, (int, float)):
        return _fmt_num(v)
    raise _Lossy()


class _Lossy(Exception):
    pass


class _TooComplex(Exception):
    """The schema asks for more work than the budget allows (audit round 2, R-P8)."""


# A schema is outside input (an MCP server, a device). References can fan out: 30 definitions
# that each name the next one twice describe 2**30 nodes. Every schema node visited counts
# against a budget, so the work stays bounded whatever the schema says.
MAX_MINI_WORK = 20000       # nodes visited by one to_mini()
MAX_VALIDATE_WORK = 200000  # (value, schema) pairs visited by one validate()
_work = threading.local()


def _budget(n):
    _work.left = n


def _tick():
    _work.left = getattr(_work, "left", MAX_VALIDATE_WORK) - 1
    if _work.left < 0:
        raise _TooComplex()


def _resolve(js, root, seen):
    while isinstance(js, dict) and "$ref" in js:
        ref = js["$ref"]
        if not isinstance(ref, str) or ref in seen:
            raise _Lossy()  # remote or recursive reference: no mini form
        seen = seen | {ref}
        m = re.fullmatch(r"#/(\$defs|definitions)/([^/]+)", ref)
        if not m or m.group(2) not in (root.get(m.group(1)) or {}):
            raise _Lossy()
        extra = {k: v for k, v in js.items() if k != "$ref"}
        js = dict(root[m.group(1)][m.group(2)], **extra)
    return js, seen


def _mini(js, root, seen, depth=0):
    _tick()
    if depth > 32:
        raise _Lossy()
    if js is True or js == {}:
        return "any"
    if not isinstance(js, dict):
        raise _Lossy()
    js, seen = _resolve(js, root, seen)
    js = {k: v for k, v in js.items() if k not in ANNOTATIONS}
    if not js:
        return "any"
    if set(js) == {"const"}:
        return _fmt_lit(js["const"])
    if set(js) == {"enum"} and isinstance(js["enum"], list) and js["enum"]:
        return "|".join(_fmt_lit(v) for v in js["enum"])
    if set(js) == {"anyOf"} or set(js) == {"oneOf"}:
        alts = js.get("anyOf") or js.get("oneOf")
        if set(js) == {"oneOf"}:
            raise _Lossy()  # oneOf (exactly one) is stricter than |; keep the JSON Schema
        return "|".join(_mini(a, root, seen, depth + 1) for a in alts)
    t = js.get("type")
    if isinstance(t, list):
        if len(t) == 2 and "null" in t:
            other = [x for x in t if x != "null"][0]
            return _mini(dict(js, type=other), root, seen, depth + 1) + "|null"
        raise _Lossy()
    rest = {k: v for k, v in js.items() if k != "type"}
    if t == "string":
        if rest == {"contentEncoding": "base64url"}:
            return "bytes"
        if rest == {"format": "date-time"}:
            return "time"
        if not set(rest) <= {"minLength", "maxLength"}:
            raise _Lossy()
        r = _fmt_range(rest.get("minLength"), rest.get("maxLength"))
        return f"text<{r}>" if r else "text"
    if t in ("integer", "number"):
        if not set(rest) <= {"minimum", "maximum"}:
            raise _Lossy()
        name = "int" if t == "integer" else "num"
        r = _fmt_range(rest.get("minimum"), rest.get("maximum"))
        return f"{name}<{r}>" if r else name
    if t == "boolean" and not rest:
        return "bool"
    if t == "null" and not rest:
        return "null"
    if t == "array":
        if not set(rest) <= {"items", "minItems", "maxItems"}:
            raise _Lossy()
        if "items" not in rest and not ({"minItems", "maxItems"} & set(rest)):
            return "list"
        inner = _mini(rest.get("items", {}), root, seen, depth + 1)
        r = _fmt_range(rest.get("minItems"), rest.get("maxItems"))
        return f"list<{inner}, {r}>" if r else f"list<{inner}>"
    if t == "object":
        if not set(rest) <= {"properties", "required", "additionalProperties"}:
            raise _Lossy()
        props = rest.get("properties", {})
        req = rest.get("required", [])
        add = rest.get("additionalProperties", True)
        if not isinstance(props, dict) or not isinstance(req, list) or not set(req) <= set(props):
            raise _Lossy()
        if not props and "required" not in rest:
            if add is True:
                return "map" if "additionalProperties" not in rest else "map<any>"
            if isinstance(add, dict):
                return f"map<{_mini(add, root, seen, depth + 1)}>"
        if add not in (True, False):
            raise _Lossy()
        fields = []
        for k, v in props.items():
            key = k if _IDENT.match(k) and k not in ("true", "false") else json.dumps(k, ensure_ascii=False)
            fields.append(f"{key}{'' if k in req else '?'}: {_mini(v, root, seen, depth + 1)}")
        if add is True:
            fields.append("...")
        return "{" + ", ".join(fields) + "}"
    raise _Lossy()


def _inline(js, root, seen=frozenset(), depth=0):
    _tick()
    if depth > 64:
        raise _Lossy()
    if isinstance(js, dict):
        js, seen = _resolve(js, root, seen)
        return {k: _inline(v, root, seen, depth + 1) for k, v in js.items() if k not in ANNOTATIONS}
    if isinstance(js, list):
        return [_inline(v, root, seen, depth + 1) for v in js]
    return js


def _canon(js):
    """Normalise equivalent spellings so the round-trip check is fair."""
    if isinstance(js, list):
        return [_canon(v) for v in js]
    if not isinstance(js, dict):
        return js
    js = {k: _canon(v) for k, v in js.items()}
    if js.get("type") == "object":
        if js.get("properties") == {} and "required" not in js and js.get("additionalProperties", True) is not False:
            js.pop("properties")
        if js.get("additionalProperties") is True:
            js.pop("additionalProperties")
        if js.get("required") == []:
            js.pop("required")
        if js.get("additionalProperties") == {}:
            js.pop("additionalProperties")
    if js.get("type") == "array" and js.get("items") == {}:
        js.pop("items")
    if "required" in js and isinstance(js["required"], list):
        js["required"] = sorted(js["required"])
    if isinstance(js.get("type"), list) and len(js["type"]) == 2 and "null" in js["type"]:
        other = [x for x in js["type"] if x != "null"][0]
        base = dict(js, type=other)
        js = {"anyOf": [base, {"type": "null"}]}
    if set(js) == {"enum"} and len(js["enum"]) == 1:
        js = {"const": js["enum"][0]}
    for k in ("minimum", "maximum"):
        if isinstance(js.get(k), float) and js[k].is_integer():
            js[k] = int(js[k])
    return js


def to_mini(js):
    """Convert a JSON Schema to mini-notation.

    Returns (mini, exact). exact is False when something besides annotations could not be
    expressed; mini is then a looser approximation and the JSON Schema stays authoritative.
    """
    if not isinstance(js, (dict, bool)):
        raise SchemaError("JSON Schema must be an object")
    root = js if isinstance(js, dict) else {}
    _budget(MAX_MINI_WORK)
    try:
        try:
            mini = _mini(js, root, frozenset())
        except _Lossy:
            return _approx(js, root, 0), False
        try:
            exact = _canon(parse(mini)) == _canon(_inline(js, root))
        except (_Lossy, SchemaError):
            exact = False
        return mini, exact
    except (_TooComplex, RecursionError):
        return "any", False  # too large to summarise: the JSON Schema stays authoritative


def _approx(js, root, depth):
    """Best-effort mini form: keep the shape, drop what cannot be said."""
    _tick()
    if depth > 16 or not isinstance(js, dict):
        return "any"
    try:
        js, _ = _resolve(js, root, frozenset())
    except _Lossy:
        return "any"
    try:
        return _mini(js, root, frozenset(), depth)
    except _Lossy:
        pass
    t = js.get("type")
    if t == "object" and isinstance(js.get("properties"), dict):
        req = js.get("required", [])
        fields = []
        for k, v in js["properties"].items():
            key = k if _IDENT.match(k) else json.dumps(k, ensure_ascii=False)
            fields.append(f"{key}{'' if k in req else '?'}: {_approx(v, root, depth + 1)}")
        if js.get("additionalProperties") is not False:
            fields.append("...")
        return "{" + ", ".join(fields) + "}"
    if t == "array":
        return f"list<{_approx(js.get('items', {}), root, depth + 1)}>"
    names = {"string": "text", "integer": "int", "number": "num", "boolean": "bool", "null": "null"}
    if isinstance(t, str) and t in names:
        return names[t]
    alts = js.get("anyOf") or js.get("oneOf")
    if isinstance(alts, list) and alts:
        return "|".join(_approx(a, root, depth + 1) for a in alts)
    return "any"


# ---- validation (JSON Schema subset, stdlib only) ---------------------------

_TYPES = {
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: (type(v) is int) or (type(v) is float and v.is_integer()),
    "number": lambda v: type(v) in (int, float),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
    "array": lambda v: isinstance(v, list),
    "object": lambda v: isinstance(v, dict),
}
_DATETIME = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2})T([0-9]{2}):([0-5][0-9]):([0-5][0-9]|60)(\.[0-9]+)?"
                       r"(Z|[+-]([01][0-9]|2[0-3]):[0-5][0-9])\Z")
_BASE64URL = re.compile(r"(?:[A-Za-z0-9_-]{4})*(?:[A-Za-z0-9_-]{2,3})?={0,2}\Z")
# rules this module does not know how to apply; a schema that relies on one refuses the value
_UNSUPPORTED = ("$dynamicRef", "$recursiveRef", "unevaluatedItems")
_COMBINED = ("$ref", "allOf", "anyOf", "oneOf", "if", "dependentSchemas", "dependencies")


def _is_datetime(v):
    found = _DATETIME.match(v)
    if not found or found[2] > "23":
        return False
    try:
        datetime.date.fromisoformat(found[1])
        return True
    except ValueError:
        return False


def _fits(v, js, root, path, depth):
    """Does v fit js? A rule that cannot be applied raises instead of saying no."""
    try:
        _validate(v, js, root, path, depth + 1)
        return True
    except _Unchecked:
        raise
    except SchemaError:
        return False


def _is_multiple(v, of):
    q = Fraction(repr(v)) / Fraction(repr(of))
    if type(v) is int and type(of) is int:
        return q.denominator == 1
    return abs(q - round(q)) <= Fraction(1, 10 ** 9)  # 0.1 + 0.2 counts as a multiple of 0.1


def validate(value, schema, path="$"):
    """Raise SchemaError naming the first place where value does not fit schema."""
    _budget(MAX_VALIDATE_WORK)
    try:
        _validate(value, schema, schema if isinstance(schema, dict) else {}, path, 0)
    except SchemaError:
        raise
    except _TooComplex:
        raise SchemaError(f"{path}: schema is too complex to check (more than {MAX_VALIDATE_WORK} steps)") from None
    except (re.error, ZeroDivisionError, TypeError, ValueError, KeyError, AttributeError,
            RecursionError, OverflowError) as e:
        # a broken schema (bad regex, multipleOf 0, wrong keyword types) rejects the value
        # instead of crashing the host (audit P7)
        raise SchemaError(f"{path}: schema cannot be applied ({type(e).__name__})") from None
    return value


def _validate(v, js, root, path, depth):
    _tick()
    if depth > 64:
        raise _Unchecked(f"{path}: value or schema nested too deep")
    if js is True or js == {}:
        return
    if js is False:
        raise SchemaError(f"{path}: no value is allowed here")
    if not isinstance(js, dict):
        raise _Unchecked(f"{path}: schema must be an object")
    for kw in _UNSUPPORTED:
        if kw in js:
            raise _Unchecked(f"{path}: the schema rule {kw!r} cannot be checked")
    if "$ref" in js:
        try:
            target, _ = _resolve({"$ref": js["$ref"]}, root, frozenset())
        except _Lossy:
            raise _Unchecked(f"{path}: unsupported $ref {js['$ref']!r}")
        _validate(v, target, root, path, depth + 1)
    t = js.get("type")
    if t is not None:
        ts = t if isinstance(t, list) else [t]
        if not any(x in _TYPES and _TYPES[x](v) for x in ts):
            if not all(x in _TYPES for x in ts):
                raise _Unchecked(f"{path}: unknown type in the schema")
            raise SchemaError(f"{path}: expected {'/'.join(ts)}, got {_typename(v)}")
    if "const" in js and not _same(v, js["const"]):
        raise SchemaError(f"{path}: must be {json.dumps(js['const'])}")
    if "enum" in js and not any(_same(v, e) for e in js["enum"]):
        raise SchemaError(f"{path}: must be one of {json.dumps(js['enum'])}")
    if isinstance(v, str):
        if "minLength" in js and len(v) < js["minLength"]:
            raise SchemaError(f"{path}: text shorter than {js['minLength']}")
        if "maxLength" in js and len(v) > js["maxLength"]:
            raise SchemaError(f"{path}: text longer than {js['maxLength']}")
        if "pattern" in js:
            _match_pattern(js["pattern"], v, path)
        if js.get("format") == "date-time" and not _is_datetime(v):
            raise SchemaError(f"{path}: expected RFC 3339 date-time")
        if js.get("contentEncoding") == "base64url" and not _BASE64URL.match(v):
            raise SchemaError(f"{path}: expected bytes in base64url")
    if type(v) in (int, float):
        if "minimum" in js and v < js["minimum"]:
            raise SchemaError(f"{path}: {v} is below minimum {js['minimum']}")
        if "maximum" in js and v > js["maximum"]:
            raise SchemaError(f"{path}: {v} is above maximum {js['maximum']}")
        if "exclusiveMinimum" in js and v <= js["exclusiveMinimum"]:
            raise SchemaError(f"{path}: {v} must be above {js['exclusiveMinimum']}")
        if "exclusiveMaximum" in js and v >= js["exclusiveMaximum"]:
            raise SchemaError(f"{path}: {v} must be below {js['exclusiveMaximum']}")
        if "multipleOf" in js and not _is_multiple(v, js["multipleOf"]):
            raise SchemaError(f"{path}: {v} is not a multiple of {js['multipleOf']}")
    if isinstance(v, list):
        if "minItems" in js and len(v) < js["minItems"]:
            raise SchemaError(f"{path}: fewer than {js['minItems']} items")
        if "maxItems" in js and len(v) > js["maxItems"]:
            raise SchemaError(f"{path}: more than {js['maxItems']} items")
        items, first = js.get("items", True), js.get("prefixItems", [])
        if isinstance(items, list):  # before draft 2020-12: items is a list, additionalItems the rest
            items, first = js.get("additionalItems", True), items
        for i, x in enumerate(v):
            _validate(x, first[i] if i < len(first) else items, root, f"{path}[{i}]", depth + 1)
        if "contains" in js:
            n = sum(_fits(x, js["contains"], root, f"{path}[{i}]", depth) for i, x in enumerate(v))
            if n < js.get("minContains", 1) or n > js.get("maxContains", n):
                raise SchemaError(f"{path}: {n} items are of the kind the schema counts")
        if js.get("uniqueItems") and len({json.dumps(x, sort_keys=True) for x in v}) != len(v):
            raise SchemaError(f"{path}: items must be unique")
    if isinstance(v, dict):
        props = js.get("properties", {})
        for k in js.get("required", []):
            if k not in v:
                raise SchemaError(f"{path}: missing required field {k!r}")
        if "minProperties" in js and len(v) < js["minProperties"]:
            raise SchemaError(f"{path}: fewer than {js['minProperties']} fields")
        if "maxProperties" in js and len(v) > js["maxProperties"]:
            raise SchemaError(f"{path}: more than {js['maxProperties']} fields")
        add = js.get("additionalProperties", True)
        if "unevaluatedProperties" in js:
            if any(kw in js for kw in _COMBINED):
                raise _Unchecked(f"{path}: 'unevaluatedProperties' next to combined schemas cannot be checked")
            add = js.get("additionalProperties", js["unevaluatedProperties"])
        patterns = js.get("patternProperties", {})
        for name, needs in _dependencies(js):
            if name in v:
                if isinstance(needs, list):
                    for k in needs:
                        if k not in v:
                            raise SchemaError(f"{path}: field {name!r} needs field {k!r}")
                else:
                    _validate(v, needs, root, path, depth + 1)
        for k, x in v.items():
            sub = f"{path}.{k}"
            if "propertyNames" in js:
                _validate(k, js["propertyNames"], root, f"{path}: the name {k!r}", depth + 1)
            named = [s for p, s in patterns.items() if _pattern_found(p, k, path)]
            for s in named:
                _validate(x, s, root, sub, depth + 1)
            if k in props:
                _validate(x, props[k], root, sub, depth + 1)
            elif named:
                pass
            elif add is False:
                raise SchemaError(f"{path}: unknown field {k!r}")
            elif isinstance(add, dict):
                _validate(x, add, root, sub, depth + 1)
    for kw in ("allOf",):
        for s in js.get(kw, []):
            _validate(v, s, root, path, depth + 1)
    if "anyOf" in js:
        errs, unknown = [], None
        for s in js["anyOf"]:
            try:
                _validate(v, s, root, path, depth + 1)
                break
            except _Unchecked as e:
                unknown = e
            except SchemaError as e:
                errs.append(str(e))
        else:
            if unknown is not None:     # it may have fitted: around it, "not" must not read this as a no
                raise unknown
            raise SchemaError(f"{path}: matches no alternative ({'; '.join(errs)})")
    if "oneOf" in js:
        ok = 0
        for s in js["oneOf"]:
            ok += _fits(v, s, root, path, depth)
        if ok != 1:
            raise SchemaError(f"{path}: must match exactly one alternative, matched {ok}")
    if "not" in js and _fits(v, js["not"], root, path, depth):
        raise SchemaError(f"{path}: this value is excluded")
    if "if" in js:
        _validate(v, js.get("then" if _fits(v, js["if"], root, path, depth) else "else", True), root, path, depth + 1)


def _dependencies(js):
    """[(field, the fields it needs, or the schema that then applies)]"""
    return [x for kw in ("dependentRequired", "dependentSchemas", "dependencies") for x in js.get(kw, {}).items()]


# ---- patterns from outside (audit round 2, R-P8) ------------------------------------
#
# Python's regular expressions backtrack and cannot be interrupted: "^(a+)+$" on thirty
# characters keeps a whole host busy for minutes. A pattern in a schema comes from outside,
# and the text it is applied to comes from the caller. So only patterns whose worst case is
# known are applied, and the text length is limited so that the worst case stays small.
# A pattern outside this subset rejects the value (fail closed) and names the reason.

MAX_PATTERN_LEN = 512
PATTERN_WORK = 20_000_000  # upper bound on matching steps for one value

try:  # Python 3.11+
    from re import _parser as _sre
    from re import _constants as _srec
except ImportError:  # Python 3.9, 3.10
    import sre_parse as _sre
    import sre_constants as _srec


def _pattern_cost(items, inside):
    """Count the repeats of a parsed pattern; raise ValueError for a risky construct.

    inside: we are in the body of a repeat that can run more than once."""
    n = 0
    for op, av in items:
        name = str(op)
        if name in ("MAX_REPEAT", "MIN_REPEAT", "POSSESSIVE_REPEAT"):
            lo, hi, body = av
            variable = hi != lo
            many = hi == _srec.MAXREPEAT or hi > 1
            if many and variable:
                if inside:
                    raise ValueError("a repeat inside a repeat")
                n += 1
            n += _pattern_cost(body, inside or many)
        elif name == "SUBPATTERN":
            n += _pattern_cost(av[-1], inside)
        elif name == "ATOMIC_GROUP":
            n += _pattern_cost(av, inside)
        elif name == "BRANCH":
            firsts = []
            for alt in av[1]:
                if inside:  # each round of the repeat must have one way to go
                    first = alt[0] if len(alt) else None
                    if first is None or str(first[0]) != "LITERAL" or first[1] in firsts:
                        raise ValueError("alternatives inside a repeat that can start alike")
                    firsts.append(first[1])
                n += _pattern_cost(alt, inside)
        elif name in ("GROUPREF", "GROUPREF_EXISTS"):
            raise ValueError("a back-reference")
        elif name in ("ASSERT", "ASSERT_NOT"):
            n += _pattern_cost(av[1], inside)
    return n


@functools.lru_cache(maxsize=256)
def _pattern_plan(pattern):
    """(compiled pattern, longest text it may be applied to) or (None, reason)."""
    if not isinstance(pattern, str):
        return None, "is not text"
    if len(pattern) > MAX_PATTERN_LEN:
        return None, f"is longer than {MAX_PATTERN_LEN} characters"
    try:
        parsed = _sre.parse(pattern)
        repeats = _pattern_cost(parsed, False)
        rx = re.compile(pattern)
    except ValueError as e:
        return None, f"contains {e}"
    except (re.error, RecursionError, OverflowError, TypeError, AttributeError, IndexError):
        return None, "is not a supported regular expression"
    items = list(parsed)
    anchored = bool(items) and str(items[0][0]) == "AT" and str(items[0][1]) in ("AT_BEGINNING", "AT_BEGINNING_STRING")
    degree = repeats + (0 if anchored else 1)  # an unanchored search retries at every position
    limit = 0xFFFF if degree <= 1 else int(PATTERN_WORK ** (1.0 / degree))
    return rx, limit


def _match_pattern(pattern, text, path):
    if not _pattern_found(pattern, text, path):
        raise SchemaError(f"{path}: text does not match {pattern!r}")


def _pattern_found(pattern, text, path):
    rx, limit = _pattern_plan(pattern)
    if rx is None:
        raise _Unchecked(f"{path}: pattern {str(pattern)[:60]!r} {limit}; it cannot be checked safely")
    if len(text) > limit:
        raise _Unchecked(f"{path}: text longer than {limit} characters cannot be checked safely against "
                         f"{pattern[:60]!r}")
    return rx.search(text) is not None


def _same(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(_same, a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(x, b[k]) for k, x in a.items())
    return a == b


def _typename(v):
    return {dict: "object", list: "array", str: "string", bool: "boolean",
            int: "integer", float: "number", type(None): "null"}.get(type(v), type(v).__name__)


# ---- values: plain JSON (MCP) <-> Volmandaat text form -----------------------------

def json_to_axl(v, schema=None, depth=0):
    """Plain JSON (as MCP sends it) -> Volmandaat text form.

    Strings that start with "~", "b64:" or "t:" and map keys that start with "$" or "~"
    get the Volmandaat "~" escape, so they survive the trip unchanged. Where the schema says
    bytes (base64url) or time (date-time), the value is turned into a real Volmandaat bytes or
    time value.
    """
    if depth > 32:
        raise SchemaError("value nested too deep")
    schema = schema if isinstance(schema, dict) else {}
    if isinstance(v, str):
        if schema.get("contentEncoding") == "base64url" and re.fullmatch(r"[A-Za-z0-9_-]*", v):
            return "b64:" + v
        if schema.get("format") == "date-time":
            m = re.fullmatch(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})Z", v)
            if m:
                return "t:" + m.group(1) + "Z"
        return "~" + v if v.startswith(("~", "b64:", "t:")) else v
    if isinstance(v, list):
        return [json_to_axl(x, schema.get("items"), depth + 1) for x in v]
    if isinstance(v, dict):
        props = schema.get("properties", {}) if isinstance(schema.get("properties"), dict) else {}
        add = schema.get("additionalProperties")
        out = {}
        for k, x in v.items():
            out["~" + k if k.startswith(("$", "~")) else k] = json_to_axl(
                x, props.get(k, add if isinstance(add, dict) else None), depth + 1)
        return out
    if isinstance(v, float) and not math.isfinite(v):
        raise SchemaError("NaN and Infinity are not allowed")
    return v


def axl_to_json(v, depth=0):
    """Volmandaat text form -> plain JSON. Untrusted text stays marked as {"$untrusted": ...}."""
    if depth > 32:
        raise SchemaError("value nested too deep")
    if isinstance(v, str):
        if v.startswith("~"):
            return v[1:]
        if v.startswith("b64:"):
            return v[4:]
        if v.startswith("t:"):
            return v[2:]
        return v
    if isinstance(v, list):
        return [axl_to_json(x, depth + 1) for x in v]
    if isinstance(v, dict):
        if len(v) == 1 and "$untrusted" in v:
            return {"$untrusted": v["$untrusted"]}
        return {(k[1:] if k.startswith("~") else k): axl_to_json(x, depth + 1) for k, x in v.items()}
    return v
