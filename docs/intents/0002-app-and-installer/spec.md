# Spec: an app and an installer

From [intent.md](intent.md). Checked against the skills `public-claims` and `security-change`;
`wire-change` does not apply because no byte changes.

## The app

1. `python -m axl app` opens a window with five tabs: demo, check a message, the primer, the
   refusals, about. Every text exists in English, Dutch and French; the start language follows
   the operating system and can be changed in the window.
2. The demo tab plays `axl.demo.run` and ends with one line that says whether all steps ended
   as described. An error in the demo is shown as text; the window stays open.
3. The check tab shows what `axl.check.check` returns: valid or not, the problems, the repaired
   message, the sentence and the binary form. It never offers a repair that `check` does not.
4. Without tkinter or without a screen, `axl app` prints one line that says so and returns 1.
5. `axl app --selftest <file>` opens the window in every language, runs each tab and writes the
   result as JSON: this is how an app without a console is tested.

## The look for a newer version

6. The app makes a network request only after the button on the About tab is pressed.
7. It reads at most 1,024 bytes from `releases/download/app/version.json` on github.com, over
   https, and follows a redirect only to github.com or a host under githubusercontent.com.
8. Only a file with exactly a version (`n.n.n`), a 40-character commit and a UTC time is used;
   only those three checked fields are shown. Anything else counts as "could not look it up".
9. The app never downloads or starts a file. It offers to open the download page in the browser.

## The installers

10. Each one holds the window (`axl-app`) and the command (`axl`), the licences and the NOTICE.
11. Windows: installs for the current user without administrator rights; English, Dutch or
    French; optionally puts `axl` on PATH and an icon on the desktop. Uninstalling removes the
    files, the shortcuts and the PATH entry, and leaves the rest of PATH as it was.
12. macOS (Apple silicon): a disk image with the app and a link to Applications.
13. Linux: a `.deb` (package `axl-app`, files in `/opt/axl`, `axl` and `axl-app` in `/usr/bin`,
    a menu entry) and a `.tar.gz`, each for x86_64 and aarch64.
14. A copy knows its build: version, commit and the commit's time.

## The workflow

15. On every change of `python/axl`, `app/` or the workflow: build, then on a clean machine
    install, run `app/smoke.py`, remove. Windows also on ARM with the x64 installer.
16. On `main` only, and only when every install passed and the commit is still the newest:
    replace the files of the release `app`, with `SHA256SUMS` and a build provenance attestation.
17. A pull request builds and tests but publishes nothing.

## Out of scope

- Signing with a paid certificate; an Intel Mac build; a Windows ARM64 native build; app stores.
- Updating itself. The app says a newer build exists; the person installs it.
- A window for the bridge.

## Concerns raised by the skills

- security-change rule 5 (text from outside): the one file the app reads from the internet is
  reduced to three fields that match fixed patterns before anything is shown (rule 8 above).
- security-change rule 6: no new mandatory dependency.
- public-claims rule 3: the app's About tab, the release text and `app/README.md` say that AXL
  is experimental, that the audits are internal and that the files are not signed.
- public-claims rule 1: no size or speed of the app is stated anywhere.
- `docs/sdlc.md` said every release waits for a person. The release `app` is the exception the
  maintainer asked for; a numbered release still waits. The table there says so now.
