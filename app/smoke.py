#!/usr/bin/env python3
"""Run an unpacked or installed copy of the app the way a user would, and fail loudly.

    python app/smoke.py <folder that holds volmandaat and volmandaat-app> [version.json of the build]

Checks the command (version, demo, check, primer) and the window (its self-test walks through
every view in three languages, in a browser without a screen). The window needs Edge, Chrome or
Chromium; VOLMANDAAT_WINDOW=optional accepts a machine that has none. Run from the repository: the answers are compared
with the source. With a version.json it also checks that the copy says it is that build.
"""
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main(argv):
    folder = os.path.abspath(argv[0])
    suffix = ".exe" if sys.platform == "win32" else ""
    cli, gui = (os.path.join(folder, name + suffix) for name in ("volmandaat", "volmandaat-app"))
    with open(os.path.join(ROOT, "python", "volmandaat", "__init__.py"), encoding="utf-8") as f:
        version = re.search(r'^__version__ = "([^"]+)"', f.read(), re.M).group(1)
    with open(os.path.join(ROOT, "python", "volmandaat", "primer.txt"), encoding="utf-8") as f:
        primer = f.read()
    expected = None
    if len(argv) > 1:
        with open(argv[1], encoding="ascii") as f:
            expected = {k: v for k, v in json.load(f).items() if k != "release"}  # that is for the release notes
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    for name in ("PYTHONPATH", "PYTHONHOME"):  # the copy must run on what it carries
        env.pop(name, None)

    with tempfile.TemporaryDirectory() as away:  # not in the source folder
        def run_volmandaat(*args, code=0):
            done = subprocess.run((cli,) + args, cwd=away, env=env, capture_output=True, timeout=180)
            out = done.stdout.decode("utf-8", "replace").replace("\r\n", "\n")
            assert done.returncode == code, (args, done.returncode, out, done.stderr.decode("utf-8", "replace"))
            return out

        assert run_volmandaat("version").strip() == f"volmandaat {version}"
        assert "Wat u zag" in run_volmandaat("demo", "--lang", "nl")
        assert "valid Volmandaat" in run_volmandaat("check", '{"v":1,"op":"call","id":7,"to":"lamp.set","args":{"pct":40}}')
        assert "repaired" in run_volmandaat("check", '{"op":"call","tool":"lamp.set","arguments":{"pct":40}}', code=1)
        assert run_volmandaat("primer") == primer
        assert "keygen" in run_volmandaat("bridge", "--help")
        print("command: ok")

        result_file = os.path.join(away, "selftest.json")
        done = subprocess.run([gui, "--selftest", result_file], cwd=away, env=env, timeout=300)
        with open(result_file, encoding="utf-8") as f:
            result = json.load(f)
        print(json.dumps(result, indent=1))
        assert done.returncode == 0 and result["ok"], "the window's self-test failed"
        assert result["version"] == version
        if expected:
            assert result["build"] == expected, ("this copy is another build", result["build"], expected)
        if not result["window"]:
            assert os.environ.get("VOLMANDAAT_WINDOW") == "optional", "no browser on this machine to show the window"
        print("window: ok" if result["window"] else "window: not shown, this machine has no browser for it")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
