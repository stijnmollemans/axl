# Answering what an assistant asks

Nederlands: [persoon.md](persoon.md). Français : [personne.md](personne.md). Specification:
[SPEC §7.2](../SPEC.md). Why: [intent 0008](intents/0008-the-person-decides/intent.md). Experimental
in 1.0: it may still change. The audits are internal and AI-assisted. Use at your own risk: [DISCLAIMER.md](../DISCLAIMER.md).

An assistant may do a lot on its own. For the rest it has to ask you, and the device waits for your
signature. The question arrives on a page on your own computer.

```sh
pip install "https://github.com/stijnmollemans/axl/archive/refs/heads/main.zip#subdirectory=python"
python -m volmandaat person demo
```

Open the address it prints. An assistant wants a markdown and a payment. The bank and the shelf are
imitated. The keys, the channel and your signature are real.

![A question on the screen](img/person-en.png)

## What you can answer

| You say | What happens |
| --- | --- |
| **Yes** | You sign exactly this call, for ten minutes and for one time |
| **Yes, with my change** | You type 25 instead of 40. The device does 25, and the assistant is told |
| **No**, with a reason if you like | Nothing happens. The no is signed as well |
| Nothing | Nothing happens. The question ends |

## What the screen does for you

- **You see the call itself**, every value of it. The assistant's reason stands apart, marked as not
  checked.
- **New things stand out**: a name you never approved, an amount higher than ever, text with hidden
  characters or with letters of another alphabet.
- **A new account number you compare yourself.** Its last four characters are hidden. You type them
  from your own file or contract and never from the message. In the scenario the forged invoice
  fails at that point.
- **You set the number of questions.** After 40 questions, for example, the right to ask ends. An
  assistant cannot pass it on to another one.
- **Stop** refuses every question of an assistant, holds back a yes it had not collected yet, and
  withdraws the rights you gave it, on the devices themselves.
- **One click answers one question.** When a question closes and the next one moves up, its buttons
  wait a second.
- **An overview of the day**: what was asked, what you answered, and how fast your yes came.

## Your own screen

1. Make a key: `python -m volmandaat.bridge keygen me.key`. Its `ed25519_pub` is the approver.
2. Give the assistant a right that needs you:
   `python -m volmandaat.bridge issue --owner me.key --holder <assistant> --rsc <device> --target bank.pay --approver <you> --free eur=0:500`.
   A colleague who may sign when you are away: `--deputy <key>`, at most three. Two of you must sign:
   `--signatures 2`. The assistant's software then asks one after the other and stops at the first no.
3. Write `person.json`:

```json
{"key": "me.key", "listen": "127.0.0.1:7420", "lang": "en",
 "assistants": {"Claude": "<key>"},
 "devices": {"Bank": {"key": "<key>", "address": "bank.local:7400"}},
 "rights": [{"assistant": "Claude", "device": "Bank", "token": "bank.tok"}],
 "phrases": {"bank.pay": "Pay {eur} euro to {to_name}, account {iban}"}}
```

4. Let it ask: `python -m volmandaat person allow --config person.json --assistant Claude --questions 40 --days 7`
   prints two rights, one to ask and one to collect the answers.
5. Start: `python -m volmandaat person run --config person.json`.

**With Claude or another MCP client** the bridge asks for you. Add your screen as a peer and name
it:
`python -m volmandaat.bridge serve-mcp ... --peer me=127.0.0.1:7420@<you> --token me=ask.tok --token me=answer.tok --person me`.
Claude makes one ordinary call. It learns the outcome and never holds a signature. When you need
longer than 50 seconds, it is told that the question is waiting. When it makes the same call later,
it goes on from there.

In Python: `volmandaat.person.signed_call` does the same for your own agent.

## What it does not do

- **It does not protect a computer that someone else controls.** Whoever can read `me.key` can sign.
  Run the screen on a computer or an account that the assistant cannot reach.
- It cannot see where you looked up the number. If you copy it from the same false mail, it matches.
  An assistant can also put a hint in a value that you do see ("ends in 67, then 69").
- A no from you does not bind your deputy. Both answers are in the logs.
- One question is one call. No telephone app and no notification outside the page yet.
- The log on your computer holds what you approved, with names and amounts. Keep it as safe as your
  other papers.
- It was tested by scripts, not yet with people at work.
