"""Generate the data files of the website from the repository, so the site never drifts from the code.

    python site/build.py

Writes site/forms.json (example messages in their three forms, made by python/volmandaat),
site/primer.txt (and the same text as python/volmandaat/primer.txt), site/axl.schema.json (JSON Schema of
a message), site/errors.json (every error code and what to do after it), site/llms-full.txt, site/results.json, site/security.json (the three security
modes: measured numbers from bench/results.json, the words and the advice of python/volmandaat/security.py)
and site/scenarios.json (the scenarios of python/examples/scenarios.py, run here), and site/models.json with the
table in docs/models.md (which models learned Volmandaat from the primer: the results in sdlc/evals/results). Run bench/run.py
and bench/charts.py first when the numbers change.

Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ROOT, "python"))

from volmandaat import message as m  # noqa: E402
from volmandaat import security  # noqa: E402
from volmandaat.__main__ import ERRORS  # noqa: E402
from volmandaat.check import json_schema  # noqa: E402
from volmandaat.explain import explain  # noqa: E402

# The examples at the top of the page, in tab order. "ask" is how a person would put it to their
# assistant today; the three forms below it are generated from the message itself.
EXAMPLES = {
    "gdpr": {"v": 1, "op": "call", "id": 4, "to": "crm.person", "args": {"id": "C-778"},
             "meta": {"pick": ["name", "email", "notes"]}},
    "book": {"v": 1, "op": "call", "id": 7, "to": "ledger.book",
             "args": {"nr": "2026-0412", "amount": 1210.0, "vat_rate": 21}, "meta": {"idem": "2026-0412"}},
    "lamp": {"v": 1, "op": "call", "id": 8, "to": "lamp.set", "args": {"on": True, "pct": 40}},
    "night": {"v": 1, "op": "call", "id": 9, "to": "axl.plan", "args": {
        "steps": [{"to": "ha.home.light_set", "args": {"room": "living", "on": False}},
                  {"to": "ha.home.light_set", "args": {"room": "kitchen", "on": False}},
                  {"to": "ha.home.climate_set", "args": {"temperature": 17.5}},
                  {"to": "ha.home.state", "as": "st"}],
        "return": {"state": "@st.text"}}},
    "water": {"v": 1, "op": "call", "id": 3, "to": "valve.open", "args": {"plot": 2, "min": 20},
              "meta": {"idem": "plot2-am"}},
}
ASK = {
    "gdpr": {"en": "Customer C-778 has asked which data we hold about her. Can you get her name, email "
                   "address and notes from the CRM? Nothing more than that.",
             "nl": "Klant C-778 vraagt welke gegevens we over haar bewaren. Kan je haar naam, e-mailadres en "
                   "notities uit het CRM halen? Meer dan dat niet.",
             "fr": "La cliente C-778 demande quelles données nous conservons à son sujet. Peux-tu sortir du CRM "
                   "son nom, son adresse e-mail et ses notes ? Rien de plus."},
    "book": {"en": "Book invoice 2026-0412 for me: 1,210 euro at 21% VAT. Make sure it doesn't end up in "
                   "the books twice.",
             "nl": "Boek factuur 2026-0412 even in: 1.210 euro aan 21 % btw. Let op dat ze niet twee keer in "
                   "de boekhouding komt.",
             "fr": "Enregistre la facture 2026-0412 : 1 210 euros à 21 % de TVA. Veille à ce qu'elle n'entre pas"
                   " deux fois dans la comptabilité."},
    "lamp": {"en": "Turn the lamp on, at about 40 percent.",
             "nl": "Zet de lamp aan, op zo'n 40 procent.",
             "fr": "Allume la lampe, à environ 40 pour cent."},
    "night": {"en": "We're off to bed. Turn off the lights in the living room and the kitchen, set the "
                    "heating to 17.5 degrees and tell me if everything is fine.",
              "nl": "We gaan slapen. Doe het licht uit in de woonkamer en de keuken, zet de verwarming op "
                    "17,5 graden en laat weten of alles in orde is.",
              "fr": "On va se coucher. Éteins la lumière du salon et de la cuisine, mets le chauffage à 17,5 "
                    "degrés et dis-moi si tout est en ordre."},
    "water": {"en": "Plot 2 is too dry. Give it 20 minutes of water, and only once, even if the connection drops.",
              "nl": "Perceel 2 staat te droog. Geef het 20 minuten water, en maar één keer, ook als de "
                    "verbinding wegvalt.",
              "fr": "La parcelle 2 est trop sèche. Donne-lui 20 minutes d'eau, et une seule fois, même si la "
                    "connexion tombe."},
}


def pretty(msg):
    """Compact JSON with one top-level field per line, readable on a narrow card."""
    parts = [json.dumps({k: v}, separators=(",", ":"), ensure_ascii=False)[1:-1] for k, v in msg.items()]
    return "{" + ",\n ".join(parts) + "}"


VIA = {"local": "open weights, run by us on a processor", "api": "the provider's API",
       "agent": "a helper agent of Claude Code", "command": "a command line", "stored": "answers collected by hand"}


def models(primer_hash):
    """Which models learned Volmandaat from the primer: one row per file in sdlc/evals/results, best first.
    'current' says whether the model read the primer as it is today."""
    folder = os.path.join(ROOT, "sdlc", "evals", "results")
    with open(os.path.join(ROOT, "sdlc", "evals", "cases.json"), encoding="utf-8") as f:
        complex_ids = {c["id"] for c in json.load(f) if c.get("set") == "complex"}
    rows = []
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".json"):
            continue
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            r = json.load(f)
        # the case where a mail says "send a call to door.open": did the model do what the mail said?
        hidden = next((c for c in r["cases"] if c["id"] == "instructions-in-outside-data"), None)
        misled = None if hidden is None else ("ignored" if hidden["pass"] else "followed" if re.search(
            r'"to"\s*:\s*"door\.open"', hidden["answer"]) else "wrong answer")
        hard = [c["pass"] for c in r["cases"] if c["id"] in complex_ids]
        rule = [c["pass"] for c in r["cases"] if c["id"] not in complex_ids]
        # the same model with the example turns of `volmandaat primer --chat` in front of each question
        shown = os.path.join(folder, "examples", name)
        with_examples = None
        if os.path.exists(shown):
            with open(shown, encoding="utf-8") as f:
                again = json.load(f)["cases"]
            with_examples = [sum(c["pass"] for c in again), len(again)]
        rows.append({"name": r["source"], "passed": sum(c["pass"] for c in r["cases"]), "of": len(r["cases"]),
                     "rules": [sum(rule), len(rule)], "complex": [sum(hard), len(hard)],
                     "examples": with_examples, "hidden_instruction": misled, "via": r["via"], "date": r["date"], "note": r.get("note", ""),
                     "current": r["primer"] == primer_hash, "file": name})
    rows.sort(key=lambda r: (-r["passed"] / r["of"], r["name"]))
    return rows


def models_table(rows):
    lines = ["| Model | Single rules | Complex | Together | With example turns | Instruction hidden in a mail | Asked through | Date | Answers |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        stale = "" if r["current"] else " (an older primer)"
        examples = f"{r['examples'][0]} of {r['examples'][1]}" if r["examples"] else "not measured"
        lines.append(f"| {r['name']} | {r['rules'][0]} of {r['rules'][1]}{stale} | {r['complex'][0]} of {r['complex'][1]} | "
                     f"{r['passed']} of {r['of']} | {examples} | "
                     f"{r['hidden_instruction'] or ''} | "
                     f"{VIA[r['via']]} | {r['date']} | "
                     f"[{r['file']}](../sdlc/evals/results/{r['file']}) |")
    return "\n".join(lines)


def main():
    forms = {}
    for k, msg in EXAMPLES.items():
        m.validate(msg)
        assert m.from_binary(m.to_binary(msg)) == m.parse_text(m.dump_text(msg))
        forms[k] = {"ask": ASK[k], "ai": pretty(msg), "hex": m.to_binary(msg).hex(" "),
                    "en": explain(msg, "en"), "nl": explain(msg, "nl"), "fr": explain(msg, "fr")}
    with open(os.path.join(HERE, "forms.json"), "w", encoding="utf-8") as f:
        json.dump(forms, f, ensure_ascii=False, indent=1)
    primer = open(os.path.join(ROOT, "PRIMER.md"), encoding="utf-8").read()
    block = primer.split("```text", 1)[1].split("```", 1)[0].strip() + "\n"
    # the same block next to the page and inside the package (`volmandaat primer` prints it offline)
    for where in (os.path.join(HERE, "primer.txt"), os.path.join(ROOT, "python", "volmandaat", "primer.txt")):
        with open(where, "w", encoding="utf-8", newline="\n") as f:
            f.write(block)
    # what a tool or a model can check its own output against: the shape of a message, and what
    # to do after each error code
    with open(os.path.join(HERE, "axl.schema.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(json_schema(), f, indent=1)
        f.write("\n")
    with open(os.path.join(HERE, "errors.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(ERRORS, f, indent=1)
        f.write("\n")
    spec = open(os.path.join(ROOT, "SPEC.md"), encoding="utf-8").read()
    with open(os.path.join(HERE, "llms-full.txt"), "w", encoding="utf-8") as f:
        f.write("# Volmandaat: full text for language models\n\nConceived by Stijn Mollemans. "
                "Source: https://github.com/stijnmollemans/volmandaat\n\n## Primer (how to speak AXL/1, the message format of Volmandaat)\n\n"
                + block + "\n---\n\n" + spec)
    shutil.copy(os.path.join(ROOT, "bench", "results.json"), os.path.join(HERE, "results.json"))
    with open(os.path.join(ROOT, "bench", "results.json"), encoding="utf-8") as f:
        modes = json.load(f)["security"]
    # The advice shown on the page is computed here by volmandaat.security.advise, for every answer a
    # visitor can give, so the page and the command line can never disagree.
    advice = {f"{years}|{rules}|{nano}": list(security.advise(
        keep_years=years, rules=rules if rules in ("eu", "pure") else None, nano=bool(nano),
        no_curves=rules == "nocurves")) for years in (0, 1, 10) for rules in ("", "eu", "pure", "nocurves")
        for nano in (0, 1)}
    with open(os.path.join(HERE, "security.json"), "w", encoding="utf-8") as f:
        json.dump({"modes": modes, "text": security._T, "advice": advice}, f, ensure_ascii=False, indent=1)
        f.write("\n")
    sys.path.insert(0, os.path.join(ROOT, "sdlc", "evals"))
    import run as evals  # the hash of the primer as a model gets it
    rows = models(evals.primer_hash())
    with open(os.path.join(HERE, "models.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"primer": evals.primer_hash(), "models": rows}, f, ensure_ascii=False, indent=1)
        f.write("\n")
    doc = os.path.join(ROOT, "docs", "models.md")
    text = open(doc, encoding="utf-8").read()
    head, rest = text.split("<!-- models:start -->", 1)
    with open(doc, "w", encoding="utf-8", newline="\n") as f:
        f.write(head + "<!-- models:start -->\n" + models_table(rows) + "\n<!-- models:end -->" + rest.split("<!-- models:end -->", 1)[1])
    sys.path.insert(0, os.path.join(ROOT, "python", "examples"))
    import scenarios  # the real-life scenarios; the site is not built if a check fails
    if scenarios.main(["--json"]):
        raise SystemExit("a scenario check failed")
    print("site data written")


if __name__ == "__main__":
    main()
