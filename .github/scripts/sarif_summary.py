#!/usr/bin/env python3
"""Print the CodeQL results of a SARIF directory to the job log and the job summary.

The code-scanning alerts of a repository are only visible to people with write access.
This prints the same results in the public workflow log, so that anyone can check what
CodeQL reported for a commit. It never fails the job: triage happens in the Security tab
and in docs/audits/.
"""
import glob
import json
import os
import sys


def main(folder):
    lines = []
    total = 0
    for path in sorted(glob.glob(os.path.join(folder, "*.sarif"))):
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        for run in doc.get("runs", []):
            rules = run.get("tool", {}).get("driver", {}).get("rules", [])
            for ext in run.get("tool", {}).get("extensions", []):
                rules += ext.get("rules", [])
            results = run.get("results", [])
            total += len(results)
            lines.append("%s: %d rules, %d results" % (os.path.basename(path), len(rules), len(results)))
            for r in results:
                loc = (r.get("locations") or [{}])[0].get("physicalLocation", {})
                uri = loc.get("artifactLocation", {}).get("uri", "?")
                line = loc.get("region", {}).get("startLine", 0)
                msg = r.get("message", {}).get("text", "").split("\n")[0][:160]
                lines.append("  %s  %s:%s  %s" % (r.get("ruleId", "?"), uri, line, msg))
    if not lines:
        lines.append("no SARIF file found in %s" % folder)
    lines.append("total results: %d" % total)
    text = "\n".join(lines)
    print(text)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("```\n" + text + "\n```\n")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "sarif-results")
