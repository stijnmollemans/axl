# The Volmandaat app and its installers

For people who do not want to install Python or open a terminal. Download:
https://stijnmollemans.github.io/axl/#download

| System | File | Install |
| --- | --- | --- |
| Windows 10 and 11 (x64; runs on ARM too) | `Volmandaat-Setup-x64.exe` | run it; no administrator rights needed |
| macOS on Apple silicon | `Volmandaat-macOS-arm64.dmg` | open it, drag Volmandaat to Applications |
| Debian, Ubuntu (x64, ARM64) | `volmandaat-app_amd64.deb`, `volmandaat-app_arm64.deb` | `sudo apt install ./volmandaat-app_amd64.deb` |
| Other Linux (x86_64, aarch64) | `Volmandaat-linux-<arch>.tar.gz` | unpack, start `volmandaat/volmandaat-app` |

## What you get

- **The app**, a window in English, Dutch or French, light or dark. You try 13 jobs
  from daily work: questions you answer with yes or no (a reminder, a payment, a
  contract), an inbox of invoices, and things the assistant may do alone up to your limit (small
  purchases, refunds, one customer file, a lamp). It checks a message, recomputes your own e-invoices (Peppol, UBL), and holds the
  primer to paste into an assistant.
- **My office**: your own client files. Drop e-invoices and bank statements (CODA) into them, let your
  assistant propose bookings and payments, and approve them as one list, here or on your telephone ([guide](../docs/own-office.md)).
- **The command `volmandaat`** for a terminal, the same one `pip install` gives: `volmandaat demo`,
  `volmandaat check`, `volmandaat bridge` and the rest ([quickstart](../docs/quickstart.md)).

The devices, the invoices and the bank in the examples are stand-ins. In "My office" one button connects the Claude app. Connecting an assistant to
another program or device still goes through the bridge and takes some technical knowledge ([first steps](../docs/first-steps.md)).

Not packed: the sound binding (it needs the ggwave library) and pyserial for a car adapter on a
serial port. For those, use the Python package.

## The window

The app shows its window with a browser that is already on your computer: Edge (part of Windows),
Chrome or Chromium, without an address bar and with a profile of its own. Without one of those it
opens a tab in the browser you normally use. The page exists on your computer only, behind an
address that is new at every start ([SPEC §7.1](../SPEC.md)). Volmandaat stops when you close the window.

Your choice of language and colours, the client files of "My office" and that browser profile are kept in `%LOCALAPPDATA%\Volmandaat`,
`~/Library/Application Support/Volmandaat` or `~/.local/share/volmandaat`.

## What to expect at the first start

The files are not signed with a paid certificate, so the system warns:

- **Windows** shows "Windows protected your PC". Choose *More info*, then *Run anyway*. A
  company computer may be set to refuse this.
- **macOS** refuses the first start. Open *System Settings*, *Privacy & Security*, scroll down
  and choose *Open Anyway*.

To be sure a file is the one this repository built, compare it with `SHA256SUMS` on the
[release page](https://github.com/stijnmollemans/axl/releases/tag/app), or run
`gh attestation verify Volmandaat-Setup-x64.exe --repo stijnmollemans/axl`. The proof itself is a file
of the release too, `volmandaat-app.intoto.jsonl` (build provenance, signed through Sigstore with the
identity of the workflow run): add `--bundle volmandaat-app.intoto.jsonl` to check against that file.

Volmandaat contacts the internet in two cases. When you press "Look for a newer version" under *Settings*, it
reads one small file from GitHub and shows what it says. It never downloads or starts anything by itself. When you
link a telephone in "My office", the proposals that wait go sealed through ntfy.sh to that telephone
([how](../docs/own-office.md)). Without a linked telephone, the examples and your own invoices stay on your machine (127.0.0.1).
The browser that shows the window is its maker's program and may look for its own updates.

## Removing it

- Windows: *Settings*, *Apps*, Volmandaat, *Uninstall*. The files, the shortcuts, the PATH entry
  and the settings go.
- macOS: drag Volmandaat from Applications to the bin; the settings are in the folder named above.
- Debian, Ubuntu: `sudo apt remove volmandaat-app`.

## How it is built

[`.github/workflows/app.yml`](../.github/workflows/app.yml) runs on every change of
`python/volmandaat` or of this folder. It builds each installer, installs it on a clean machine the way
a user would, runs the command and walks through every view of the window in three languages,
removes it again, and only then, on
`main`, replaces the files of the release `app`. So the download links always give the newest
build that passed.

| File | What |
| --- | --- |
| [`../python/volmandaat/app.py`](../python/volmandaat/app.py) | the window; `python -m volmandaat app` starts it from source |
| [`../python/volmandaat/app.html`](../python/volmandaat/app.html), [`apptext.py`](../python/volmandaat/apptext.py) | the page in it, and its words in three languages |
| [`../python/volmandaat/appcases.py`](../python/volmandaat/appcases.py) | the 13 jobs, with their stand-in devices |
| `build.py` | runs PyInstaller with `volmandaat.spec`, then makes the installer of the system it runs on |
| `windows/volmandaat.iss` | the Windows installer (Inno Setup 6) |
| `linux/volmandaat.desktop` | the menu entry on Linux |
| `smoke.py` | runs an installed copy and fails loudly |
| `release_notes.py` | the text of the release |
| `THIRD-PARTY.md` | what is packed with the app, and under which licence |

To build on your own machine: `pip install --require-hashes -r .github/requirements/app.txt`,
then `python app/build.py`. The version comes from `python/volmandaat/__init__.py`.

Tested by the workflow: Windows Server 2025 (x64), Windows 11 on ARM (the x64 installer),
macOS on Apple silicon, Ubuntu on x64, and on ARM64 without the window (that machine has no
browser). Not tested: other Linux distributions, Intel
Macs (no build), and the warnings of Windows and macOS described above, which a build machine
does not show.
