# How a change is reviewed

For a person and for an AI reviewer alike. A review finds problems; it does not approve or block
by itself. Stijn Mollemans decides what merges.

## Three passes

1. **Bugs.** Does the change do what its `plan.md` or description says, also at the edges: an
   empty value, the largest size a profile allows, a closed connection, a retry?
2. **Security.** Can a stranger, a peer with a narrower right or a forged message get further than
   before? Is every comparison of secrets constant-time, every length checked before use, every
   text from outside still marked `$untrusted`?
3. **Agreement.** Does the code match SPEC.md, the intent and the rules in CLAUDE.md? Do Python
   and the C core still produce the same bytes?

## Important

Report as important, always, anything that:

- changes bytes on the wire without a SPEC.md change and new test vectors
- weakens a check: a signature, a limit, a budget, a pin, the replay window, an approval
- leaks a key, a capability or a message in a log, an error text or a test fixture
- fixes a security problem without a test that failed before the fix
- adds a mandatory dependency, or edits vendored code in `c/third_party`
- states a number or a claim in public text that no test or measurement backs
- removes or moves the credit in NOTICE

Everything else is a nit. Give at most five nits per review, the most useful ones.

## Leave out

- `c/third_party`, and generated files: `c/tests/vectors.h`, `site/*.json`, `site/primer.txt`,
  `python/volmandaat/primer.txt`, `site/llms-full.txt`, the charts in `docs/img` and `site/img`
- what CI already decides: compiler warnings, cppcheck, clang-tidy, bandit, sanitizers, fuzzing
- style, unless it hides a bug
