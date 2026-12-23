#!/usr/bin/env python3
"""Build the Volmandaat app and its installer for the system this runs on.

    pip install --require-hashes -r .github/requirements/app.txt
    python app/build.py                 -> files in app/dist, listed with their SHA-256

    Windows   Volmandaat-Setup-x64.exe         needs Inno Setup 6 (ISCC.exe)
    macOS     Volmandaat-macOS-<arch>.dmg      needs sips, iconutil, hdiutil (part of macOS)
    Linux     volmandaat-app_<arch>.deb        needs dpkg-deb
              Volmandaat-linux-<arch>.tar.gz

The version comes from python/volmandaat/__init__.py and nowhere else. The commit and its time are
written into the app (volmandaat/_build.json), so a copy can say which build it is.
"""
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WORK = os.path.join(HERE, "build")
DIST = os.path.join(HERE, "dist")
BUILD_JSON = os.path.join(ROOT, "python", "volmandaat", "_build.json")


def run(*cmd, **kw):
    print("+", " ".join(cmd), flush=True)
    return subprocess.run(cmd, check=True, **kw)


def git(*args):
    return subprocess.run(("git", "-C", ROOT) + args, check=True, capture_output=True, text=True).stdout.strip()


def version():
    """("1.0.0", "1.0.0rc1"): the three numbers, and the version as it is written. Installers and
    the copies that look for a newer version know three numbers only; a release candidate and its
    release differ in the time of their build."""
    with open(os.path.join(ROOT, "python", "volmandaat", "__init__.py"), encoding="utf-8") as f:
        full = re.search(r'^__version__ = "(\d+\.\d+\.\d+(?:rc\d+)?)"', f.read(), re.M).group(1)
    return full.split("rc")[0], full


def build_info():
    """Version, commit and the commit's time in UTC. The time of the commit, not of the build:
    building the same commit twice gives the same answer."""
    commit = git("rev-parse", "HEAD")
    when = datetime.fromtimestamp(int(git("show", "-s", "--format=%ct", "HEAD")), timezone.utc)
    numbers, full = version()
    return {"version": numbers, "release": full, "commit": commit, "built": when.strftime("%Y-%m-%dT%H:%M:%SZ")}


def collect_licenses(folder):
    """Volmandaat's own licence and credit, and the licence texts of what gets packed with it."""
    os.makedirs(folder)
    for name in ("LICENSE", "LICENSE-SPEC.md", "NOTICE", "DISCLAIMER.md"):
        shutil.copy(os.path.join(ROOT, name), folder)
    shutil.copy(os.path.join(HERE, "THIRD-PARTY.md"), folder)
    found = []
    for base in {sys.base_prefix, os.path.join(sys.base_prefix, "lib", f"python{sys.version_info[0]}.{sys.version_info[1]}")}:
        path = os.path.join(base, "LICENSE.txt")
        if os.path.isfile(path) and "python" not in found:
            shutil.copy(path, os.path.join(folder, "python-LICENSE.txt"))
            found.append("python")
    from importlib import metadata
    for package in ("cryptography", "cffi", "pycparser", "pyinstaller"):
        try:
            files = metadata.files(package) or []
        except metadata.PackageNotFoundError:
            continue
        for f in files:
            parts = str(f).replace("\\", "/").split("/")
            if ".dist-info" in parts[0] and re.search(r"licen[sc]e|copying", parts[-1], re.I):
                shutil.copy(str(f.locate()), os.path.join(folder, f"{package}-{parts[-1]}"))
                found.append(package)
    print("licence texts packed for:", ", ".join(sorted(set(found))) or "none (see THIRD-PARTY.md)")


def mac_icon(folder):
    """An .icns made from app/volmandaat.png with the tools of macOS itself."""
    iconset = os.path.join(folder, "volmandaat.iconset")
    os.makedirs(iconset)
    for size, name in ((16, "16x16"), (32, "16x16@2x"), (32, "32x32"), (64, "32x32@2x"),
                       (128, "128x128"), (256, "128x128@2x"), (256, "256x256")):
        run("sips", "-z", str(size), str(size), os.path.join(HERE, "volmandaat.png"),
            "--out", os.path.join(iconset, f"icon_{name}.png"), stdout=subprocess.DEVNULL)
    out = os.path.join(folder, "volmandaat.icns")
    run("iconutil", "-c", "icns", iconset, "-o", out)
    return out


def freeze(info):
    """Run PyInstaller. Returns the folder with the two programs (on macOS: the .app)."""
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK)
    licenses = os.path.join(WORK, "licenses")
    collect_licenses(licenses)
    env = dict(os.environ, VOLMANDAAT_VERSION=info["version"], VOLMANDAAT_LICENSES=licenses,
               PYTHONPATH=os.path.join(ROOT, "python"))
    if sys.platform == "darwin":
        env["VOLMANDAAT_ICNS"] = mac_icon(WORK)
    with open(BUILD_JSON, "w", encoding="ascii") as f:
        json.dump(info, f)
    try:
        run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
            "--distpath", os.path.join(WORK, "out"), "--workpath", os.path.join(WORK, "work"),
            os.path.join(HERE, "volmandaat.spec"), env=env)
    finally:
        os.remove(BUILD_JSON)  # it belongs to the build, not to the source tree
    return os.path.join(WORK, "out", "Volmandaat.app" if sys.platform == "darwin" else "volmandaat")


def windows(folder, info):
    iscc = shutil.which("ISCC") or shutil.which("iscc")
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        candidate = os.path.join(base or "", "Inno Setup 6", "ISCC.exe")
        if not iscc and os.path.isfile(candidate):
            iscc = candidate
    if not iscc:
        sys.exit("Inno Setup 6 (ISCC.exe) was not found: https://jrsoftware.org/isinfo.php")
    run(iscc, "/Qp", f"/DAppVersion={info['version']}", f"/DSourceDir={folder}", f"/DRootDir={ROOT}",
        f"/O{DIST}", "/FVolmandaat-Setup-x64", os.path.join(HERE, "windows", "volmandaat.iss"))


def macos(app, info):
    arch = "arm64" if platform.machine() == "arm64" else "x86_64"
    stage = os.path.join(WORK, "dmg")
    os.makedirs(stage)
    run("cp", "-R", app, stage)  # cp keeps the links and the signature of the app as they are
    os.symlink("/Applications", os.path.join(stage, "Applications"))
    out = os.path.join(DIST, f"Volmandaat-macOS-{arch}.dmg")
    for attempt in range(3):  # the disk tool is now and then busy on a build machine
        done = subprocess.run(("hdiutil", "create", "-volname", "Volmandaat", "-srcfolder", stage, "-ov",
                               "-format", "UDZO", out))
        if done.returncode == 0:
            return
    sys.exit("hdiutil could not make the disk image")


def linux(folder, info):
    machine = platform.machine()
    deb_arch = {"x86_64": "amd64", "aarch64": "arm64"}.get(machine, machine)
    with tarfile.open(os.path.join(DIST, f"Volmandaat-linux-{machine}.tar.gz"), "w:gz") as tar:
        tar.add(folder, arcname="volmandaat")
    if not shutil.which("dpkg-deb"):
        print("dpkg-deb not found: no .deb made")
        return
    pkg = os.path.join(WORK, "deb")
    shutil.copytree(folder, os.path.join(pkg, "opt", "volmandaat"), symlinks=True)
    for path in ("usr/bin", "usr/share/applications", "usr/share/icons/hicolor/256x256/apps",
                 "usr/share/doc/volmandaat-app", "DEBIAN"):
        os.makedirs(os.path.join(pkg, path))
    os.symlink("/opt/volmandaat/volmandaat", os.path.join(pkg, "usr", "bin", "volmandaat"))
    os.symlink("/opt/volmandaat/volmandaat-app", os.path.join(pkg, "usr", "bin", "volmandaat-app"))
    shutil.copy(os.path.join(HERE, "linux", "volmandaat.desktop"), os.path.join(pkg, "usr", "share", "applications"))
    shutil.copy(os.path.join(HERE, "volmandaat.png"), os.path.join(pkg, "usr", "share", "icons", "hicolor", "256x256", "apps"))
    with open(os.path.join(pkg, "usr", "share", "doc", "volmandaat-app", "copyright"), "w", encoding="utf-8") as f:
        f.write("Volmandaat, Copyright 2026 Stijn Mollemans, Apache License 2.0.\n"
                "The full texts, the credit (NOTICE) and the licences of what is packed with it:\n"
                "/opt/volmandaat/_internal/licenses\n")
    size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(pkg) for f in fs
               if not os.path.islink(os.path.join(d, f))) // 1024
    # a later build of the same version must count as newer: the time of the commit follows the version
    stamp = re.sub(r"\D", "", info["built"])[:12]
    libc = platform.libc_ver()[1] or "2.35"
    with open(os.path.join(pkg, "DEBIAN", "control"), "w", encoding="utf-8") as f:
        f.write(f"""Package: volmandaat-app
Version: {info['version']}+{stamp}
Architecture: {deb_arch}
Maintainer: Stijn Mollemans <338342708+stijnmollemans@users.noreply.github.com>
Installed-Size: {size}
Depends: libc6 (>= {libc})
Replaces: axl-app
Conflicts: axl-app
Section: utils
Priority: optional
Homepage: https://stijnmollemans.github.io/volmandaat/
Description: Volmandaat, a language between AI assistants and devices (app and command)
 The app shows Volmandaat at work on this machine, checks a message and holds the
 primer for an assistant. The command `volmandaat` does the same in a terminal.
 Experimental; internal AI-assisted audits only.
""")
    run("dpkg-deb", "--build", "--root-owner-group", pkg, os.path.join(DIST, f"volmandaat-app_{deb_arch}.deb"))


def main():
    info = build_info()
    print("building", json.dumps(info))
    shutil.rmtree(DIST, ignore_errors=True)
    os.makedirs(DIST)
    folder = freeze(info)
    {"win32": windows, "darwin": macos}.get(sys.platform, linux)(folder, info)
    with open(os.path.join(DIST, "version.json"), "w", encoding="ascii") as f:
        json.dump(info, f)
    for name in sorted(os.listdir(DIST)):
        path = os.path.join(DIST, name)
        with open(path, "rb") as f:
            digest = hashlib.sha256(f.read()).hexdigest()
        print(f"{digest}  {name}  ({os.path.getsize(path) / 1e6:.1f} MB)")
    print("the unpacked app:", folder)


if __name__ == "__main__":
    main()
