# The person decides, the device enforces: AXL 1.0

Author: Stijn Mollemans (asked on 2026-12-22; written down by Claude)
Status: built

## Problem

Stijn wants version 1, with a fresh look at use cases, security and AXL as the bridge between an
AI and the person who decides. Three things stood in the way:

- **The question had nowhere to go.** Since v0.7 a device can demand a person's signature on one
  exact call. But that person had no screen to receive the question on, and could only sign with a
  few lines of Python. The manager in our own examples was a function call.
- **Asking more does not mean deciding more.** Anthropic wrote about its coding agent that "in
  practice users accept 93% of them anyway"
  ([source](https://anthropic.com/engineering/claude-code-auto-mode)). A question that is always
  answered yes protects nobody. One example: an invoice with another account number. The advice of
  Febelfin is to check a new number with the supplier through a contact you already had
  ([source](https://febelfin.be/en/themes/fraud-security/online-fraudevormen/invoice-fraud)). A
  screen with a yes button does not make anyone do that.
- **"Version 1" promised nothing.** The text form accepted messages it should refuse, and nowhere
  did it say what is fixed and what is an experiment.

## Outcome

A person has a page on their own computer where a question arrives in plain words. They say yes, no,
or yes to something else, and the device acts on that signature only. The person sets how many
questions an assistant may ask. A new account number is compared with a source of their own. One
button stops an assistant. AXL 1.0 says which parts no longer change.

## Who and what it touches

- Anyone who lets an assistant act: a shopkeeper, a manager, an office, someone at home.
- New: `python/axl/person.py`, the command `axl person`, three scenarios, a guide in three languages.
- The wire format: yes. Approval rules get `or` (deputies); the text form gets stricter. SPEC.md and
  the C core change together with Python.
- The MCP bridge: Claude makes one ordinary call; the bridge asks the person.

## Constraints

- No new mandatory dependency, no new kind of signature, no new verb.
- A right made for 1.0 never becomes wider on an older device.
- Silence is never a yes. What is not shown is not signed.
- 1.0 is first a release candidate: nobody has used the screen for real work yet.

## Open questions

- Does it help? Marks and retyping are built on the advice above. No test with people was done.
- A screen on a telephone, and a key that asks for a fingerprint at every yes.
- A refusal that binds every deputy.
