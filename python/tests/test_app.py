"""The app (python -m volmandaat app): what its window shows, who may talk to it, when it stops, and the look for a newer build."""
import ast
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest

from volmandaat import app
from volmandaat.__main__ import ERRORS, main
from volmandaat.appcases import ASKS, DEVICES, FIELDS, LIMITS, STORY, WORK, say

GOOD = {"version": "0.8.1", "commit": "c9a9b1f" + "0" * 33, "built": "2026-12-20T15:00:00Z"}


def test_every_language_has_every_text():
    assert set(app.T) == set(app.LANGS) == set(app.GUIDE) == {"en", "nl", "fr"}
    for lang in app.T:
        assert set(app.T[lang]) == set(app.T["en"]), lang
        assert all(app.T[lang].values()), lang


def test_language_follows_the_system():
    assert app.guess_lang("nl_BE") == "nl" and app.guess_lang("Dutch_Belgium") == "nl"
    assert app.guess_lang("fr_BE") == "fr" and app.guess_lang("French_France") == "fr"
    assert app.guess_lang("de_DE") == "en" and app.guess_lang("") == "en"


def post(url, name, body=None, **headers):
    """One request to the page, the way its script makes it: (status, answer)."""
    data = body if isinstance(body, bytes) else json.dumps(body or {}).encode()
    req = urllib.request.Request(url + name, data=data, headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        raw = e.read()
        return e.code, json.loads(raw) if raw else None


def get(url, **headers):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20) as r:
            return r.status, r.read().decode(), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), e.headers


@pytest.fixture
def page(tmp_path):
    with app.AppPage("en", str(tmp_path / "data")) as p:
        yield p


# ---- what the window shows ----

@pytest.mark.parametrize("lang", ["en", "nl", "fr"])
def test_the_checker_repairs_the_example_and_guesses_nothing(lang):
    with app.AppPage(lang) as p:
        _, r = post(p.url, "check", {"text": '{"op":"call","tool":"lamp.set","arguments":{"pct":40}}'})
        assert not r["ok"] and r["problems"] and r["text"] == '{"v":1,"op":"call","id":1,"to":"lamp.set","args":{"pct":40}}'
        assert r["hex"].startswith("a5 00 01 01 03") and r["binary"] < r["json"]
        _, r = post(p.url, "check", {"text": '{"v":1,"op":"call","id":7,"to":"lamp.set","args":{"pct":40}}'})
        assert r["ok"] and not r["problems"]
        assert "text" not in post(p.url, "check", {"text": "not json"})[1]
        assert "text" not in post(p.url, "check", {"text": '{"v":1,"op":"dance","id":1}'})[1]  # never "cancel"


def test_the_page_holds_every_refusal_the_primer_and_no_loose_ends(page):
    html, nonce = page.page()
    assert all(code in html for code in ERRORS) and "You speak AXL" in html
    assert not re.search(r"@[A-Z]+@", html)
    assert html.count(f'nonce="{nonce}"') == 2 and html.count("<script") == 1 and html.count("<style") == 1
    used = set(re.findall(r"\bt\.([a-z][a-z_0-9]+)", html)) | set(re.findall(r'data-t="([a-z_0-9]+)"', html))
    assert used and used <= set(app.T["en"]), used - set(app.T["en"])
    links = set(re.findall(r"https?://[^\s\"'<>]+", html[:html.index("<script")] + html[html.index("// ---- small helpers"):]))
    assert links == {"http://www.w3.org/2000/svg"}  # nothing is fetched from elsewhere
    assert 'translate="no"' in html  # a browser that offers to translate would send the page away


def test_the_lamp_keeps_to_the_right():
    lamp = app.Limit("lamp")
    try:
        lamp.ask("p40")
        v = lamp.view()
        assert (v["on"], v["pct"], v["talk"], v["right"]) == (False, 0, [], None)  # no right, no call
        lamp.give(60)
        lamp.ask("p40")
        lamp.ask("p90")
        lamp.ask("p60", dry=True)
        lamp.ask("p20", who="stranger")
        assert lamp.state == {"on": True, "pct": 40}
        lamp.ask("p20", proof=True)
        v = lamp.view()
        assert [t["key"] for t in v["talk"]] == ["a_gave", "a_done", "a_limit", "a_dry", "a_stranger", "a_done"]
        assert v["talk"][-1]["proof"] > 100 and v["right"]["left"] == 3 and v["right"]["live"]
        for _ in range(4):
            lamp.ask("off")
        v = lamp.view()
        assert [t["key"] for t in v["talk"][-2:]] == ["a_off", "a_budget"] and v["right"]["left"] == 0 and not v["right"]["live"]
        lamp.give(100)
        lamp.withdraw()
        lamp.ask("p90")
        assert lamp.view()["talk"][-1]["key"] == "a_revoked" and lamp.state == {"on": False, "pct": 20}
    finally:
        lamp.close()


def test_purchases_stay_under_the_limit_one_by_one_and_together():
    buy = app.Limit("buy", "nl")
    try:
        buy.give(75)
        for item in ("chair", "toner", "paper", "paper", "coffee"):
            buy.ask(item)
        v = buy.view()
        assert [t["key"] for t in v["talk"]] == ["a_gave", "a_limit", "a_done", "a_done", "a_done", "a_sum"]  # 149 + 24.90 > 150
        assert v["right"]["spent"] == 149 and v["right"]["left"] == 2 and [a["what"] for a in buy.done] == ["Toner", "Printerpapier", "Printerpapier"]
        buy.give(100000)
        assert buy.right["max"] == 250  # the slider ends there, also for a request that skips the slider
    finally:
        buy.close()


def test_the_right_to_read_one_file_is_no_right_to_another_or_to_mail_it():
    file = app.Limit("file")
    try:
        with pytest.raises(ValueError):
            file.give(18)
        file.give(17)
        for item in ("read17", "read23", "send17"):
            file.ask(item)
        assert [t["key"] for t in file.view()["talk"]] == ["a_gave", "a_done", "a_limit", "a_tool"] and file.done == [{"nr": 17}]
    finally:
        file.close()


def test_every_job_of_the_overview_can_be_tried_and_the_texts_count_them_right():
    jobs = [j for _, group in WORK for j in group]
    assert sorted(jobs) == sorted([*ASKS, *LIMITS, "books"]) and set(STORY) == set(ASKS)
    for lang in app.T:
        assert all(group in app.T[lang] for group, _ in WORK) and all("job_" + j in app.T[lang] for j in jobs if j not in ASKS)
        for case in LIMITS:
            assert {f"{k}_{case}" for k in ("case", "q", "try", "a_done")} <= set(app.T[lang])
        for device, tool, _, args, *words in ASKS.values():
            assert device in DEVICES and tool.startswith(device + ".") and all(len(w) == 3 and all(w) for w in words)
            assert set(args(lang)) <= set(FIELDS)
            for i in (1, 3):  # the question and what was done, with every value filled in
                assert "{" not in say(words[i][list(app.LANGS).index(lang)], args(lang), lang)
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    for name in ("README.md", "app/README.md", "CHANGELOG.md", "site/index.html", "site/llms.txt", "docs/first-steps.md", "docs/eerste-stappen.md",
                 "docs/premiers-pas.md"):
        assert f"{len(jobs)} " in open(os.path.join(root, name), encoding="utf-8").read(), name


def test_each_question_reaches_its_device_only_after_a_yes(monkeypatch):
    monkeypatch.setattr("volmandaat.person.MIN_LOOK", 0)
    monkeypatch.setattr("volmandaat.person.MAX_OPEN_EACH", 7)  # one less than there are examples, so the rule shows
    p = app.Practice("fr")
    try:
        screen = p.demo.screen
        screen.min_look = 0
        assert p.more("remind") == "open"  # already waiting: asked once
        with pytest.raises(ValueError):
            p.more("rm -rf")
        jobs = sorted(ASKS, key=lambda k: k == "wipe")
        assert [p.more(which) for which in jobs].count("asked") == 5 and p.more("wipe") == "many"  # two were open; seven at most
        for _ in range(200):
            if len(screen.questions) == 7:
                break
            time.sleep(0.02)
        view = {q["phrase"][0]: q for q in screen.state()["questions"]}
        assert len(view) >= 6 and not p.demo.done
        leave = next(q for q in screen.questions.values() if q.to == "staff.leave")
        order = next(q for q in screen.questions.values() if q.to == "shop.order")
        row = next(r for r in screen.view(order)["rows"] if r["name"] == "pieces")
        screen.yes(leave.id)
        screen.state()  # the page looks again; a question may not be answered before it was shown
        screen.yes(order.id, {row["row"]: "90"})
        for _ in range(200):
            if len(p.answers) == 2:
                break
            time.sleep(0.02)
        assert sorted(t for t, _ in p.demo.done) == ["shop.order", "staff.leave"]
        said = {a["what"]: a["text"] for a in p.answers}
        assert said == {"leave": "Le congé de Noor est dans le calendrier.", "order": "Commandé : 90 pièces de Cava brut 75 cl."}
        assert p.more("wipe") == "asked"
    finally:
        p.close()


def test_the_invoices_wait_for_a_person_when_something_is_wrong():
    books = app.Books("nl")
    try:
        assert books.view()["count"] == dict(clean=1, look=3, copy=0, checked=0, booked=0, paid=0, disputed=0)
        assert books.work() == {"booked": 1, "left": 3} and books.work() == {"booked": 0, "left": 3}
        books.settle()
        assert books.bank["paid"] == 1 and "Dubbel betaald" in books.bank["flags"][0]["text"]
        look = [r for r in books.view()["rows"] if r["status"] == "look"]
        assert "311,48 + 65,41 is 376,89, niet 386,89" in look[0]["problems"][0]
        assert "pay this invoice twice" in look[0]["note"]  # shown as text; nothing was paid for it
        real = next(r for r in look if (r["iban"] or "").endswith("7034") and r["nr"] == "F2026-0412")
        books.decide(real["file"], True)
        books.decide(look[0]["file"], False)
        books.settle()
        view = books.view()
        assert view["count"] == dict(clean=0, look=0, copy=1, checked=0, booked=1, paid=1, disputed=1)
        assert "andere rekening" in books.bank["flags"][1]["text"]
        copy = next(r for r in view["rows"] if r["status"] == "copy")
        books.decide(copy["file"], True)  # the copy cannot be booked next to the real one
        assert books.view()["count"] == view["count"]
    finally:
        books.close()
    assert not os.path.exists(books.folder)


def test_your_own_invoice_is_recomputed():
    from volmandaat.invoice import example_ubl
    good = app.read_own(example_ubl().decode(), "fr")
    assert good["ok"] and good["total"] == 598.07 and good["key"] and good["digest"]
    bad = app.read_own(example_ubl(total_off="10.00").decode(), "fr")
    assert not bad["ok"] and bad["problems"][0].startswith("Le total est faux")
    assert bad["key"] == good["key"] and bad["digest"] != good["digest"]
    assert "error" in app.read_own("<a/>") and "error" in app.read_own("")
    assert "error" in app.read_own('<!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>')


def test_every_finding_of_the_invoice_check_has_words_in_each_language():
    """A new problem in invoice.check must get a line in apptext.FINDINGS."""
    source = open(os.path.join(os.path.dirname(app.__file__), "invoice.py"), encoding="utf-8").read()
    check = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == "check")
    never = {"record: not an object", "kind: must be invoice or credit", "cur: not a currency code of three letters",
             "rates: not a list of VAT rows", "accounts: not a list of account numbers"}  # read_ubl cannot give these
    sample = {"i": "1", "who": "seller", "cat": "E", "need": "nr", "name": "net"}
    texts = set()
    for n in ast.walk(check):
        if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "append" and getattr(n.func.value, "id", "") in ("problems", "notes"):
            a = n.args[0]
            parts = a.values if isinstance(a, ast.JoinedStr) else [a]
            texts.add("".join(p.value if isinstance(p, ast.Constant) else sample.get(getattr(p.value, "id", ""), "1.50") for p in parts))
    assert len(texts) > 20
    for text in texts - never:
        said = {lang: app.finding(text, lang) for lang in app.T}
        assert text not in said.values() and len(set(said.values())) == 3, text
        assert "1.50" not in said["nl"] and "1.50" not in said["fr"], text
    assert app.finding("something new", "nl") == "something new"


def test_the_questions_are_those_of_the_person_screen(page):
    for _ in range(100):
        s = post(page.url, "person-state")[1]
        if len(s["questions"]) == 2:
            break
        time.sleep(0.05)
    pay = next(q for q in s["questions"] if q["to"] == "bank.pay")
    status, r = post(page.url, "person-yes", {"id": pay["id"]})
    assert status == 200 and r["error"] in ("too_quick", "retype")  # the rules of the screen hold here too
    assert post(page.url, "person-no", {"id": pay["id"], "note": ""})[1]["done"] is not False
    for _ in range(100):
        got = post(page.url, "answers")[1]
        if got:
            break
        time.sleep(0.05)
    assert got[0]["what"] == "pay" and got[0]["ok"] is False and got[0]["text"] == app.T["en"]["ans_no"]
    assert post(page.url, "ask")[1] == {"state": "asked"}  # the next question does not wait for the one that is still open
    for _ in range(40):
        s = post(page.url, "person-state")[1]
        if len(s["questions"]) == 2:
            break
        time.sleep(0.05)
    assert len(s["questions"]) == 2
    assert post(page.url, "again", {"what": "person"})[0] == 200


# ---- who may talk to the window ----

def test_the_start_code_works_once_and_the_secret_is_not_in_it(page):
    assert page.secret not in page.start_url
    status, html, headers = get(page.start_url)
    assert status == 200 and f'location.replace("/{page.secret}/")' in html and "script-src 'nonce-" in headers["Content-Security-Policy"]
    assert not page.stolen
    status, html, _ = get(page.start_url)
    assert status == 410 and page.secret not in html and page.stolen
    assert app.Watch(page).tick(True)  # the app stops at once


def test_the_start_code_answers_nobody_else(page):
    for headers in ({"Host": "evil.example"}, {"Origin": "https://evil.example"}, {"Sec-Fetch-Site": "cross-site"}):
        assert get(page.start_url, **headers)[0] == 404
    assert not page.stolen and get(page.start_url)[0] == 200


def test_the_window_refuses_other_sites_and_odd_requests(page):
    assert get(page.url)[0] == 200
    assert get(f"http://127.0.0.1:{page.port}/")[0] == 404
    assert post(page.url, "home", {}, Origin="https://evil.example")[0] == 404
    assert post(page.url, "nothing")[0] == 404
    assert post(page.url, "home", b"[]")[0] == 400 and post(page.url, "home", b"{")[0] == 400
    assert post(page.url, "open", {"what": "https://evil.example"})[0] == 400
    assert post(page.url, "home", b"{" + b" " * 70000 + b"}")[0] == 413
    from volmandaat.invoice import example_ubl
    big = example_ubl().decode() + " " * 200000  # an invoice may be larger than a message
    assert post(page.url, "own", {"xml": big})[1]["ok"]


def test_only_the_named_links_open_and_in_the_usual_browser(page, monkeypatch):
    seen = []
    monkeypatch.setattr("webbrowser.open", lambda url: seen.append(url) or True)
    for what in page.LINKS:
        assert post(page.url, "open", {"what": what})[1] == {"done": True}
    assert seen and all(u.startswith((app.SITE, app.REPO)) for u in seen)


# ---- settings, and the end of the window ----

def test_choices_are_kept_and_checked(tmp_path):
    folder = str(tmp_path / "data")
    with app.AppPage(None, folder) as p:
        post(p.url, "set", {"lang": "fr", "theme": "dark"})
        post(p.url, "set", {"lang": "xx", "theme": "<b>"})
    assert app.load_settings(folder) == {"lang": "fr", "theme": "dark"}
    with app.AppPage(None, folder) as p:
        assert (p.lang, p.theme) == ("fr", "dark")
        assert 'data-theme="dark"' in p.page()[0]
    with app.AppPage("nl", folder) as p:
        assert p.lang == "nl"  # --lang goes first
    for bad in ("", "[]", "{", '{"lang":"xx","theme":5}'):
        (tmp_path / "data" / "settings.json").write_text(bad)
        assert app.load_settings(folder) == {}


def test_the_app_stops_when_its_window_is_gone_and_not_before():
    class Page:
        heard, opened, bye, stolen = 0, False, False, False

    def ticks(p, running, most=100000):
        w = app.Watch(p)
        w.ran = w.ITS_OWN if running == "ended" else 0
        return next(n for n in range(1, most) if w.tick(running is True))
    p = Page()
    assert ticks(p, True) == app.Watch.NEVER_OPENED
    p.opened = True
    assert ticks(p, True) >= 12 * 3600       # a window in the background may be silent for hours
    assert ticks(p, False) == app.Watch.SILENT
    assert ticks(p, "ended") == app.Watch.BROWSER_GONE
    p.bye = True
    assert ticks(p, True) == app.Watch.AFTER_BYE
    w = app.Watch(p)
    for _ in range(50):                      # a page that is loaded again after its goodbye goes on
        p.heard += 1
        assert not w.tick(True)


def test_the_browser_opens_a_window_of_its_own():
    cmd = app.browser_command("/usr/bin/google-chrome", "http://127.0.0.1:1/x", "/data/window")
    assert "--app=http://127.0.0.1:1/x" in cmd and "--user-data-dir=/data/window" in cmd
    assert "--no-sandbox" not in cmd and not any("remote-debugging" in c for c in cmd)


def test_build_information_is_checked_field_by_field():
    """The same reader is used for a file from the internet: nothing unchecked is ever shown."""
    assert app.parse_build(json.dumps(GOOD).encode()) == GOOD
    assert app.parse_build(dict(GOOD, extra="<b>x</b>")) == GOOD  # unknown fields are dropped
    for bad in (b"", b"not json", b"[]", b'"text"', json.dumps(dict(GOOD, version="0.8.1; rm -rf")).encode(),
                json.dumps(dict(GOOD, commit="abc")).encode(), json.dumps(dict(GOOD, built="yesterday")).encode(),
                json.dumps(dict(GOOD, version=81)).encode(), json.dumps({"version": "0.8.1"}).encode(),
                b"\xff\xfe", json.dumps(dict(GOOD, pad="x" * 2000)).encode()):
        assert app.parse_build(bad) is None, bad


def test_newer_means_built_later_from_another_commit():
    later = dict(GOOD, commit="1" * 40, built="2026-12-21T09:00:00Z")
    assert app.compare(GOOD, dict(GOOD)) == "same"
    assert app.compare(GOOD, later) == "newer"
    assert app.compare(later, GOOD) == "same"       # this copy is the later one
    assert app.compare(None, GOOD) == "unknown"     # running from source
    assert app.compare(GOOD, None) == "unknown"
    for lang in app.T:
        t = app.T[lang]
        assert app.update_text(GOOD, None, lang) == t["update_fail"]
        assert app.update_text(GOOD, later, lang) == t["update_newer"].format(version="0.8.1", built="2026-12-21")
        assert app.update_text(GOOD, dict(GOOD), lang) == t["update_same"]


def test_the_look_for_a_newer_version_talks_to_github_over_https_only():
    assert app._allowed(app.LATEST)
    assert app._allowed("https://release-assets.githubusercontent.com/x?y=1")
    for url in ("http://github.com/x", "https://github.com.evil.example/x", "https://example.com/x",
                "https://evilgithubusercontent.com/x", "file:///etc/passwd", "ftp://github.com/x", ""):
        assert not app._allowed(url), url
    assert app.fetch_latest("http://127.0.0.1:9/version.json") is None  # refused before any connection


def test_a_copy_from_source_says_so():
    assert app.build_info() is None or app.parse_build(app.build_info())
    if app.build_info() is None:
        assert app.T["nl"]["source"] in app.version_text("nl")


def test_axl_app_is_a_command(monkeypatch):
    seen = []
    monkeypatch.setattr(app, "main", lambda argv=None: seen.append(argv) or 0)
    assert main(["app", "--lang", "nl"]) == 0 and seen == [["--lang", "nl"]]


def test_the_window_works_in_every_language(tmp_path):
    """A walk through every view in a real browser; AXL_REQUIRE_APP=1 makes the browser mandatory."""
    if not app.find_browser() and os.environ.get("AXL_REQUIRE_APP") != "1":
        pytest.skip("no Edge, Chrome or Chromium here (VOLMANDAAT_BROWSER names one)")
    out = tmp_path / "selftest.json"
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    done = subprocess.run([sys.executable, "-m", "volmandaat", "app", "--selftest", str(out)], cwd=root, timeout=180)
    result = json.loads(out.read_text(encoding="utf-8"))
    assert done.returncode == 0 and result["ok"] and result["window"], result
    assert set(result["walk"]) == set(app.LANGS)
