# Spec: a clear error when the two ends use different security modes

From [intent.md](intent.md). Checked against the skills `security-change` and `public-claims`;
`wire-change` does not apply because no byte changes.

## Behaviour

1. When the full handshake inside `link.connect` ends with `NoiseError("truncated handshake
   message")`, `NoiseError("decryption failed")` or `LinkError("connection closed")`, the error
   that reaches the caller has the same type and this text:

   `<original text>: the handshake did not complete. The usual cause is two ends set to
   different security modes or patterns: this end uses mode '<mode>' (pattern <pattern>), the
   other end must use the same, and nothing is negotiated on the wire. See
   docs/security-modes.md.`

2. `<mode>` is `classic`, `hybrid` or `pq`; `<pattern>` is the resolved pattern name, as
   `Handshake` receives it.
3. The original exception is kept as `__cause__`.
4. Every other failure is passed on unchanged: a pinned static key that does not match, a
   refused identity in `hello`, a timeout, an operating-system error. Their cause is known or
   is not the mode.
5. A channel that is reopened with a ticket is not touched: when reopening fails, `connect`
   already falls back to the full handshake, and rule 1 applies to that one.
6. All nine combinations of the three modes behave as follows: the three equal pairs connect;
   the six unequal pairs raise an error with the text of rule 1 that names this end's own mode.

## Out of scope

- The listening side. `Server` closes the connection without a reason and prints nothing,
  because anyone who can reach the port can trigger this. That stays.
- Detecting the other end's mode. The initiator cannot know it without negotiation; the text
  says what this end uses and what must match, not what the other end has.
- The C core and the wire format.

## Concerns raised by the skills

- security-change rule 4 (a stranger learns nothing): holds, the text is raised locally to the
  caller of `connect` and is never sent.
- security-change rule 2 (never loosen a check): holds, no check changes; the same failures
  still fail.
- public-claims rule 1: the quickstart row is reworded, no number or claim is added.
