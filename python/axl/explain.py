"""Explain an AXL message in plain language, for the people who supervise agents.

AXL has three forms of one message: binary (for machines), JSON text (for AIs) and this
sentence form (for humans). explain() is one-way: it is for reading logs and approving actions,
not for sending.

    >>> explain({"v":1,"op":"call","id":7,"to":"lamp.set","args":{"on":True,"pct":40}})
    'Call lamp.set with on = true, pct = 40 (#7).'
    >>> explain({"v":1,"op":"call","id":7,"to":"lamp.set","args":{"pct":40}}, lang="nl")
    'Roep lamp.set aan met pct = 40 (#7).'

Command line: python -m axl.explain [--lang nl] '<json message>'   (or the message on stdin)

AXL was conceived by Stijn Mollemans. See NOTICE.
"""
import json
import sys

from .plan import PLAN_TOOL

_T = {
    "en": {
        "call": "Call {to} with {args}", "call0": "Call {to}", "result": "Result {res}",
        "result0": "Done", "error": "Refused or failed ({code}): {msg}",
        "discover": "Ask which tools this capability may use", "describe": "Ask for the full description of {to}",
        "hello": "Prove identity for this channel", "sub": "Subscribe to {to}", "event": "Update {res}",
        "cancel": "Cancel request", "delegate": "Hand on a narrower right",
        "plan": "Run a plan of {n} step(s): {steps}", "each": "{to} for each of {ref}",
        "dry": "dry run: only check rights and arguments, nothing is executed",
        "idem": "at most once, key {k}", "pick": "return only {p}", "untrusted": "untrusted",
        "replayed": "repeated answer, not run again", "true": "true", "false": "false",
        "with": "with",
    },
    "nl": {
        "call": "Roep {to} aan met {args}", "call0": "Roep {to} aan", "result": "Resultaat {res}",
        "result0": "Klaar", "error": "Geweigerd of mislukt ({code}): {msg}",
        "discover": "Vraag welke tools deze bevoegdheid mag gebruiken",
        "describe": "Vraag de volledige beschrijving van {to}", "hello": "Bewijs identiteit voor dit kanaal",
        "sub": "Abonneer op {to}", "event": "Update {res}", "cancel": "Annuleer verzoek",
        "delegate": "Geef een beperkter recht door", "plan": "Voer een plan van {n} stap(pen) uit: {steps}",
        "each": "{to} voor elk element van {ref}",
        "dry": "proefrun: enkel rechten en argumenten controleren, er wordt niets uitgevoerd",
        "idem": "hooguit één keer, sleutel {k}", "pick": "geef enkel {p} terug", "untrusted": "onbetrouwbaar",
        "replayed": "herhaald antwoord, niet opnieuw uitgevoerd", "true": "waar", "false": "onwaar",
        "with": "met",
    },
}


def _val(v, t, depth=0):
    if isinstance(v, dict) and set(v) == {"$untrusted"}:
        s = str(v["$untrusted"])
        return f"«{s[:60] + '…' if len(s) > 60 else s}» ({t['untrusted']})"
    if v is True:
        return t["true"]
    if v is False:
        return t["false"]
    if v is None:
        return "null"
    if isinstance(v, str):
        return v if len(v) <= 60 else v[:60] + "…"
    if isinstance(v, (int, float)):
        return repr(v)
    if depth >= 2:
        return "{…}" if isinstance(v, dict) else "[…]"
    if isinstance(v, list):
        inner = ", ".join(_val(x, t, depth + 1) for x in v[:5])
        return f"[{inner}{', …' if len(v) > 5 else ''}]"
    return "{" + _pairs(v, t, depth + 1) + "}"


def _pairs(d, t, depth=0):
    items = list(d.items())
    s = ", ".join(f"{k} = {_val(v, t, depth)}" for k, v in items[:8])
    return s + (", …" if len(items) > 8 else "")


def explain(msg, lang="en"):
    """One sentence for a message in text form (a dict). lang: 'en' or 'nl'."""
    t = _T.get(lang, _T["en"])
    op, to, args = msg.get("op"), msg.get("to"), msg.get("args") or {}
    meta = msg.get("meta") or {}
    if op == "call" and to == PLAN_TOOL and isinstance(args.get("steps"), list):
        parts = []
        for s in args["steps"]:
            if not isinstance(s, dict):
                continue
            name = str(s.get("to"))
            parts.append(t["each"].format(to=name, ref=s["each"]) if "each" in s else name)
        text = t["plan"].format(n=len(args["steps"]), steps=" → ".join(parts))
    elif op == "call":
        text = (t["call"] if args else t["call0"]).format(to=to, args=_pairs(args, t))
    elif op in ("result", "event"):
        res = msg.get("res")
        if op == "result" and res in (None, {}):
            text = t["result0"]
        else:
            text = t[op].format(res=_pairs(res, t) if isinstance(res, dict) else _val(res, t))
    elif op == "error":
        e = msg.get("err") or {}
        text = t["error"].format(code=e.get("code"), msg=_val(e.get("msg"), t))
    elif op in t:
        text = t[op].format(to=to)
    else:
        text = str(op)
    notes = []
    if meta.get("dry") is True:
        notes.append(t["dry"])
    if "idem" in meta:
        notes.append(t["idem"].format(k=meta["idem"]))
    if isinstance(meta.get("pick"), list):
        notes.append(t["pick"].format(p=", ".join(map(str, meta["pick"]))))
    if meta.get("replayed") is True:
        notes.append(t["replayed"])
    tail = f" ({'; '.join(notes)})" if notes else ""
    return f"{text}{tail} (#{msg.get('id')})."


def catalog_text(items, lang="en"):
    """The model view of a discover result: one line per tool, machine fields left out.

    Hashes, kinds and scopes are for the runtime (which pins and checks them), not for the
    model. A model reads "name {schema} - doc" faster and with far fewer tokens than JSON.
    Documentation from outside is marked, so the model treats it as data.
    """
    mark = _T.get(lang, _T["en"])["untrusted"]
    lines = []
    for it in items:
        doc = it.get("doc", "")
        if isinstance(doc, dict) and set(doc) == {"$untrusted"}:
            doc = f"({mark}) {doc['$untrusted']}"
        exact = "" if it.get("exact", True) else " [describe for full schema]"
        lines.append(f"{it['name']} {it.get('schema', '{}')}{exact} - {doc}".rstrip(" -"))
    return "\n".join(lines)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    lang = "en"
    if argv[:1] == ["--lang"] and len(argv) >= 2:
        lang, argv = argv[1], argv[2:]
    src = argv[0] if argv else sys.stdin.read()
    for line in src.strip().splitlines():
        if line.strip():
            print(explain(json.loads(line), lang))


if __name__ == "__main__":
    main()
