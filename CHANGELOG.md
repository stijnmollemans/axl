# Changelog

All notable changes are listed here. Format: [Keep a Changelog](https://keepachangelog.com/), versions follow [SemVer](https://semver.org/).

## [Unreleased]

### Added
- **My office, for your own client files** ([guide](docs/own-office.md), intent 0018; Python). The app has a new view with
  a file for each client. An assistant reads and checks invoices there and proposes bookings and payments. A person
  approves up to 100 lines at once. Approved bookings give a CSV file, approved payments a SEPA file
  (`pain.001.001.09`) that a person signs at the bank. `volmandaat office mcp` is the server for Claude, and a button in the app
  connects it.
- `add_invoice_tools(buyer=, suppliers=)`: an invoice for another company, of a supplier that is not on the list or
  with an account that nobody confirmed comes back with a problem. A record says `means` when an invoice is paid by
  card or direct debit.

- Approving on a telephone (intent 0019; Python and `site/phone`): built, but switched off. It passed every test with our own
  copy of ntfy. The real ntfy.sh refuses messages that a web page of somebody else sends
  ([since 16 December 2026](https://blog.ntfy.sh/2026/12/16/abuse-cross-site-publishing/)), so the telephone could not
  answer. The app offers no linking until there is another service in between.
- A trial payment file of 0.01 euro, and a table with the balances of each bank statement that was read. A statement that
  could not be used is now said in the window, with the reason. Before, the window kept silent about it.

### Changed
- The README, the wiki and the guides are rewritten in spoken language, in the languages they have
  ([intent 0017](docs/intents/0017-guides-in-spoken-language/intent.md)). `python sdlc/check.py` checks them for the
  writing rules of the site.

## [1.0.0] - 2026-12-27

The first version with a fixed format. What SPEC §10 lists as fixed does not change in a way that breaks a
device in use without a new major version. The person's tools, the WebSocket, sound, Pico and the `pq`
mode are still experimental. There is no independent external audit.

A new audit of the whole release candidate ([report](docs/audits/2026-12-22-rc1-audit.md): 73 findings,
9 of them high; and 16 more in the first version of the repairs). Update from 1.0.0rc1.

### Changed: the name
- **AXL is now called Volmandaat** ([intent 0016](docs/intents/0016-volmandaat/intent.md)). The Python package and its
  import are `volmandaat` (were `axl-proto` and `axl`), the command is `volmandaat`, `AXLError` is `VolmandaatError`, and the
  settings `AXL_BROWSER` and `AXL_GGWAVE_LIB` start with `VOLMANDAAT_`. The app and its installers carry the new name.
  The message format is still AXL/1 and no byte of it changed: devices and rights in use go on working. The C
  core keeps its names.
- The README and the website start with what a Belgian office or shop does with it. The choice of encryption
  comes later on the page.

### Added
- **A new window for the app** (intent 0012), with 13 jobs from daily work to try: eight questions you
  answer with yes or no, an inbox of example invoices with a bank statement, and four things the assistant
  may do alone up to your limit. It also recomputes your own e-invoices (UBL, Peppol) on your computer.
  Light and dark, in three languages. The window is shown by Edge, Chrome or Chromium, else by the default
  browser; tkinter is no longer used.
- **Budgets per period** (SPEC §5.9, intent 0010; Python and C): `bud.per` is a number of seconds or
  `"month"`. "500 euro a day" fits in a right that lasts a year. `over_budget` carries `meta.again` when
  the call fits later. `bridge issue --per day|week|month|SECONDS`. Scenario 37.
- **Several signatures** (SPEC §5.10; Python and C): `apr.n` asks for 2 to 4 different people out of `k`
  and `or`: two of three partners, or everybody who hung a lock. `bridge issue --signatures N`;
  `person.signed_call` asks them in turn. Scenario 38.
  A verifier without these two fields refuses such a right.
- **The channel over a WebSocket** ([docs/websocket.md](docs/websocket.md), SPEC §7.3, intent 0011;
  Python, experimental): `axl.ws.connect` and `axl.ws.serve`, `bridge expose-mcp --ws-listen`, and `ws://`
  or `wss://` in `--peer`. Pages of other sites are refused.
- **A time clock that worker and employer can both prove** ([docs/clock.md](docs/clock.md), intent 0015;
  Python): each punch carries the worker's signature and the clock's, a correction takes the worker and a
  manager, payroll gets minutes per day and no time of day. `axl clock demo|check`, `axl.clock`.
  Scenario 39.
- A test that holds the code against bytes that 1.0 wrote: messages, a right with a budget and two
  signatures, a receipt, a withdrawal and nine handshakes (`python/tests/test_frozen.py`).
- `axl primer --chat` and `axl.primer_chat()`: the primer and fourteen example turns as chat messages,
  for a small model (intent 0009).
- Evals: 21 held-out and 14 fresh cases, `run.py --chat`, `--correct`, `--cases` and `--primer`.
- Good practices for an open project (intent 0014): the full Contributor Covenant 2.1, how to report a bug in
  `CONTRIBUTING.md`, answers for the OpenSSF Best Practices badge in `.bestpractices.json`, and a workflow
  that can publish the Python package on PyPI. A person starts that workflow; nothing is published yet.

### Fixed in the audit: high
- A budget could be spent many times at the moment its token ended (H1).
- Decision screen: a double click, or a question that ran out under the mouse, could sign the next
  question (S1).
- Invoices: the lines were never added up; lines, prices, allowances, VAT per rate, currency and
  missing or doubled elements are now checked (K1, K6, K7, K17).
- Inbox and statements: after 200 invoices or 50 statements new files were ignored without a word, and
  one bad file stopped all others (K2, K3).
- Bank: an invoice became paid without proof that the money went to its account (K4).
- Two programs on one follow-up file or till book erased each other's entries (K5).
- Two callers of one Modbus or line device could get each other's answers (W1).
- A server that ran out of file descriptors stopped listening for good (W2).

### Fixed in the audit: other
- On Windows a time after the year 3000 in a message stopped the program with an `OSError` (found by the
  tests of the time clock).
- Plans: a wrong name in a reference is refused before the first call; an error after calls ran says how
  many; results kept for later steps are bounded.
- `$untrusted` marks were lost in plan errors, limit and schema errors, and in paths under the mark.
- A delegate could push out its principal's `meta.idem` keys. A `meta.dry` or `meta.idem` that is not
  valid is refused instead of ignored.
- An A2A caller could reach a skill outside its list through a plan.
- Schema rules that were ignored (`not`, `if`, `patternProperties`, `prefixItems`, `contains` and others)
  are applied; a rule that cannot be applied refuses the value.
- A withdrawal now reaches calls and answers that were waiting. A clock that ran ahead for a moment no
  longer brings back a count, a used approval or a withdrawn right, in Python and in C.
- A tool result that no message can carry stopped the whole host. The bridge now logs a call without an
  answer. A silent MCP server no longer blocks a withdrawal.
- Decision screen: the right to ask is personal; Stop works without the log and holds back a yes that was
  not collected; the hidden end of an account number stays hidden in every question; invisible and
  piled-up characters are written out; every kind of value can be marked new.
- New audit logs and the folder of the decision screen can be read by their owner only.
- Bank and follow-up: credit notes, returned payments, other currencies and transfers whose parts do not
  add up are reported; a paid invoice can go to `disputed`; a new account of a known supplier is a problem.
- Invoices up to 8 MiB, Swiss VAT numbers and several payment accounts are read.
- Till: refunds are capped per VAT rate, a clock set back is refused, `verify_day` checks the period.
- The C core accepted Ed25519 signatures that the Python reference refuses.
- A delegated `a*` fitted inside `a**`. One key in two spellings, a time outside 1970 to 9999 and values
  deeper than 16 levels are refused in both forms.
- A Pico counter could be used twice by two threads. `connect(timeout=...)` covers the whole connect.
- C: `axl_msg_encode` refuses to encode over its own input; a NULL target and an incomplete receipt
  check are errors.

### Changed
- The logo behind the website is easier to see, also through the cards, in light and dark.
- The website is rewritten in spoken Dutch, English and French, with a part for developers that shows the
  code and what it prints, and a part for whoever wants to invest or build along. Details open on a click.
  The writing rules are in the skill `public-claims`, and `sdlc/check.py` checks part of them (intent 0013).
- `axl.h`: `axl_budget_row` has a new field `start` and `axl_guard_report` has `wanted` in place of
  `others`, and room for more signers. Compile applications again. Budget rows stored by 0.8 must be
  copied into the new layout with `start` 0; the other tables stay as they are.
- `link.connect(timeout=)` is one deadline for everything until the channel is open, and
  `idle_timeout` of a server counts until a whole message has arrived. Dripped bytes no longer stretch
  either of them.
- **The primer shows an example at every rule and takes one choice at a time.** The four open models
  pass more cases with it; the numbers, also on cases that it was not written with, are in
  [docs/models.md](docs/models.md). It is about a quarter longer: some 1,300 tokens.
- `axl check` says what is right for a made-up capability, a time or bytes that are not, a missing
  `to` and a verb that does not exist, and moves an option of `meta` from the top level to its place.
- C: build `c/vendor/axl_monocypher.c` in place of `third_party/monocypher/monocypher.c`. A build that
  still lists the old file does not link.
- Modbus values that are not a multiple of the scale are refused instead of rounded.
- `Server(remote_static=...)` serves the KK pattern; without it a KK server is refused at the start.
- An invoice number with lower-case letters gets another key on the follow-up list. An invoice that is
  on it under the old key is still known.
- A till whose clock was ahead and is set right refuses new sales; its book can be closed.

### Fixed before the audit
Found by a random search after the release candidate, each with a test that failed first.
- A tool that ran and answered with half a character (a lone surrogate, which JSON can write and UTF-8
  cannot) closed the channel, so the caller never learned that a payment was made. The answer now
  arrives, with U+FFFD in that place. The text form refuses such text in a message (SPEC §3).
- The bridge dropped a healthy channel when a model's own arguments could not be written as a message,
  and called the device unreachable. It now says that the call cannot be sent.
- `axl check` failed with a Python error on a JSON-RPC message whose `method` is not text.
- Over sound, about one packet in 1,900 is never heard at one exact volume, and `SoundPeer.retry()`
  repeated it at that same volume, so a handshake could stay stuck. A repeat now also changes the
  volume a little (SPEC §8).
- A test looked for four digits in a log that also holds the clock, and failed when the time held them.
- A listener stopped for good when the system had no file descriptor left for a new connection. It now
  goes on when there is one again.
- `person.signed_call` called an approval that had run out "used", so an assistant could hear that
  something was done that was not. It now says `lapsed`.

## [1.0.0rc1] - 2026-12-22

Release candidate of 1.0: the person decides, the device enforces. SPEC §10 now says which parts are
fixed from 1.0 on and which are experiments. A right or message made for 0.8 still works, apart from
the malformed messages named under Changed.

### Added
- **The person as a party** ([docs/person.md](docs/person.md), Dutch [persoon.md](docs/persoon.md),
  French [personne.md](docs/personne.md); SPEC §7.2, intent 0008).
  - `axl.person`: a screen on which someone reads the exact call and answers yes, no, or yes to
    another value. Tools `person.ask` and `person.answer`; the budget of the right to ask is the
    number of questions. New values, higher amounts, hidden characters and mixed alphabets are
    marked. The end of a new account number is hidden until the person types it. A no can be signed
    too. Stop refuses an assistant's questions and withdraws its rights at the devices.
  - The command `axl person`: `demo`, `run` and `allow`.
  - `bridge serve-mcp --person <alias>`: the bridge asks the person when a device wants a signature.
    The model makes one ordinary call and never holds a signature.
  - `ToolHost.add_tool(..., raw=True)` gives a tool its arguments as they were sent.
  - Scenarios 34 to 36: a new account number, a markdown changed from 40 to 25 %, a manager on leave.
- **Deputies**: `apr` may hold `"or"`, up to three other people of whom one signature is enough (SPEC
  §5.10; Python and C; `bridge issue --deputy`). The log names who signed. A verifier from before 1.0
  refuses such a right. In C, `axl_guard_report` has a new field `others`, so applications must be
  compiled again.
- **A till ticket that proves itself** ([docs/till.md](docs/till.md), Dutch
  [kassa.md](docs/kassa.md), French [caisse.md](docs/caisse.md); intent 0007). No byte on the wire,
  no verb, no token and nothing in the C core changes.
  - `axl.till`: a shop's till signs every sale, refund and daily report with the receipt of SPEC
    §5.12 and keeps them in a book in which each registration names the one before it. The signed
    form of a ticket (361 bytes for one line, 403 for three) is checked offline with the till's
    public key: the signer, every byte, the sums, the VAT number, and that the receipt is the one
    of the sale the ticket describes. Tools `till.sell`, `till.refund`, `till.close` register and
    `book.report`, `book.day`, `book.ticket` read, so a right covers one without the others.
    `verify_day` checks a day against its report; `exp.claim` takes a ticket in once. Text on a
    ticket is marked `$untrusted` inside the signed bytes. Not a registered cash system.
  - The command `axl ticket`: `demo` (English, Dutch, French) and `check <signed form> --key <key>`.
  - `ToolHost.add_tool(..., seal=True)` hands a tool the receipt of its own run, so it can write
    what it did and the proof of it in one step. One run still has one receipt.
  - SPEC §5.12 says two things it left unsaid: a verifier who must know which tool answered
    checks the receipt against the call too, because a plan returns what its sender wrote; and
    a device may keep the receipts it gave.
  - Scenario 33 (11 checks): a day of 41 registrations reaches the bookkeeper's assistant in one
    message of 15,679 bytes; a made-up, an altered and a twice-claimed ticket are refused.
- **Paid means the bank says so** ([docs/office.md](docs/office.md) §3, intent 0006). No byte on the
  wire, no verb, no token and nothing in the C core changes.
  - `axl.bank`: the door reads a Belgian coded statement of account (CODA, version 2) and
    recomputes it: closing balance, totals, number of lines, order, check digits. `bank.settle`
    matches each payment to the follow-up list on its structured communication or RF reference;
    an invoice moves to `paid` only when reference, amount and account fit, with the line of the
    statement as proof. Paid twice, another account, another amount, not booked and money that
    came back are reported for a person. The same statement twice changes nothing. A statement
    sent by a caller is read and never settles anything.
  - `axl.followup`: `Worklist(proven=("paid",))` reserves a state for the door, so no caller of
    `todo.step` can claim it. `todo.open` answers with a `mark`; given back as `since`, a list
    that was cut back or replaced is refused.
  - Scenario 32, a bank statement (15 checks): 44 movements of 11,830 bytes are read by the door,
    37 invoices are settled and 4 payments held for a person in one message of 1,059 bytes.
- **Office work: invoices, follow-up over sessions, and a door for the browser**
  ([docs/office.md](docs/office.md), Dutch [kantoor.md](docs/kantoor.md), French
  [bureau.md](docs/bureau.md); intent 0005). No byte on the wire, no verb, no token and nothing in
  the C core changes.
  - `axl.invoice`: a structured e-invoice (UBL 2.1, the syntax of Peppol BIS Billing 3) becomes a
    small record, and the door recomputes it: sums, VAT rows, lines, the check digits of a
    Belgian VAT number, an IBAN, a structured communication and an RF reference, the dates. The
    same check works on a record that a model read from a scan (`inv.check`). Free text from an
    invoice is marked `$untrusted`. The XML reader (standard library) refuses document types,
    entities, anything but UTF-8, and input beyond its limits. No optical character recognition.
  - `axl.followup`: a list of work by key, moved through states the owner defines, in a
    hash-chained file. A later session asks what is waiting; a key that exists is not added
    twice; a step the flow does not allow is refused; what an earlier session wrote comes back
    as `$untrusted`. With it, the inbox flags a document that carries the number of a known
    invoice and another account or amount.
  - `axl.desk` and the command `axl desk` (SPEC §7.1, new): the text form over HTTP on the
    loopback address, for a browser or an assistant that works in one. The desk holds the key
    and the right, never the page; a request from another site is refused. `axl desk --demo`
    starts a door with example invoices on the same computer.
  - `ToolHost.add_tool(..., caller=True)` hands a tool the key of the peer that called it.
  - Scenario 31, a month of purchase invoices over two sessions (15 checks): 42 e-invoices of
    146,398 bytes are read by the door and 2,307 bytes travel to and from the assistant.
- **An app and installers** ([app/README.md](app/README.md), intent 0002). `axl app` opens a window
  (tkinter, standard library) with the demo, a message checker, the primer, the refusals and an
  About page, in English, Dutch and French. Installers hold that window and the command `axl`,
  without Python: a Windows installer (no administrator rights; removes cleanly), a macOS disk
  image for Apple silicon, a Debian package and an archive for x86_64 and aarch64. A workflow
  builds them on every change, installs each one on a clean machine, runs it, and on `main`
  replaces the files of the release `app`, with hashes and a build provenance attestation. The
  files are not signed with a paid certificate: Windows and macOS warn at the first start.
- **A written way of working for people and AI agents** ([docs/sdlc.md](docs/sdlc.md)), after
  Anthropic's AI-native SDLC playbook: intents, specs and plans in `docs/intents`; `CLAUDE.md`
  (one page for an agent) and `AGENTS.md`; three skills for wire, security and public text; a
  verifier helper; `REVIEW.md`; a gate hook that leaves releases, the history of `main`, vendored
  code and the credit to a person; `python sdlc/check.py` and a workflow that keep these files
  honest.
- **Evals of the primer** (`sdlc/evals`): sixteen situations that a model answers with one
  message after reading only the primer, graded by a program.
- **The primer measured on other models than Claude** ([docs/models.md](docs/models.md), intent
  0003). The evals now ask any model behind a chat completions API (`--api xai`, `gemini`,
  `mistral`, `openai` or a base URL) and open models on the computer itself, without a key
  (`sdlc/evals/local.py`, weights from Docker Hub checked by SHA-256). The measured models stand
  in a table on the site and in the guide, with every answer in `sdlc/evals/results`. A workflow
  repeats the open models every week; Grok and Gemini run once the repository has their key.
- **Ten complex cases in the evals** (intent 0004), next to the sixteen single rules: five plans
  of several steps and five around an error or a changed tool. The grader runs a plan as a
  device would, on imitated tools, and passes it only when it makes exactly the right calls and
  returns only what was asked. Claude Haiku 5.5 passes all ten; the four small open models pass
  at most one, and all four did what the text of an error told them to do. The table shows
  single rules and complex cases in separate columns.
- **A longer primer, tried and not kept** (`sdlc/evals/trials/2026-12-20-longer-primer`). It
  named `meta` and `ext` and added examples. Every model answered all twenty-six cases with it:
  Claude stayed at 26, the four open models went from 34 to 37 passes on 104, for about 30
  percent more tokens. The primer stays as it was; the trial keeps its text and every answer.

### Fixed
- The C core reported itself as version 0.3.0 (`AXL_LIB_VERSION`, `c/CMakeLists.txt`) while the
  project is at 0.8.1. It now says 0.8.1, and a test keeps the Python package, the C core and
  `CITATION.cff` on one number.
- `Server.close()` in `python/axl/link.py` left its thread waiting for a connection, so on Linux
  one more client still got a full channel after the server was closed. A closed server now
  serves nobody.

### Changed
- The text form and the binary form refuse messages whose steering fields have the wrong type: `to`
  as bytes or a time, `args`, `meta`, `ext`, `err` or `cap` as untrusted text, a token in
  `cap.chain` or `cap.h` that is not bytes, an `err.code` that is not text (SPEC §3; Python and C).
  Both implementations let these pass before, which left it to each application to notice.
- The local page guards of the desk are a class of their own, `axl.desk.LocalPage`.
- The site, the README and the guides no longer say that any model can learn AXL from the
  primer. They say how well differs per model, and link to what was measured. Grok and Gemini
  are named as not measured yet.
- `connect()` says what to check when the handshake does not complete: the usual cause is two
  ends set to different security modes or patterns, and the text names the mode of this end.
  The type of the error is unchanged; nothing on the wire changed
  ([intent 0001](docs/intents/0001-mode-mismatch-hint/intent.md)).
- Shorter texts, no change in behaviour. Website: the six untested example cards above the
  scenarios are gone, each of the thirty scenario cards keeps its two most telling results, the
  audit status is one line with a link to the reports, two questions that repeated "Honest about
  today" are gone. README about half as long. `llms.txt`, the wiki roadmap and the opening of
  `docs/scenarios.md` shortened. The comparison table on the site now says that budgets, the
  second signature, withdrawals and receipts run in Python and in the C core.

### Security
- Own round of attacks on the decision screen before it was published. Found and closed: the number
  that must be typed could be read in the assistant's reason, in another value or in the report of
  the day; an edit could skip the reading of what was hidden; a plan on the screen could return a
  made-up "yes" under a real signature of the person, so the asking side checks the receipt against
  the call; right-to-left text could run into the next value; an argument name with a dot could
  pass for a nested one; and a withdrawal that had not reached its device was forgotten when the
  assistant was allowed to ask again. Not an external audit.
- Two documents with one invoice number and different contents in the inbox at the same time
  were both offered as clean by `inv.list`, so whichever sorted first could be booked. Both are
  now held back until the number is on the follow-up list (intent 0006).
- A follow-up file whose last lines were cut off, or that was replaced by an older copy, loaded
  without a sign. A session that hands back its `mark` is now refused on such a file.
- The workflows install their Python packages from pinned files with hashes
  (`.github/requirements/*.txt`, `pip install --require-hashes`; rebuilt with
  `.github/requirements/compile.sh`). Before, they took the newest
  version of each package at every run. The known-vulnerability check now audits every pinned
  file. Dependabot raises alerts for these files but opens no version bumps, because a bump of
  one line breaks a lock. Found by the OpenSSF Scorecard (Pinned-Dependencies).
- Pages actions updated: configure-pages 6.0.0, upload-pages-artifact 5.0.1, deploy-pages 5.0.1.
- `SECURITY.md` links straight to the private reporting form.
- The build provenance of the app's installers is now also a file of the release `app`
  (`axl-app.intoto.jsonl`), added only after it proved every other file of that release
  (`gh attestation verify --bundle`). Before, the proof existed only in GitHub's attestation
  store. Found by the OpenSSF Scorecard (Signed-Releases).

## [0.8.1] - 2026-12-20

A second look at the project from two sides: someone who builds with AXL (a developer, or a
language model) and someone who only uses an assistant. No change to the wire format, the
handshakes, the rights or the C core.

### Added
- **One command, `axl`** (`python -m axl`, or `axl` after `pip install`): `demo`, `check`,
  `explain`, `encode`, `decode`, `primer`, `schema`, `errors`, and `bridge` and `security` as before.
- **`axl demo`** (`python/axl/demo.py`): a first story in English, Dutch or French over a real
  encrypted channel on one machine: a right with a limit and a budget, an allowed call, a refusal
  by the device, a trial run, a signed receipt that is verified, a stranger with a copied right,
  and a withdrawal. Tested: every step must end the way the text says.
- **`axl check`** (`python/axl/check.py`): says what is wrong with a message and prints the repair.
  It rewrites an MCP-style JSON-RPC `tools/call` or `tools/list` as the AXL message that means the
  same, renames fields other formats use (`tool`, `arguments`, `params`, `result`), and fixes a
  number sent as text. It repairs the shape only and never guesses a tool or a verb. `--json` for
  a model.
- **For language models**: `site/axl.schema.json` (JSON Schema 2020-12 of a message, built from
  the tables in `message.py` and tested against `validate`), `site/errors.json` (every error code:
  what it means, what to do next, whether a retry is safe), and rule 11 in the primer on what to
  do after `invalid_args`, `not_found`, `denied`, `unavailable` and `conflict`. `axl.primer()`
  returns the primer from the installed package.
- **Guides**: `docs/quickstart.md` for developers (install, first message, a device with a signed
  right in forty lines, a loop for a language model, what the first errors mean) with
  `python/examples/quickstart.py`; and for people who use an assistant `docs/first-steps.md`,
  `docs/eerste-stappen.md` and `docs/premiers-pas.md` (what AXL does, what it cannot do yet, the
  demo in two lines, the four steps to use it with an assistant, what each refusal means, the
  words explained).
- **Website**: an entrance for each reader at the top, a section in plain words with what is and
  is not there today, nine questions people ask, a menu on phones and tablets, a language that
  can be put in the link (`?lang=nl`), and links to the schema and the error codes for models.

### Fixed
- `pip install -e .` in `python/` failed since the first release: the package pointed at a README
  outside its folder. The package has its own README now, and CI installs it. The package asks for
  Python 3.10 or newer, which is what CI tests (it said 3.9).
- The test suite stopped at collection when `noiseprotocol` was not installed; that one interop
  test is now skipped with the reason.
- `examples/plan_demo.py` stopped with a `UnicodeEncodeError` on a Windows console that cannot show
  the arrow in the sentence form of a plan. The examples and `axl` now replace such a character.
- Website: the French page said v0.7; the language buttons were cut off on a phone and the
  navigation was missing there. README: the audit badge said five reports where there are six.
  Wiki: the FAQ still spoke of v0.1 and the primer page of 400 tokens. `CITATION.cff` said 0.1.1.

## [0.8.0] - 2026-12-20

The four certainties of v0.7 now run on the chip itself: the C core counts budgets, asks for a
second signature, obeys withdrawals and signs receipts, with no computer behind it. Details in
[c/README.md](c/README.md); guide in [docs/certainty.md](docs/certainty.md) and
[docs/zekerheid.md](docs/zekerheid.md).

### Added
- **C core: budgets, approvals, withdrawals and receipts** (SPEC §5.9 to §5.12) in
  `c/src/axl_guard.c`: `axl_guard_check` in front of a tool, `axl_revoke_args` and
  `axl_revoke_add` for the reserved tool `axl.revoke`, `axl_receipt_make` and
  `axl_receipt_verify`, `axl_approval_make` and `axl_approval_verify`, `axl_token_issue_terms`.
  The tables are plain rows that the application owns and stores (176 and 216 bytes per row);
  `axl_table_digest` gives a digest to store beside them. The rule for the application: write a
  changed table before you start the tool or answer. New error codes `AXL_E_REVOKED`,
  `AXL_E_BUDGET`, `AXL_E_APPROVAL`, `AXL_E_FULL`.
- Cost, measured with GCC 13.2 at `-Os`: 9.5 kB of flash on Cortex-M4 and 10.4 kB on Cortex-M0,
  about 5 kB of stack while a call is checked, 3.9 kB of RAM for two tables of 8 rows and one
  receipt. Measured with the compiler and under QEMU, not yet on a real chip.
- A chip may refuse more than the reference, never less: chains of at most 4 rights, whole
  numbers only in a budget, at most 4 summed arguments per right.
- Example `c/examples/nano_pump.c`: a dosing pump that counts millilitres, stores before it
  doses, survives a failed write and a restart, obeys a withdrawal and signs a receipt. An
  example, not a medical device.
- Tests: a story of 60 steps recorded from the Python reference and replayed by every build;
  random calls through C and Python that must get the same answer and the same counts; a
  one-sided test that the chip is never the more permissive one; fuzz target `fuzz_guard` with
  its own books beside the device (in CI). C: 17,087 checks. Python: 521 tests.
- Internal, AI-assisted audit of the above by a separate reviewer run:
  [docs/audits/2026-12-20-c-guard-audit.md](docs/audits/2026-12-20-c-guard-audit.md).
  7 findings (1 high, 1 medium, 5 low): 5 fixed, each with a regression test, 1 fixed in part,
  1 stated as a limit. Not an external audit.
- A second search for cases other agent protocols do not cover, with what was found online on
  20 December 2026 (a register of 769 agent protocols, the Model Hardware Standard, Attenuating
  Authorization Tokens, the Agent Identity Protocol, agents over radio mesh, lifts, hotels):
  [docs/more-use-cases-2026-12-20.md](docs/more-use-cases-2026-12-20.md),
  [docs/meer-toepassingen-2026-12-20.md](docs/meer-toepassingen-2026-12-20.md). It also lists
  eight cases AXL cannot do yet.
- Scenarios 22 to 30, all with existing features: home charging of a company car (receipt
  signed by the wallbox), a pump station without a network (the right travels in a phone, real
  Noise IK channel at the cabinet), a battery water meter (channel reopened in 136 bytes on the
  wire, second signature, a floor of 50 litres per hour), robots of two makers in a 1990s lift
  (Modbus adapter, shared budget), a school lab, a home battery that helps the grid, the cold
  chain at the loading dock, an auditor who reads one financial year, a hotel room for the
  guest's own assistant. 30 scenarios, 250 checks.
- Website: nine cards for these scenarios in English, Dutch and French.

### Changed
- **Argument names in rights.** The names in `lim`, `bud.sum` and `apr.free` are the names of
  the arguments as the message carries them, byte for byte (SPEC §5.2). A right that bounds
  named arguments is refused for a call whose arguments are not a map, in C and in Python.
- A right with a budget or an approval rule covers `call`, `discover` and `describe` only; any
  other verb is refused with it, in C and in Python (SPEC §5.9).
- C: `axl_revoke_hit` answers `AXL_E_TOKEN` for a chain it cannot hold; a table that failed to
  start is cleared; `axl_table_count` counts rows whose right has not ended.

### Security
- **C core since v0.3.0: a bound (`lim`) on an argument whose name begins with `$` or `~` was
  not applied.** The lookup read the name in the right as text form, where `~` is an escape,
  while a message carries plain names; a right with `lim {"$top": [0, 10]}` let `$top: 999`
  through. The Python reference was not affected. Fixed; rights that bound arguments with
  ordinary names behaved correctly and still do. Found by the review of this release (K-1).

## [0.7.0] - 2026-12-20

Four everyday cases that a comparison with other agent protocols showed almost nobody solves on
the device itself ([docs/landscape-2026-12-20.md](docs/landscape-2026-12-20.md)). Python reference
only; guide in [docs/certainty.md](docs/certainty.md) and [docs/zekerheid.md](docs/zekerheid.md).

### Added
- **Budgets** (SPEC §5.9): token field `bud`, `{"n": calls}` and/or `{"sum": {argument: maximum}}`,
  counted by the device per token until it expires. The budget of every token in a chain applies,
  so delegating never multiplies it. Error code `over_budget`. A dry run of a plan adds its steps up.
- **Approval of one action, four eyes** (SPEC §5.10): token field `apr` names an approver and,
  optionally, the bounds inside which no approval is needed. An approval is a signed statement
  for one exact call, one agent, one device, a short time, and it works once; it travels in
  `ext.apr`. Error code `approval_required` with `meta.apr` naming what is missing.
- **Withdrawing a right** (SPEC §5.11): a signed record of 147 bytes sent to the reserved tool
  `axl.revoke`, by anyone, with the chain that proves it. Signed by an issuer in the chain or by
  the holder. Everything delegated from the token stops too, on every call. Error code `revoked`.
  Room in the list is bounded beneath every token, with reserved room for the owner; a full
  share withdraws the token above it instead of dropping a record.
- **Receipts** (SPEC §5.12): with `meta.rcpt` the result carries a receipt signed by the device
  (caller, call, result, time, a log entry), 284 bytes, checkable offline with only the device's
  public key. One run, one receipt: a retry with `meta.idem` brings the same bytes.
- `python/axl/guard.py`; `ToolHost(state=DIR)` and `expose-mcp --state DIR` keep withdrawn rights,
  used budgets and used approvals across restarts; a change that cannot be saved is refused.
- Command line: `issue --max-calls --max-sum --approver --free`, `revoke`, `receipt-verify`.
- Sentence form (English, Dutch, French) for withdrawals, receipts and approvals.
- Scenarios 18 to 21: payments with four eyes and a day budget, a stolen laptop, proof of a
  filing, a dosing pump that counts. 21 scenarios, 170 checks.
- Comparison with DCP, µACP, LAP, SLIM, IronMesh, Pilot, AHP, TRAIL and the requirements of the
  IETF working group `agentproto`, in English and Dutch.
- Internal, AI-assisted audit of the above by a separate reviewer run:
  [docs/audits/2026-12-20-certainty-audit.md](docs/audits/2026-12-20-certainty-audit.md).
  19 findings (2 high, 4 medium, 6 low, 7 informational): 15 fixed, each code fix with a
  regression test, 1 fixed in part, 3 stated as limits or notes. Not an external audit.

### Changed
- `verify_chain` refuses a chain in which a token carries `bud` or `apr` unless the caller says it
  enforces them itself (`terms=True`). A verifier MUST refuse a token with a field it does not
  know (SPEC §5.2). The C core already did; it refuses rights with a budget or an approval rule
  until it implements them.
- Tool names starting with `axl.` are reserved.

## [0.6.0] - 2026-12-19

### Added
- **Reopening a channel with a ticket** (SPEC §5.8), in Python and C: after one full handshake the
  same pair opens its next channel in 128 bytes in three messages (`NNpsk2` with the ticket key
  and a 16-byte confirmation), in every security mode, instead of 468 bytes (classic), 2,756
  (hybrid) or 24,264 (post-quantum). No `hello`, no signature and no ML-KEM on a reopened channel;
  identity, mode and pins come from the ticket. A ticket works once, is replaced at every
  reopening, lives in memory only and ends 12 hours after the full handshake by default (at most
  7 days). Anything wrong with a ticket leads to the full handshake. Off unless switched on:
  `link.Tickets`, `connect(tickets=)`, `Server(tickets=)`, bridge `--resume`, C `axl_hs_ticket`
  and pattern `AXL_NOISE_NNPSK2`. The rights a peer has shown stay known across a reopening.
- **Classic stays available next to the larger modes** (SPEC §5.5.4): `expose-mcp --classic-listen
  HOST:PORT` adds a separate classic listener to a hybrid or post-quantum gateway, for small, old
  and other devices that cannot do more. `--classic-allow GLOB` (required) names the tools that
  listener may reach, `--classic-owner-pub` gives it its own owner key and `--classic-psk` a
  pre-shared key. API: `bridge.Door`. The audit log records the mode, the listener and whether a
  call came in on a reopened channel.
- C: `axl_hs_set_psk_fn` (a device chooses the pre-shared key once it knows who is calling),
  `axl_hs_init_sized` and error `AXL_E_BUILD`.
- Internal, AI-assisted audit of all of the above and of the two entries below:
  [docs/audits/2026-12-19-compaction-audit.md](docs/audits/2026-12-19-compaction-audit.md), by two
  separate reviewer runs. 23 findings (4 medium, 10 low, 9 informational; none critical or high):
  22 fixed, 1 design limit stated in the specification. Not an external audit.
- **Hybrid handshake in the C core**: `NNhfs`, `KKhfs`, `IKhfs` and `XXhfs` (X25519 + ML-KEM-768),
  byte for byte equal to the Python reference. ML-KEM comes from the vendored `mlkem-native`
  (portable C). Built by default; `make HYBRID=0` (CMake `-DAXL_HYBRID=OFF`) leaves it out for the
  smallest chips. Measured on a Cortex-M4 (`-Os`): about 9 kB more flash, 2.9 kB handshake state
  and at most 17.2 kB of stack during the handshake (classic `XX`: 2.0 kB).
- **Pre-shared key on the classic mode** (SPEC §5.5.3), in Python and C: `Npsk0`, `Kpsk0`,
  `NNpsk0`, `KKpsk0`, `IKpsk2`, `XXpsk3`. A 32-byte key that both ends hold keeps recorded traffic
  secret from a quantum computer on chips too small for ML-KEM, at no cost in bytes (16 for `NN`
  and `XX`) and about 0.6 kB of flash. `link.connect(psk=)`, `Server(psk=)`, `axl_hs_set_psk`,
  bridge `keygen-psk` and `--psk FILE`.
- C: `axl_hybrid_available`, `axl_hs_remote_static`, error `AXL_E_UNSUPPORTED`; `make stack`
  measures the stack and state of the handshakes (`c/bench/stack.c`).
- AXL over sound (`python/axl/sound.py`, SPEC §8 and §8.1, guide in `docs/sound.md` and
  `docs/geluid.md`): a 16-byte beacon, Noise `NN`, `KK`, `IK` and `XX`, `hello` and messages as
  tagged ggwave transmissions of at most 140 bytes; longer messages go in equal pieces. Replayed
  recordings, changed packets and a device's own echo are dropped. ggwave 0.4.3 (MIT) is included in
  `c/third_party/ggwave` and built with `make -C c sound`; no new Python dependency. Tested on real
  ggwave audio in memory (34 tests), not yet on real loudspeakers and microphones. ggwave misses
  about one clean transmission in 1,700; `SoundPeer.retry()` repeats a lost handshake step or
  `hello`, and every single lost transmission of the handshake is tested to recover.
- Gibberlink translator in both directions (`python/axl/gibberlink.py`, SPEC §8.2,
  `python -m axl.gibberlink say|listen`, `python/examples/gibberlink_demo.py`): Gibberlink sentences
  arrive as AXL events marked untrusted; AXL messages are spoken as text or in their sentence form,
  never with capability tokens. Follows the published demo source; not yet tested against a running
  Gibberlink agent.
- Finding: ggwave delivers payloads under 15 bytes wrongly now and then, without an error, even on a
  clean loop (about one in three at 3 bytes). AXL packets are longer and checked by the encryption;
  the beacon got its own check and the translator pads short sentences.
- Roadmap reviewed (`docs/wiki/Roadmap.md`): order, reason and next action for every open step, a
  design for token revocation, a plan per port for phones, tablets and Macs, and routes to an
  external audit.
- **Old equipment** ([docs/old-devices.md](docs/old-devices.md), Dutch: `docs/oude-toestellen.md`):
  which old devices run AXL as it is and which need another form. The C core passes its full
  test-suite on seven more processor families (Motorola 68k, MIPS big-endian, PowerPC 32-bit,
  SPARC64, Alpha, PA-RISC, SuperH), now in CI. Measured on an 8-bit AVR (`make -C c avr-measure`,
  CI job `avr-8bit`): X25519 4.5 s, Ed25519 verification 6.5 s, 15 ms per encrypted message, so a
  session takes about 40 seconds to set up and such chips get an adapter.
- **Adapters** for devices that cannot run AXL: `python/axl/legacy.py` (Modbus RTU master, serial
  line devices) and `python/axl/car.py` (cars through an ELM327-type OBD-II adapter: dashboard
  values, fault codes, vehicle number, erasing faults only standing still; `python -m axl.car`
  reads a real adapter). Standard library only. SPEC §7 describes the adapter.
- **Cars** ([docs/cars.md](docs/cars.md), Dutch: `docs/wagens.md`): the three doors into a car
  (diagnostic socket, the screen in the car, the maker's cloud), the twenty best-known makes, and
  what is open and locked.
- Scenarios 14 to 16: a 1990s controller and a shop scale behind an adapter, twenty stand-in
  dashboards through the diagnostic socket, the screen in the car and the maker's cloud with a
  trip register (119 checks in 16 scenarios). Stand-ins in `python/examples/standins.py`.
- Both adapters are also run against emulators written by other people (`ELM327-emulator`,
  `pymodbus`): `python/tests/test_legacy_interop.py`, CI job `legacy-interop`.
- **Pico profile** (SPEC §5.7, [docs/pico.md](docs/pico.md), Dutch `docs/pico-vorm.md`, French
  `docs/forme-pico.md`; decided by Stijn Mollemans on 2026-12-19): AXL on 8-bit chips that are too
  small for a handshake. A key is installed once at pairing; every packet is sealed with
  XChaCha20-Poly1305 under it; a session is two packets of 18 and 34 bytes; messages are at most
  128 bytes. The gateway checks the rights, as an adapter does. **It gives up forward secrecy
  and identity by signature**, and says so. `python/axl/pico.py` (reference, gateway link,
  `add_pico_tools`), `c/src/axl_pico.c` (the same packets byte for byte), example device
  `c/examples/pico_freezer.c`. Measured for an ATmega328P under simavr (`make -C c avr-pico`, CI job
  `avr-8bit`): 24.8 kB of flash, 1.4 kB of RAM, 9 ms to open a session, 30 ms per request. New
  build option `AXL_NO_FLOAT` for chips without floating point. Tests: 976 C checks, 28 Python
  tests, live Python-against-C sessions, a fuzz target, scenario 17 (132 checks in 17 scenarios).
  Not run on a real chip yet and not reviewed outside the project.

### Security
- Second internal AI-assisted audit round (`docs/audits/2026-12-19-internal-audit-round-2.md`) on the
  code as fixed after round 1: 29 findings (0 critical, 0 high, 11 medium, 16 low, 2 info), all
  fixed with regression tests (`python/tests/test_audit_round2.py`, `test_audit_round2` in
  `c/tests/test_axl.c`). Notable: a `meta.idem` key now holds its reply as soon as a tool started
  (a plan that fails halfway, or a backend that does not answer, can no longer lead to a second
  payment); the quota for keys belongs to the root holder, so delegated identities cannot push out
  other callers; the MCP bridge never sends a call twice on its own; `approve` shows the schema the
  model reads; error text and structured data from MCP servers and A2A agents are marked untrusted;
  outside JSON Schemas run within a work budget and unsafe `pattern`s are refused; in the C core the
  transport refuses to work without keys, a pinned static key is enforced in `XX`, token arguments
  must be canonical, and the lamp firmware keeps its session until a new `hello` is verified.
- CodeQL (security-extended) for C, Python and workflows: results are printed in the public job log;
  all actions are pinned to commits; two more fuzz targets (`roundtrip`, `issue`) and a model check
  of the replay window run in CI. Audit tags are created by the workflow "Audit tags" from
  `docs/audits/TAGS`.

### Changed
- C: `axl_hs_init` is now a macro that passes `sizeof(axl_handshake)` to `axl_hs_init_sized`, so
  an application and a library built with different `AXL_HYBRID` settings get `AXL_E_BUILD`
  instead of a write past the caller's memory (the function of that name is still exported for
  bindings). A handshake that could not be set up answers `AXL_E_STATE` to every later call.
  `axl_hs_set_psk` returns `AXL_E_STATE` once the key has been used. Reserve 24 kB of stack where
  the hybrid handshake runs (`c/README.md`).
- Tokens: an `nce` longer than 32 bytes is refused, in Python and C (tokens issued by AXL use 12).
- A pre-shared key of the wrong type or length is refused when the handshake object is made; the
  bridge warns about a key file that other users can read.
- `bench/results.json` (`security`) and `python -m axl.security` show the cost of reopening and
  whether a mode is in the C core.
- SPEC §8: the beacon is 16 bytes (was 3), `hello` is the default over sound, and the open question
  about anonymous `NN` is settled: allowed, but without capability tokens.
- Results through `McpGateway`: text values inside `res.data` and the text of errors are now
  `{"$untrusted": ...}` (`mark_data=False` restores plain structured data for your own server).
  `A2aGateway` returns `task_id` and `context_id` marked untrusted; pass them back as they are.
- `IdemStore(per_principal=, max_principals=)`; `get(peer, key)`, `put(principal, peer, key, ...)`.
- `link.Server`: `idle_timeout` defaults to 300 s and `max_per_address` to 32; `Connection.request`
  has one deadline for the whole exchange and closes the connection when it passes.
- `A2aServer(max_tasks=256)` is now per bearer key.
- C: `AXL_MAX_SORT` default 32 (was 64); `axl_token_issue` builds the token in the caller's buffer;
  new `axl_seq_accept`; `axl_hs_fixed_ephemeral` can be compiled out with `-DAXL_NO_TEST_HOOKS`.

## [0.5.0] - 2026-12-19

### Added
- **Security modes, chosen by the user** (SPEC §5.5): `classic`, `hybrid` and the new `pq`
  (post-quantum). `link.connect`/`serve` and the bridge commands take `security=`/`--security`;
  nothing is negotiated on the wire. `python -m axl.security` compares the three modes on the
  user's machine and gives advice for a stated case, in English, Dutch and French.
- **Post-quantum handshake**: patterns `pqNN`, `pqXX`, `pqIK`, `pqKK` after PQNoise, with
  ML-KEM-1024 (FIPS 203) for ephemeral and static keys (`noise.KemKeyPair`); no elliptic curve.
  Checked byte for byte against the independent Rust library `clatter` (`interop/clatter`, CI job
  `pq-interop`).
- **Post-quantum signatures** (SPEC §5.6): ML-DSA-87 (FIPS 204) next to Ed25519 on `hello`
  (`ext.pqk`, `ext.pqs`) and on capability tokens (`pqk`, `apq`, `pqs`); required on `pq` channels,
  optional elsewhere (`require_pq`). `token.PQSigner`, `pq_id`; `keygen` makes the keys, `issue
  --holder-pq`, `expose-mcp --owner-pq`, pins as `ed25519_pub+pq_id`.
- Scenario 13: the same filing in all three modes (87 checks in 13 scenarios).
- Sentence form (`explain`) in French; website and guides in French next to English and Dutch.
- Guides: `docs/security-modes.md`, `docs/beveiligingsmodi.md`, `docs/modes-de-securite.md`,
  `docs/pourquoi-axl.md`.

### Security
- Internal AI-assisted audit of the post-quantum code
  (`docs/audits/2026-12-19-post-quantum-audit.md`): 6 findings, all fixed with regression tests.
  A responder in a `pq` pattern cannot send before the initiator has proven its static key; token
  signatures are checked once per connection (a large `discover` with post-quantum chains took
  430 ms of CPU, now 57 ms); pins must be 32 bytes; the Rust test peer no longer pulls in
  unmaintained packages; the command line accepts keys that start with `-` (one in 64 does).
- Internal AI-assisted audit of v0.4.0 (`docs/audits/2026-12-19-internal-audit.md`): 17 findings,
  15 fixed with regression tests (`python/tests/test_audit_2026_12_19.py`, `test_audit_2026_12_19`
  in `c/tests/test_axl.c`). Notable: datagram mode can no longer repeat nonces (C and Python),
  `meta.idem` is now truly exactly-once, plan results cannot amplify memory, approval text escapes
  terminal control characters, the A2A client refuses redirects and cross-origin endpoints, the
  A2A Agent Card lists skills only to authenticated callers.
- New CI: libFuzzer targets (`c/fuzz/`), ASan/UBSan/MSan, cppcheck, clang-tidy, GCC `-fanalyzer`,
  Bandit, pip-audit, CodeQL and OpenSSF Scorecard.

### Added
- Twelve real-life scenarios run end to end (`python/examples/scenarios.py`, `docs/scenarios.md`,
  `python/tests/test_scenarios.py`, `site/scenarios.json`, 80 checks): bank reconciliation, payment
  run with a poisoned invoice, shelf labels, charging points under a peak limit, cobot cell over a
  lossy link, GDPR access request, Home Assistant evening routine behind the MCP gateway, field
  sensors and a valve over LoRa, care-home night round, maintenance window on one machine, parcel
  locker, IT operations.
- The audit log records calls that `meta.idem` answered without running a tool (outcomes
  `replayed`, `conflict`, `denied`); with `log_args=False` the key is stored as a hash (SPEC §15.3).
- `DISCLAIMER.md` (English and Dutch): use at your own risk, no warranty, limitation of liability;
  linked from README, NOTICE, SECURITY and the website. Website status now names the internal audit.
- Post-quantum hybrid handshake (SPEC §5.5.1, `docs/post-quantum-2026-12-19.md`): Noise patterns
  `XXhfs`, `IKhfs`, `KKhfs`, `NNhfs` add ML-KEM-768 (FIPS 203) to X25519, in the Python reference,
  the TCP link and the bridge CLI (`--pattern XXhfs`). Optional extra `axl-proto[pq]`. Not in Nano.

### Changed
- `serve-mcp`/`approve` refuse `--peer` without an `@ed25519_pub` pin unless `--insecure-no-pin`.
- `A2aServer(public_skills=False)` by default; `A2aClient(allow_cross_origin=False)` by default.
- `link.Server` limits concurrent connections (default 256) and has an optional idle timeout.

### Added
- MCP bridge offers `<alias>__axl_plan` per device, so Claude and other MCP clients can send plans
  (with `dry` and `idem`); steps must be exposed, approved tools (SPEC §13, `docs/mcp-bridge.md`).
- Website: social preview image, sitemap, canonical link.

### Changed
- GitHub Actions in the website workflow moved to Node 24 versions.

## [0.4.0] — 2026-12-19

Re-evaluation against similar projects and from an AI model's point of view
(`docs/re-evaluation-2026-12-19.md`).

### Added
- Plans: a `call` to `axl.plan` runs several checked calls in one message, with references
  (`@step.field`, `@item`), `each` and `return` (SPEC §15.1, `python/axl/plan.py`).
- Dry runs (`meta.dry`), exactly-once calls (`meta.idem`, new error code `conflict`) and result
  projection (`meta.pick`) (SPEC §15.2–15.4).
- Model view of `discover` (`catalog_text`) and a sentence form of every message in English and
  Dutch (`explain`, `python -m axl.explain`) (SPEC §15.5–15.6).
- `bench/`: reproducible benchmark (tokens, time, bytes, handshake, sound) and SVG charts.
- `examples/plan_demo.py`: month-end bookkeeping in one plan.
- `docs/why-axl.md`, `docs/waarom-axl.md`: use cases with measured gains.
- `site/`: website for people and AIs (`llms.txt`, `llms-full.txt`), published with GitHub Pages.

### Changed
- Design principle 1: one data model, three forms (binary, JSON, sentence). New principle 7.
- `PRIMER.md` teaches plans, dry runs and idempotency keys (about 800 tokens).
- SPEC open questions moved to §16; added post-quantum handshake and plan conditions.

### Added
- C core (`c/`): portable C99, no malloc, Nano profile and up. Deterministic CBOR, message codec,
  Noise N/K/NN/KK/IK/XX with datagram mode, capability token verification and issuing, role-bound
  hello. Crypto from vendored Monocypher 4 and the BLAKE2 reference code.
- Byte-compatibility with `python/axl`: generated vectors, differential fuzzing via ctypes, live handshakes.
- Fortran 2008 binding (`c/fortran`), assembly hot paths for x86-64, AArch64, RISC-V 64 and Cortex-M3+.
- CI for Linux (x86-64, ARM64), macOS, Windows (MSVC x64/ARM64, MinGW), QEMU cross targets
  (RISC-V, ARMv7, i686, ppc64le, s390x, Cortex-M4/M0) and ESP32 builds.
- A2A ⇄ AXL bridge (`python/axl/a2a.py`, `docs/a2a-bridge.md`, SPEC §14): A2A v1.0 JSON-RPC client,
  gateway (A2A skills as AXL tools) and server (AXL tools as an A2A agent with Agent Card). Interop
  tests with the official `a2a-sdk` 1.4.1 in both directions; CI workflow `a2a.yml`.

### Changed
- Nano profile flash target raised from 32 kB to 48 kB (measured: 38 kB on Cortex-M4).

## [0.3.0] — 2026-12-19

### Security
- `discover` and `describe` now require a capability and list only the tools it covers
  (ops `call`, `discover` or `describe`). Public tools are opt-in (`public=True`). A `call` without
  rights is answered `denied` before the tool is looked up, so tool names do not leak.
- Approval by a person before first use is now the default (`Pins(tofu=False)`); trust on first use
  needs `--tofu`. New command `python -m axl.bridge approve` to review and approve tools; running
  gateways and bridges pick up new approvals without a restart.
- SPEC §5.1, §5.4, §6 and §13 updated accordingly.

### Changed (breaking)
- `discover` without `cap` returns `denied` (or only public items). `--strict` is replaced by `--tofu`.

## [0.2.0] — 2026-12-19

### Added
- MCP ⇄ AXL bridge (`axl.bridge`): MCP servers as AXL tools (`McpGateway`) and AXL devices as MCP
  tools (`DeviceBridge`), with capability checks, JSON Schema validation, description pinning
  against rug pulls, untrusted-text wrapping and a hash-chained audit log. Command line:
  `python -m axl.bridge keygen | issue | expose-mcp | serve-mcp | audit-verify`. See docs/mcp-bridge.md.
- Schema mini-notation parser and JSON Schema 2020-12 mapping with a stdlib validator (`axl.schema`).
- Minimal MCP client and server over stdio (`axl.mcp`), MCP 2024-11-05 to 2026-07-28, tested
  against the official MCP Python SDK.
- AXL over TCP: handshake, mutual hello, request/reply, threaded server (`axl.link`).
- Demo: Belgian bookkeeping MCP server and robot arm (`examples/mcp_bridge_demo.py`).
- SPEC: notation table (§4), MCP bridge rules (§13).

### Fixed
- PRIMER.md was emptied by accident in 0.1.1; restored and extended with the schema notation.

## [0.1.1] — 2026-12-19

### Security
- Fixed 15 findings of the first security review, see [docs/security-review-2026-12-19.md](docs/security-review-2026-12-19.md).
- `hello` is now role-bound and tied to the Noise static key (no reflection, no MITM relay).
- Datagram mode for UDP and other lossy links: explicit 8-byte counter and replay window.
- Early data (0-RTT) limited to `hello` and `discover`.
- Capability tokens: schema validation, optional device binding `rsc`, random nonce `nce`.

### Changed
- Text form is strictly lossless: `~` escape for keys starting with `$` or `~`, whole-second times, finite floats only.
- Profile limits: Nano 512 B, Core and Full 65519 B.

## [0.1.0] — 2026-12-18

### Added
- Specification v0.1, primer for LLMs, Python reference implementation (CBOR, message codec,
  Noise NN/KK/IK/XX/N/K, capability tokens, sessions), lamp demo.
