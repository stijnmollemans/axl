# An app that is pleasant to look at and easy to oversee

Author: Stijn Mollemans (asked on 2026-12-22: "make the application, visually attractive and clear"; this text by Claude; on the same day:
"rework the application to more human language and give more practical examples", and the logo as a faint watermark)
Status: built

## Problem

The window of the app (intent 0002) had five tabs of plain text. It played the lamp story as lines
in a box and knew nothing of what came after it: the questions a person decides, the invoices, the
bank statement. Those lived in separate commands that print an address in a terminal.

## Outcome

One window shows at a glance what waits for you. Someone without technical knowledge can decide on a
question, watch an assistant work through invoices and see a device refuse. The office gets one thing
it can use today: its own e-invoices recomputed, on its own computer.

## Who and what it touches

- Whoever installs the app on Windows, macOS or Linux.
- `python/axl/app.py` is written again; `app.html` and `apptext.py` are new. The script of the
  questions in `person.py` is shared with the app. The installers lose tkinter.
- The wire format and the C core: no.

## Constraints

- No new mandatory dependency.
- The guards of the desk (SPEC §7.1) hold for the window too.
- Examples are called examples. The app still contacts the internet only when a button is pressed.

## Open questions

- The decision view with a real `person.json` instead of the practising assistant.
- A macOS computer with only Safari shows a tab, not a window of its own.
- Nobody outside the project has used it yet.
