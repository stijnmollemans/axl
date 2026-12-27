# Plan: approve on your telephone, and a first try at the bank

From [spec.md](spec.md).

## Files

| File | Change |
| --- | --- |
| `python/volmandaat/phone.py`, `qr.py` | new |
| `site/phone/` | new: the page, its script and its style |
| `python/volmandaat/office.py`, `officeview.py` | cards, answers by telephone, the trial file, the statements |
| `python/volmandaat/app.py`, `app.html`, `apptext.py` | link and remove a telephone, the table of statements |
| `python/tests/test_phone.py`, `test_qr.py`, `test_own_office.py` | new and changed |
| guides, site, CHANGELOG | text in three languages |

## Steps

1. The seal, the linking and the check of a signature, with a telephone made in Python for the tests.
2. The relay, tried against the real ntfy server program on this computer.
3. The page, walked through in a browser with a virtual passkey.
4. The window, the statements and the trial file.
5. Guides, site, changelog; every command of CLAUDE.md.

## Risks

- A forged approval. Tests change each part of a true answer and expect a refusal.
- Somebody else links a telephone. It needs the digits typed in the window, and those need the key.
- **It happened:** the real ntfy.sh refuses the page (see the intent). A copy of a service proves nothing about its rules.
- The free service stops or limits the office. The window keeps working and says that the telephone cannot be reached.

## Proof

- `python -m pytest -q tests/test_phone.py tests/test_qr.py tests/test_own_office.py tests/test_app.py`: all pass.
- `python -m volmandaat app --selftest -` still passes, without the internet.
