# Contributing to AXL

Thank you for helping. AXL was originated by Stijn Mollemans; contributions of all sizes are welcome.

## Ground rules

1. **Credit stays.** Keep the NOTICE file and the originator credit in every copy and derivative.
2. **Spec first.** A change to the wire format, verbs, security or bindings starts as an issue with
   the label `spec`, and lands in SPEC.md together with the code and tests.
3. **Every implementation stays byte-compatible.** Python is the reference. Other languages must pass
   the same test vectors.
4. **Security changes need a test** that fails before the fix and passes after it.
5. **No new mandatory dependencies.** AXL needs only a CBOR codec, X25519, Ed25519,
   ChaCha20-Poly1305 and BLAKE2s.

## Development

```sh
cd python
pip install -e ".[test]"
python -m pytest -q
```

## Pull requests

- One topic per pull request, with a clear description and linked issue.
- Tests pass locally and in CI.
- Update SPEC.md, PRIMER.md and CHANGELOG.md when behaviour changes.
- Sign your commits off (`git commit -s`) to confirm the
  [Developer Certificate of Origin](https://developercertificate.org/).

## Licensing of contributions

Code contributions are licensed under Apache-2.0 and specification text under CC BY 4.0, the same
as the project (inbound = outbound).

## Reporting security problems

Never in a public issue. See [SECURITY.md](SECURITY.md).
