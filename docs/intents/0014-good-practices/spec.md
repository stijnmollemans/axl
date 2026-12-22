# Specification: good practices

- `CODE_OF_CONDUCT.md` is the full text of the Contributor Covenant 2.1, with the private reporting form
  as contact.
- `CONTRIBUTING.md` says how to report a bug and that new behaviour comes with tests.
- `SECURITY.md` names the version that is supported now.
- `.bestpractices.json` answers 65 of the 67 criteria of the passing badge. The site bestpractices.dev reads the file
  and shows the answers as proposals; the maintainer accepts them. The two others ask what the main
  developer knows about secure design and common errors, so the maintainer answers them.
- `python sdlc/check.py` fails when an answer has an unknown value, no justification, or a link to a file
  that is gone.
- `publish.yml` starts only by hand, on `main`, with the version typed in. It builds the package with the
  licence and `NOTICE` inside, installs and runs it, and uploads it through trusted publishing: no
  password or token is stored. Without the registration on PyPI the upload is refused.
- The gate stops an agent that tries to start `publish.yml`.

Out of this change: settings of the repository, accounts, a second reviewer.
