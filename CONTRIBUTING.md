# Contributing to Volmandaat

Thank you for helping. Volmandaat was originated by Stijn Mollemans; contributions of all sizes are welcome.

## Ground rules

1. **Credit stays.** Keep the NOTICE file and the originator credit in every copy and derivative.
2. **Spec first.** A change to the wire format, verbs, security or bindings starts as an issue with
   the label `spec`, and lands in SPEC.md together with the code and tests.
3. **Every implementation stays byte-compatible.** Python is the reference. Other languages must pass
   the same test vectors.
4. **New behaviour comes with tests** in the automated test suite. A security change needs a test
   that fails before the fix and passes after it.
5. **No new mandatory dependencies.** Volmandaat needs only a CBOR codec, X25519, Ed25519,
   ChaCha20-Poly1305 and BLAKE2s.

## Reporting a bug or asking for something

Use the [issue forms](https://github.com/stijnmollemans/volmandaat/issues/new/choose). A bug report needs the
version or commit, what you did, what you expected and what happened. A security problem never goes
in an issue: see [SECURITY.md](SECURITY.md).

## Development

```sh
cd python
pip install -e ".[test]"
python -m pytest -q        # the Python reference
make -C ../c test          # the C core
```

## How a change is made, by a person or by an AI agent

Anything larger than a fix starts as a short intent in [`docs/intents`](docs/intents/README.md),
then a spec and a plan. The whole way of working, what an agent may do by itself and where a
person decides, is in [docs/sdlc.md](docs/sdlc.md). An AI agent reads [CLAUDE.md](CLAUDE.md)
first; a review follows [REVIEW.md](REVIEW.md).

## Pull requests

- One topic per pull request, with a clear description and linked issue.
- New behaviour has tests, and all tests pass locally and in CI.
- Update SPEC.md, PRIMER.md and CHANGELOG.md when behaviour changes.
- Sign your commits off (`git commit -s`) to confirm the
  [Developer Certificate of Origin](https://developercertificate.org/).

## Licensing of contributions

Code contributions are licensed under Apache-2.0 and specification text under CC BY 4.0, the same
as the project (inbound = outbound).
