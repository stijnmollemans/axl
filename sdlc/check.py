#!/usr/bin/env python3
"""Checks that the files an AI agent works from are present, short and not stale.

    python sdlc/check.py        prints 'sdlc: ok (N checks)' or lists what is wrong

No model is involved: the same input gives the same answer. Run by .github/workflows/sdlc.yml
and listed in CLAUDE.md. What it checks, and why, is in docs/sdlc.md.
"""
import html
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLAUDE_MD_MAX_LINES = 70          # one page: an agent reads all of it at the start of every session
INTENT_HEADINGS = ("Problem", "Outcome", "Who and what it touches", "Constraints", "Open questions")
PLAN_HEADINGS = ("Files", "Steps", "Risks", "Proof")
STATUSES = ("draft", "accepted", "built", "dropped")


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def front_matter(text):
    """The 'key: value' lines between the two '---' lines at the top, or None."""
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if m is None:
        return None
    return dict((k.strip(), v.strip()) for k, v in (line.split(":", 1) for line in m.group(1).splitlines() if ":" in line))


def headings(text):
    return [h.strip() for h in re.findall(r"^## +(.+)$", text, re.M)]


def check_claude_md(problems):
    text = read("CLAUDE.md")
    n = len(text.splitlines())
    if n > CLAUDE_MD_MAX_LINES:
        problems.append(f"CLAUDE.md has {n} lines, more than {CLAUDE_MD_MAX_LINES}: remove what is stale before adding")
    for need in ("## Map", "## Verify", "## Rules", "## Mistakes made before"):
        if need not in text:
            problems.append(f"CLAUDE.md lacks the section {need!r}")
    count = 2
    for token in re.findall(r"`([^`\n]+)`", text):  # every path it names must exist
        for word in token.replace("\\|", " ").split():
            if re.fullmatch(r"[\w.-]+(/[\w.-]+)+|[\w-]+\.(md|py|json|h|yml)", word) and not word.startswith(("-", "tests/")):
                count += 1
                if not os.path.exists(os.path.join(ROOT, word)):
                    problems.append(f"CLAUDE.md names {word}, which does not exist")
    for name in re.findall(r"skill `([\w-]+)`", text):
        count += 1
        if not os.path.isfile(os.path.join(ROOT, ".claude", "skills", name, "SKILL.md")):
            problems.append(f"CLAUDE.md names the skill {name}, which does not exist")
    return count


def check_skills_and_agents(problems):
    count = 0
    base = os.path.join(ROOT, ".claude", "skills")
    for name in sorted(os.listdir(base)):
        count += 1
        try:
            fm = front_matter(read(".claude", "skills", name, "SKILL.md"))
        except OSError:
            problems.append(f"skill {name}: no SKILL.md")
            continue
        if not fm or fm.get("name") != name or len(fm.get("description", "")) < 40:
            problems.append(f"skill {name}: front matter needs name: {name} and a description that says when to use it")
    for file in sorted(os.listdir(os.path.join(ROOT, ".claude", "agents"))):
        count += 1
        fm = front_matter(read(".claude", "agents", file))
        if not fm or fm.get("name") != file[:-3] or not fm.get("description") or not fm.get("tools"):
            problems.append(f"agent {file}: front matter needs name, description and tools")
    return count


def check_hooks(problems):
    settings = json.loads(read(".claude", "settings.json"))
    count = 0
    for group in settings.get("hooks", {}).values():
        for entry in group:
            for hook in entry.get("hooks", []):
                count += 1
                for path in re.findall(r"\$CLAUDE_PROJECT_DIR/([\w./-]+)", hook.get("command", "")):
                    if not os.path.isfile(os.path.join(ROOT, path)):
                        problems.append(f".claude/settings.json runs {path}, which does not exist")
    if count == 0:
        problems.append(".claude/settings.json defines no hook")
    return count


def check_intents(problems):
    base = os.path.join(ROOT, "docs", "intents")
    count = 0
    for name in sorted(os.listdir(base)):
        folder = os.path.join(base, name)
        if not os.path.isdir(folder):
            continue
        count += 1
        if not re.fullmatch(r"\d{4}-[a-z0-9-]+", name):
            problems.append(f"docs/intents/{name}: name it NNNN-short-title")
        try:
            intent = read("docs", "intents", name, "intent.md")
        except OSError:
            problems.append(f"docs/intents/{name}: no intent.md")
            continue
        status = re.search(r"^Status: *(\w+)", intent, re.M)
        if status is None or status.group(1) not in STATUSES:
            problems.append(f"docs/intents/{name}/intent.md: needs a line 'Status: ' with one of {', '.join(STATUSES)}")
        missing = [h for h in INTENT_HEADINGS if h not in headings(intent)]
        if missing:
            problems.append(f"docs/intents/{name}/intent.md lacks: {', '.join(missing)}")
        built = status is not None and status.group(1) == "built"
        for doc, need in (("spec.md", ()), ("plan.md", PLAN_HEADINGS)):
            path = os.path.join(folder, doc)
            if not os.path.isfile(path):
                if built:
                    problems.append(f"docs/intents/{name}: status is built but there is no {doc}")
                continue
            missing = [h for h in need if h not in headings(read("docs", "intents", name, doc))]
            if missing:
                problems.append(f"docs/intents/{name}/{doc} lacks: {', '.join(missing)}")
    return count


def check_evals(problems):
    cases = json.loads(read("sdlc", "evals", "cases.json"))
    ids = [c.get("id") for c in cases]
    if len(set(ids)) != len(ids):
        problems.append("sdlc/evals/cases.json: two cases share an id")
    for c in cases:
        if not c.get("task") or not ({"expect", "none"} & set(c)):
            problems.append(f"sdlc/evals/cases.json: case {c.get('id')!r} needs a task and either expect or none")
    return len(cases)


def check_badge_answers(problems):
    """.bestpractices.json proposes answers to bestpractices.dev: known values, and links that still lead somewhere."""
    answers = json.loads(read(".bestpractices.json"))
    here = "https://github.com/stijnmollemans/axl/blob/main/"
    for key, value in answers.items():
        name, _, kind = key.rpartition("_")
        if kind == "status":
            if value not in ("Met", "Unmet", "N/A"):
                problems.append(f".bestpractices.json: {key} is {value!r}, not Met, Unmet or N/A")
            if not answers.get(name + "_justification"):
                problems.append(f".bestpractices.json: {name} has no justification")
        elif kind != "justification":
            problems.append(f".bestpractices.json: {key} is neither a status nor a justification")
        for path in re.findall(re.escape(here) + r"([\w./-]*[\w/-])", value):
            if not os.path.exists(os.path.join(ROOT, path)):
                problems.append(f".bestpractices.json: {key} names {path}, which does not exist")
    return len(answers) // 2


SITE_WORDS = {  # words and phrases that make the page sound like a machine; the skill public-claims says why
    "en": ("seamless", "crucial", "pivotal", "robust", "effortless", "cutting-edge", "game-changer", "not only",
           "not just", "to be honest", "in plain words", "delve", "leverage"),
    "nl": ("naadloos", "naadloze", "cruciaal", "cruciale", "moeiteloos", "baanbrekend", "niet alleen", "niet zomaar",
           "eerlijk gezegd", "eerlijk over", "in gewone woorden"),
    "fr": ("crucial", "sans effort", "révolutionnaire", "non seulement", "en toute honnêteté", "en clair,"),
}


def site_text(page):
    """The running text of each language between the header and the footer: {"en": [...], ...}."""
    body = page[page.index('<header class="hero"'):page.index("<footer>")]
    out = {}
    for lang in SITE_WORDS:
        found = re.findall(rf'<(span|li|p|a)(?= )[^>]* lang="{lang}"[^>]*>(.*?)</\1>', body, re.S)
        out[lang] = [html.unescape(re.sub(r"<[^>]+>", "", text)) for _, text in found]
    return out


def check_site_text(problems, page=None):
    texts = site_text(read("site", "index.html") if page is None else page)
    numbers = {lang: len(t) for lang, t in texts.items()}
    if len(set(numbers.values())) != 1:
        problems.append(f"site/index.html: a language is behind, number of texts {numbers}")
    for lang, parts in texts.items():
        for text in parts:
            low = text.lower()
            for bad in SITE_WORDS[lang] + ("\u2014", ";"):
                if bad in low:
                    problems.append(f"site/index.html ({lang}): {bad!r} in {text.strip()[:70]!r}, see the skill public-claims")
    return sum(numbers.values())


GUIDE_LANGUAGES = {  # guides that are not in English, by file name
    "nl": ("beveiligingsmodi", "eerste-stappen", "geluid", "kantoor", "kassa", "klok", "oude-toestellen", "persoon",
           "pico-vorm", "waarom-volmandaat", "wagens", "zekerheid"),
    "fr": ("bureau", "caisse", "forme-pico", "modes-de-securite", "personne", "pointeuse", "pourquoi-volmandaat",
           "premiers-pas"),
}


def guide_files():
    """The README, the guides without a date in their name (those are reports) and the wiki source."""
    out = [("README.md",)]
    for folder in (("docs",), ("docs", "wiki")):
        out += [(*folder, name) for name in sorted(os.listdir(os.path.join(ROOT, *folder)))
                if name.endswith(".md") and not re.search(r"\d{4}-\d\d-\d\d", name)]
    return out


def guide_text(markdown):
    """The running text of a guide, a string per paragraph, without code, comments, tags and link targets."""
    lines, fenced, code = [], False, False
    for line in re.sub(r"<!--.*?-->", "", markdown, flags=re.S).splitlines():
        if line.lstrip().startswith("```"):
            fenced, line = not fenced, ""
        # four spaces start a block of code after an empty line, and go on with a list item after text
        code = line.startswith("    ") and (code or not lines or not lines[-1].strip())
        lines.append("" if fenced or code else line)
    text = re.sub(r"`[^`]*`", "`", "\n".join(lines))
    text = re.sub(r"\]\([^)]*\)|<[^>]+>", "", text)
    return [" ".join(html.unescape(part).split()) for part in re.split(r"\n\s*\n", text) if part.strip()]


def check_guides(problems, files=None):
    count = 0
    languages = {name: lang for lang, names in GUIDE_LANGUAGES.items() for name in names}
    for parts in guide_files() if files is None else files:
        lang = languages.get(parts[-1][:-len(".md")], "en")
        for text in guide_text(read(*parts)):
            count += 1
            for bad in SITE_WORDS[lang] + ("\u2014", ";"):
                at = text.lower().find(bad)
                if at >= 0:
                    problems.append(f"{'/'.join(parts)}: {bad!r} in {text[max(0, at - 40):at + 30]!r}, see the skill public-claims")
    return count


def main():
    problems, count = [], 0
    for check in (check_claude_md, check_skills_and_agents, check_hooks, check_intents, check_evals, check_badge_answers,
                  check_site_text, check_guides):
        try:
            count += check(problems)
        except (OSError, ValueError) as e:
            problems.append(f"{check.__name__}: {type(e).__name__}: {e}")
    for p in problems:
        print("sdlc:", p)
    if problems:
        return 1
    print(f"sdlc: ok ({count} checks)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
