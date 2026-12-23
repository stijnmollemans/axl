# First steps with Volmandaat, for people who use an AI assistant

This guide is for you if you let an assistant such as Claude work along at the office, in the
shop or at home, and you want to know what Volmandaat does for you. You do not need to be able to program
to read it. If you build things, the [quickstart for developers](quickstart.md) is the better start.
[Nederlands](eerste-stappen.md) · [Français](premiers-pas.md)

## What Volmandaat is, in three sentences

An assistant that really does something for you, such as booking an invoice, turning the heating
down or preparing a payment, has to talk to a program or a device to do it. Volmandaat is the language
for that conversation. It is always encrypted, and the device or program checks for itself whether
the assistant may do what it asks.

## What you notice

| You want | How it goes with Volmandaat |
| --- | --- |
| The assistant to do no more than you allow | You give it a right with limits, for example "book invoices up to 5,000 euro, until tonight". Anything outside is refused by the device or program itself, also when the assistant makes a mistake or is misled. |
| To see first what is going to happen | You get the request as an ordinary sentence, for example "Call ledger.book with nr = 2026-0412, amount = 1210.0, vat_rate = 21 (at most once)". The sentence is made from the message itself, so what you approve is what is sent. A trial run checks everything without carrying anything out. |
| Nothing to happen twice | If the connection drops and the assistant tries again, the booking or payment is still carried out once. |
| A second pair of eyes for large amounts | Above a threshold you choose, a second person has to sign that one exact request. |
| A ceiling for the whole day | A budget counts across all requests together, for example at most 5,000 euro a day or 200 ml a night. |
| Proof afterwards | The device signs a receipt. Anyone can check it later, without having to trust or reach the device. |
| To stop a right at once | Laptop stolen or employee gone: one signed message withdraws the right, together with everything that was passed on from it. |
| Nobody to read along | Every conversation is encrypted and both sides prove who they are. For data that must stay secret for years you choose the hybrid or post-quantum protection. |

## Is this for you today?

Honestly: Volmandaat is experimental. It is an open language with a working reference, not a finished
product.

- There is an [app](../app/README.md) that shows Volmandaat and lets you try it. Connecting an assistant
  to a real device is another matter: someone with some technical knowledge has to set that up.
- Devices are not sold with Volmandaat today. In practice it runs through a bridge: your assistant talks
  to the bridge as to any other connector, and the bridge speaks Volmandaat to the device or program.
  For old equipment and cars there is an adapter.
- The tested cases from practice run against simulated systems (bank, ledger, lamp, pump).
  The messages, the rights, the encryption and the logs are real.
- The security reviews were done internally, with the help of AI. There is no independent
  external audit yet. So do not use Volmandaat where a mistake puts people in danger, and read the
  [disclaimer](../DISCLAIMER.md): you use it at your own risk.

Volmandaat is free and open source. There is no subscription and no company that sees your data:
everything runs on your own devices.

## See it for yourself, in five minutes

The simplest way is the app: [download it](https://stijnmollemans.github.io/volmandaat/?lang=en#download) for Windows, macOS or Linux,
install it like any other program and pick one of the 13 jobs from daily work. The files are not signed with a paid
certificate, so Windows and macOS warn at the first start; the download page says what to choose.

Or use Python (version 3.10 or newer, free at [python.org](https://www.python.org/downloads/)):
open a command window (Windows: "Terminal" or "PowerShell"; Mac: "Terminal") and type these two
lines:

```
pip install "https://github.com/stijnmollemans/volmandaat/archive/refs/heads/main.zip#subdirectory=python"
python -m volmandaat demo
```

You then see a short story that really happens on your computer: you give an assistant the right
to control a lamp up to 60 %, the lamp carries out 40 % and refuses 90 %, a trial run follows, the
lamp signs a receipt, a stranger with a copied right is refused, and after you withdraw the right
nothing happens any more. The lamp is a stand-in; the keys, the encryption and the checks are real.

To remove it again: uninstall Volmandaat like any other program, or `pip uninstall volmandaat`.

## How to use it with your own assistant

These are the four steps. The technical detail, with the exact commands, is in the guide to the
[MCP bridge](mcp-bridge.md); hand that to whoever sets it up for you.

1. **Make keys.** You as the owner, the assistant and every device or program each get a key of
   their own. Keep your owner key the way you keep a bank card: whoever has it can hand out rights.
2. **Approve what the assistant gets to see.** You go through the list of actions (for example
   "create invoice", "read balance") and approve them one by one. If the description of an action
   changes later, it is blocked until you approve it again.
3. **Give a right.** You decide what, up to which limit, on which device and for how long. Start
   small and short: a right of eight hours that only reads is a good beginning.
4. **Connect the assistant.** In Claude Desktop that is one block of settings that points to the
   bridge. After that you simply ask for what you want, in your own words.

## When the assistant says something did not work

| The assistant reports | What it means | What you do |
| --- | --- | --- |
| refused (`denied`) | The request is outside the right: an amount that is too high, another device, or the right has ended. | Nothing, if that was the intention. Otherwise give a wider or a new right. |
| approval needed (`approval_required`) | A second person has to sign this exact request. | Read the sentence and let the named person sign. |
| budget used up (`over_budget`) | The ceiling on the number or the amount has been reached. | Wait for the next day or month if the right has a budget per period, or give a new one. |
| withdrawn (`revoked`) | The right was stopped. | Give a new right if the assistant may continue. |
| changed (`changed`) | An action looks different from when you approved it. | Look at what changed and approve again, or do not. |
| unavailable (`unavailable`) | The device did not answer or could not save its count. The outcome is unknown. | Let the assistant try again: thanks to the "at most once" key nothing happens twice. |

## Words you will meet

| Word | Meaning |
| --- | --- |
| Agent | An AI assistant that carries out steps itself, and does not only answer. |
| Right (capability, token) | A signed note from the owner: who may do what, up to which limit, on which device, until when. |
| Device | Everything at the other end: a lamp, a robot, but also a bookkeeping package or a website. |
| Bridge (gateway) | The program that translates between your assistant and a device. |
| Plan | One message with a whole series of steps, for example booking fifty invoices. Faster and cheaper than fifty separate questions. |
| Trial run (dry run) | Checking everything without carrying anything out. |
| Receipt | Proof, signed by the device, of what happened. |
| Handshake | The first moment of a connection, in which both sides exchange keys. |
| Hybrid, post-quantum | Two security modes that also hold against the quantum computers of later. Explained in [security modes](security-modes.md). |
| Log (audit log) | The list of everything that was asked, carried out and refused. Tampering afterwards shows. |

## Read on

- [Why Volmandaat](why-volmandaat.md): use cases in bookkeeping, retail, robotics and legal work, with measurements
- [Certainty around one action](certainty.md): budget, second signature, withdrawal, receipt
- [The tested cases from practice](scenarios.md)
- [The website](https://stijnmollemans.github.io/volmandaat/?lang=en)
