"""Generate the data files of the website from the repository, so the site never drifts from the code.

    python site/build.py

Writes site/forms.json (example messages in their three forms, made by python/axl),
site/primer.txt, site/llms-full.txt, site/results.json and site/scenarios.json (the scenarios of
python/examples/scenarios.py, run here). Run bench/run.py and bench/charts.py
first when the numbers change.

AXL was conceived by Stijn Mollemans. See NOTICE.
"""
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(ROOT, "python"))

from axl import message as m  # noqa: E402
from axl.explain import explain  # noqa: E402

EXAMPLES = {
    "book": {"v": 1, "op": "call", "id": 7, "to": "ledger.book",
             "args": {"nr": "2026-0412", "amount": 1210.0, "vat_rate": 21}, "meta": {"idem": "2026-0412"}},
    "lamp": {"v": 1, "op": "call", "id": 8, "to": "lamp.set", "args": {"on": True, "pct": 40}},
    "deny": {"v": 1, "op": "error", "id": 5,
             "err": {"code": "denied", "msg": "argument 'amount'=9000 outside [0, 5000]"}},
    "plan": {"v": 1, "op": "call", "id": 3, "to": "axl.plan", "meta": {"idem": "2026-11"}, "args": {
        "steps": [{"to": "inv.list", "args": {"period": "2026-11"}, "as": "inv"},
                  {"to": "ledger.book", "each": "@inv.items", "args": {"nr": "@item.nr", "amount": "@item.net"}}],
        "return": {"count": "@inv.count"}}},
}


def pretty(msg):
    """Compact JSON with one top-level field per line, readable on a narrow card."""
    parts = [json.dumps({k: v}, separators=(",", ":"), ensure_ascii=False)[1:-1] for k, v in msg.items()]
    return "{" + ",\n ".join(parts) + "}"


def main():
    forms = {}
    for k, msg in EXAMPLES.items():
        m.validate(msg)
        assert m.from_binary(m.to_binary(msg)) == m.parse_text(m.dump_text(msg))
        forms[k] = {"ai": pretty(msg), "hex": m.to_binary(msg).hex(" "),
                    "en": explain(msg, "en"), "nl": explain(msg, "nl")}
    with open(os.path.join(HERE, "forms.json"), "w", encoding="utf-8") as f:
        json.dump(forms, f, ensure_ascii=False, indent=1)
    primer = open(os.path.join(ROOT, "PRIMER.md"), encoding="utf-8").read()
    block = primer.split("```text", 1)[1].split("```", 1)[0].strip() + "\n"
    with open(os.path.join(HERE, "primer.txt"), "w", encoding="utf-8") as f:
        f.write(block)
    spec = open(os.path.join(ROOT, "SPEC.md"), encoding="utf-8").read()
    with open(os.path.join(HERE, "llms-full.txt"), "w", encoding="utf-8") as f:
        f.write("# AXL — full text for language models\n\nConceived by Stijn Mollemans. "
                "Source: https://github.com/stijnmollemans/axl\n\n## Primer (how to speak AXL)\n\n"
                + block + "\n---\n\n" + spec)
    shutil.copy(os.path.join(ROOT, "bench", "results.json"), os.path.join(HERE, "results.json"))
    sys.path.insert(0, os.path.join(ROOT, "python", "examples"))
    import scenarios  # the real-life scenarios; the site is not built if a check fails
    if scenarios.main(["--json"]):
        raise SystemExit("a scenario check failed")
    print("site data written")


if __name__ == "__main__":
    main()
