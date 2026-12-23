#!/usr/bin/env python3
"""The text of the release "app", from the version.json of a build.

    python app/release_notes.py app/dist/version.json
"""
import json
import sys

REPO = "https://github.com/stijnmollemans/volmandaat"

TEXT = """The Volmandaat app with its installers, built by a [workflow]({repo}/actions/workflows/app.yml) from commit [`{short}`]({repo}/commit/{commit}) (version {version}, {day}).
This release is replaced whenever `main` changes, so the links below always give the newest build.

| System | File | How |
| --- | --- | --- |
| Windows 10 and 11 (x64; runs on ARM too) | [Volmandaat-Setup-x64.exe]({dl}/Volmandaat-Setup-x64.exe) | Run it. No administrator rights needed. |
| macOS on Apple silicon | [Volmandaat-macOS-arm64.dmg]({dl}/Volmandaat-macOS-arm64.dmg) | Open it, drag Volmandaat to Applications. |
| Debian, Ubuntu (x64) | [volmandaat-app_amd64.deb]({dl}/volmandaat-app_amd64.deb) | `sudo apt install ./volmandaat-app_amd64.deb` |
| Debian, Ubuntu (ARM64) | [volmandaat-app_arm64.deb]({dl}/volmandaat-app_arm64.deb) | `sudo apt install ./volmandaat-app_arm64.deb` |
| Other Linux | [x86_64]({dl}/Volmandaat-linux-x86_64.tar.gz), [aarch64]({dl}/Volmandaat-linux-aarch64.tar.gz) | Unpack, start `volmandaat/volmandaat-app`. |

Each one holds the app (a window: demo, message checker, primer) and the command `volmandaat`. No Python needed.

**Not signed with a paid certificate.** Windows shows "Windows protected your PC": choose *More info*, then *Run anyway*. macOS refuses the first start: open *System Settings*, *Privacy & Security*, and choose *Open Anyway*. Check a download first if you want certainty: compare it with `SHA256SUMS`, or run `gh attestation verify <file> --repo stijnmollemans/volmandaat`, which proves the file was built by this repository's workflow from the commit above. That proof is also a file here, `volmandaat-app.intoto.jsonl`: add `--bundle volmandaat-app.intoto.jsonl` to check against it.

Volmandaat is experimental. The audits are internal and AI-assisted; there is no independent external audit. Use at your own risk: see the [disclaimer]({repo}/blob/main/DISCLAIMER.md). More: [app/README.md]({repo}/blob/main/app/README.md).
"""


def main(argv):
    with open(argv[0], encoding="ascii") as f:
        info = json.load(f)
    print(TEXT.format(repo=REPO, dl=REPO + "/releases/download/app", commit=info["commit"],
                      short=info["commit"][:7], version=info.get("release", info["version"]), day=info["built"][:10]), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
