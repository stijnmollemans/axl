"""The app (python -m axl app): what its tabs show, the build it reports, and the look for a newer one."""
import json
import os
import subprocess
import sys

import pytest

from axl import app
from axl.__main__ import ERRORS, main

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


@pytest.mark.parametrize("lang", ["en", "nl", "fr"])
def test_the_checker_repairs_the_example_and_guesses_nothing(lang):
    text = app.check_text(app.EXAMPLE, lang)
    t = app.T[lang]
    assert t["invalid"] in text and t["fixed"] in text
    assert '{"v":1,"op":"call","id":1,"to":"lamp.set","args":{"pct":40}}' in text
    assert "a5 00 01 01 03" in text  # the binary form, as hex
    good = app.check_text('{"v":1,"op":"call","id":7,"to":"lamp.set","args":{"pct":40}}', lang)
    assert t["valid"] in good and t["fixed"] not in good
    assert t["invalid"] in app.check_text("not json", lang)
    assert t["fixed"] not in app.check_text('{"v":1,"op":"dance","id":1}', lang)  # never "cancel"


def test_every_refusal_is_listed():
    for lang in app.T:
        text = app.errors_text(lang)
        assert all(code in text and e["do"] in text for code, e in ERRORS.items())


@pytest.mark.parametrize("lang", ["en", "nl", "fr"])
def test_the_demo_runs_inside_the_app(lang):
    lines = []
    closing, ok = app.run_demo(lang, lines.append)
    assert ok and closing == app.T[lang]["demo_ok"].format(n=8)
    assert "lamp.set" in "".join(lines)


def test_a_demo_that_fails_says_so_instead_of_closing_the_window(monkeypatch):
    from axl import demo
    monkeypatch.setattr(demo, "run", lambda lang, out=None: [("on", True), ("refused", False)])
    assert app.run_demo("en", lambda s: None) == (app.T["en"]["demo_bad"].format(names="refused"), False)

    def broken(lang, out=None):
        raise OSError("no socket")
    monkeypatch.setattr(demo, "run", broken)
    closing, ok = app.run_demo("nl", lambda s: None)
    assert not ok and "OSError: no socket" in closing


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


def test_the_window_opens_in_every_language(tmp_path):
    """Runs where there is a screen (Windows, macOS, Linux with a display); AXL_REQUIRE_APP=1 makes it mandatory."""
    required = os.environ.get("AXL_REQUIRE_APP") == "1"
    try:
        import tkinter
        tkinter.Tk().destroy()
    except Exception as e:  # no tkinter in this Python, or no screen
        if required:
            raise
        pytest.skip(f"no window possible here: {e}")
    out = tmp_path / "selftest.json"
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    done = subprocess.run([sys.executable, "-m", "axl", "app", "--selftest", str(out)], cwd=root, timeout=120)
    result = json.loads(out.read_text(encoding="utf-8"))
    assert done.returncode == 0 and result["ok"], result
    assert result["demo"] == app.T["en"]["demo_ok"].format(n=8)
