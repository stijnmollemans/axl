# Plan: AXL becomes Volmandaat

From [spec.md](spec.md).

## Files

| File | Change |
| --- | --- |
| `python/volmandaat` (was `python/axl`), tests, examples | the name |
| `app`, `.github/workflows` | programs, installers, paths |
| `site`, `README.md`, `docs`, `bench/charts.py` | the name, and an opening for offices |
| `SPEC.md`, `CLAUDE.md` | which names never change |

## Steps

1. Rename by rule, with the names of the format left out.
2. Compare the bytes: frozen messages, test vectors, the C tests.
3. Rewrite the opening of the README and the site in three languages. Make the pictures again.

## Risks

- A string that both ends sign gets renamed. The frozen messages and the vectors would then fail.
- The download links on the site point at the new file names. They work once the app workflow has run on main.

## Proof

- The commands in the table of `CLAUDE.md`.
- `c/tests/vectors.h` differs from the version before in its first comment only.
- The workflow "App and installers" builds, installs and removes the app on each system.
