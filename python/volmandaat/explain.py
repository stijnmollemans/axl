"""Explain a Volmandaat message in plain language, for the people who supervise agents.

Volmandaat has three forms of one message: binary (for machines), JSON text (for AIs) and this
sentence form (for humans). explain() is one-way: it is for reading logs and approving actions,
not for sending.

    >>> explain({"v":1,"op":"call","id":7,"to":"lamp.set","args":{"on":True,"pct":40}})
    'Call lamp.set with on = true, pct = 40 (#7).'
    >>> explain({"v":1,"op":"call","id":7,"to":"lamp.set","args":{"pct":40}}, lang="nl")
    'Roep lamp.set aan met pct = 40 (#7).'
    >>> explain({"v":1,"op":"call","id":7,"to":"lamp.set","args":{"pct":40}}, lang="fr")
    'Appelle lamp.set avec pct = 40 (#7).'

Command line: python -m volmandaat.explain [--lang nl|fr] '<json message>'   (or the message on stdin)

Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import json
import re
import sys

from .plan import PLAN_TOOL

REVOKE_TOOL = "axl.revoke"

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
        "with": "with", "rcpt": "with a signed receipt", "apr": "with {n} signed approval(s)",
        "apr_need": "still needs the signed approval of {n} person(s)", "revoke": "Withdraw a right, for good",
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
        "with": "met", "rcpt": "met ondertekend ontvangstbewijs", "apr": "met {n} ondertekende goedkeuring(en)",
        "apr_need": "heeft nog de ondertekende goedkeuring van {n} perso(o)n(en) nodig",
        "revoke": "Trek een recht in, voorgoed",
    },
    "fr": {
        "call": "Appelle {to} avec {args}", "call0": "Appelle {to}", "result": "Résultat {res}",
        "result0": "Terminé", "error": "Refusé ou échoué ({code}) : {msg}",
        "discover": "Demande quels outils ce droit permet d'utiliser",
        "describe": "Demande la description complète de {to}", "hello": "Prouve l'identité pour ce canal",
        "sub": "S'abonne à {to}", "event": "Mise à jour {res}", "cancel": "Annule la demande",
        "delegate": "Transmet un droit plus restreint", "plan": "Exécute un plan de {n} étape(s) : {steps}",
        "each": "{to} pour chaque élément de {ref}",
        "dry": "essai à blanc : seuls les droits et les arguments sont vérifiés, rien n'est exécuté",
        "idem": "une seule fois au plus, clé {k}", "pick": "ne renvoie que {p}", "untrusted": "non fiable",
        "replayed": "réponse répétée, pas exécutée à nouveau", "true": "vrai", "false": "faux",
        "with": "avec", "rcpt": "avec un reçu signé", "apr": "avec {n} approbation(s) signée(s)",
        "apr_need": "nécessite encore l'approbation signée de {n} personne(s)",
        "revoke": "Retire un droit, définitivement",
    },
}


def _val(v, t, depth=0, quote=False):
    if isinstance(v, dict) and set(v) == {"$untrusted"}:
        s = str(v["$untrusted"])
        s = s[:60] + "…" if len(s) > 60 else s
        if _hidden(s) or "«" in s or "»" in s:  # it must not be able to close its own quotes (R-P5)
            s = json.dumps(s, ensure_ascii=True)[1:-1]
        return f"«{s}» ({t['untrusted']})"
    if v is True:
        return t["true"]
    if v is False:
        return t["false"]
    if v is None:
        return "null"
    if isinstance(v, str):
        short = v if len(v) <= 60 else v[:60] + "…"
        # text that could pass for more fields or hide characters is shown quoted (audit P9)
        return json.dumps(short, ensure_ascii=True) if _hidden(short) \
            else json.dumps(short, ensure_ascii=False) if quote and _AMBIGUOUS.search(short) else short
    if isinstance(v, (int, float)):
        return repr(v)
    if depth >= 2:
        return "{…}" if isinstance(v, dict) else "[…]"
    if isinstance(v, list):
        inner = ", ".join(_val(x, t, depth + 1, quote) for x in v[:5])
        return f"[{inner}{', …' if len(v) > 5 else ''}]"
    return "{" + _pairs(v, t, depth + 1) + "}"


_PLAIN_KEY = re.compile(r"[A-Za-z0-9_.\-~]+")
_AMBIGUOUS = re.compile(r"[,=;{}\[\]\"→]|^\s|\s$")


# printable for Python's tables, nothing or a blank on the screen: fillers, joiners, variation selectors
INVISIBLE = re.compile("[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2800\u3164\ufe00-\ufe0f\uffa0"
                       "\U000e0000-\U000e0fff]")


def _hidden(s):
    return any(not c.isprintable() and c != " " for c in s) or INVISIBLE.search(s) is not None


def _key(k):
    k = str(k)
    return k if _PLAIN_KEY.fullmatch(k) else json.dumps(k, ensure_ascii=True)


_PLAIN_REF = re.compile(r"@[A-Za-z0-9_.]+")


def _q(v):
    """Any text the sender chose (tool name, key, path, error code), safe inside the sentence:
    plain names as they are, everything else quoted with hidden characters escaped. Without
    this a key such as "k; dry run: nothing is executed" would read as a note of the
    sentence itself (audit round 2, R-P5)."""
    s = str(v)
    if _PLAIN_KEY.fullmatch(s) or _PLAIN_REF.fullmatch(s):
        return s
    return json.dumps(s[:60] + "…" if len(s) > 60 else s, ensure_ascii=True)


def _pairs(d, t, depth=0):
    items = list(d.items())
    s = ", ".join(f"{_key(k)} = {_val(v, t, depth, True)}" for k, v in items[:8])
    if len(items) > 8:  # never hide which fields were left out (audit P9)
        s += f", … (+{len(items) - 8}: {', '.join(_key(k) for k, _ in items[8:])})"
    return s


def explain(msg, lang="en"):
    """One sentence for a message in text form (a dict). lang: 'en', 'nl' or 'fr'."""
    t = _T.get(lang, _T["en"])
    op, to, args = msg.get("op"), msg.get("to"), msg.get("args") or {}
    meta = msg.get("meta") or {}
    if op == "call" and to == PLAN_TOOL and isinstance(args.get("steps"), list):
        parts = []
        for s in args["steps"]:
            if not isinstance(s, dict):
                continue
            name = _key(s.get("to"))
            if isinstance(s.get("args"), dict) and s["args"]:
                name += "(" + _pairs(s["args"], t, 1) + ")"  # step arguments are shown too (audit P9)
            parts.append(t["each"].format(to=name, ref=_q(s["each"])) if "each" in s else name)
        text = t["plan"].format(n=len(args["steps"]), steps=" → ".join(parts))
    elif op == "call" and to == REVOKE_TOOL:
        text = t["revoke"]  # the arguments are a signed record and its proof: bytes, nothing to read
    elif op == "call":
        text = (t["call"] if args else t["call0"]).format(to=_q(to), args=_pairs(args, t) if isinstance(args, dict)
                                                         else _val(args, t))
    elif op in ("result", "event"):
        res = msg.get("res")
        if op == "result" and res in (None, {}):
            text = t["result0"]
        else:
            text = t[op].format(res=_pairs(res, t) if isinstance(res, dict) else _val(res, t))
    elif op == "error":
        e = msg.get("err") or {}
        text = t["error"].format(code=_q(e.get("code")), msg=_val(e.get("msg"), t))
    elif op in ("discover", "describe", "hello", "sub", "cancel", "delegate"):
        text = t[op].format(to=_q(to))
    else:
        text = _q(op)
    notes = []
    if meta.get("dry") is True:
        notes.append(t["dry"])
    if "idem" in meta:
        notes.append(t["idem"].format(k=_q(meta["idem"])))
    if isinstance(meta.get("pick"), list):
        notes.append(t["pick"].format(p=", ".join(_q(p) for p in meta["pick"])))
    if meta.get("replayed") is True:
        notes.append(t["replayed"])
    if "rcpt" in meta:
        notes.append(t["rcpt"])
    apr = (msg.get("ext") or {}).get("apr") if isinstance(msg.get("ext"), dict) else None
    if op == "call" and isinstance(apr, list) and apr:
        notes.append(t["apr"].format(n=len(apr)))
    if op == "error" and isinstance(meta.get("apr"), list) and meta["apr"]:
        notes.append(t["apr_need"].format(n=sum(_need(a) for a in meta["apr"])))
    tail = f" ({'; '.join(notes)})" if notes else ""
    return f"{text}{tail} (#{_q(msg.get('id'))})."


def _need(entry):
    """How many people one entry of meta.apr still waits for."""
    n = entry.get("n", 1) if isinstance(entry, dict) else 1
    return n if type(n) is int and 1 <= n <= 4 else 1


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
