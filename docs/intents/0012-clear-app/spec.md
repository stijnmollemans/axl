# Spec: the new window

From [intent.md](intent.md). It replaces points 1 to 5 of [the first spec](../0002-app-and-installer/spec.md);
the rest of that spec holds.

## What it shows

1. A menu with seven views: overview, decide, invoices, limits, check a message, teach your
   assistant, settings. The overview lists 13 jobs from daily work, and each one opens where it can be tried. Every text exists in English, Dutch and French; colours follow the system or
   your choice.
2. *Decide* is the screen of `axl.person`, with the same script and the same rules, and an assistant
   that practises with stand-in devices of a small office (`appcases.ASKS`, eight jobs).
3. *Invoices* is the example door of `axl.desk`. The assistant books what adds up; what does not waits
   for a person, who books or disputes it. Only the bank statement can say "paid". What a sender wrote
   is shown as text and marked as such.
4. *Your own e-invoices*: UBL files are read by `invoice.read_ubl` and `check`. Nothing is stored or sent.
5. *Limits*: small purchases, refunds, one customer file or a lamp (`appcases.LIMITS`). You choose the
   limit; the device checks each call, a trial run, a receipt, a stranger with a copy of the right, and
   the withdrawal. Amounts also have a limit for all calls together.
   The logo stands over every view as a watermark of 7 % (8 % in dark) that takes no clicks. The lowest
   text contrast stays above 4.5.

## How the window works

6. The app serves one page on 127.0.0.1 with the guards of SPEC §7.1. Edge, Chrome or Chromium shows it
   as a window without an address bar and with a profile of its own; else the default browser opens it.
7. The secret address is never on a command line, where other users of the computer could read it. The
   browser gets a code that works once. A second use within a minute stops the app.
8. The page may load nothing from elsewhere and asks browsers not to offer a translation, because that
   would send its text away. Links open in the default browser, and only the named ones.
9. The app stops a few seconds after its window closes, and after a long silence when no goodbye came.
10. `axl app --selftest FILE` walks through every view in three languages in a browser without a screen,
    uses the limits, the invoices and the checker, and writes the result as JSON.

## Out of scope

Real devices or a real ledger in the window, a signed installer, an app for phones.

## Concerns raised by the skills

- security-change: point 7 and the refusals of other sites have tests in `python/tests/test_app.py`.
- public-claims: the overview says which parts are stand-ins; *About* says experimental and no external audit.
