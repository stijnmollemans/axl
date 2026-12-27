# First steps with Volmandaat

This guide is for you if an assistant such as Claude helps you at the office, in the shop or at home. You do
not have to be able to program. If you are a developer, read the [quickstart](quickstart.md).
[Nederlands](eerste-stappen.md) · [Français](premiers-pas.md)

## What is Volmandaat?

Say an assistant books an invoice for you, turns the heating down or prepares a payment. It then has to talk
to a program or a device. Volmandaat is the language they use for that. Everything they send is encrypted,
and the program or device checks for itself whether the assistant may do what it asks.

## What do you notice?

| You want | How it goes |
| --- | --- |
| The assistant may do no more than you allow | You give it a right with limits, for example "book invoices up to 5,000 euro, until tonight". If it asks for more, the program or device refuses. That also holds when the assistant makes a mistake or somebody fools it. |
| To see first what is going to happen | You read the request as an ordinary sentence, for example "Call ledger.book with nr = 2026-0412, amount = 1210.0, vat_rate = 21 (at most once)". That sentence is made from the message itself. You can also ask for a trial run. Everything is then checked and nothing is carried out. |
| Nothing may happen twice | If the connection drops and the assistant tries again, the invoice is still booked or paid only once. |
| Somebody else has to look at large amounts | You choose a limit. Above it, a second person has to sign that one request. |
| A maximum for the whole day | You set a budget for all requests together, for example 5,000 euro a day or 200 ml a night. |
| To prove afterwards what happened | The device signs a receipt. Anyone can check it later, also without a connection to the device. |
| To stop a right at once | If a laptop is stolen or somebody leaves, you withdraw the right with one signed message. Everything that was passed on from that right stops too. |
| Nobody may read along | Every conversation is encrypted and both sides prove who they are. If data has to stay secret for years, you choose the hybrid or the post-quantum protection. |

## Can you use it today?

You can try it. Volmandaat is still experimental and there is no finished product yet.

- The [app](../app/README.md) has examples you can try. In
  [My office](own-office.md) you work with your own client files. To connect your assistant to another program or
  device, you need someone with some technical knowledge.
- You cannot buy devices with Volmandaat in them yet. Your assistant talks to a bridge, as it does with any
  other connector, and the bridge talks to the program or device. For old equipment and cars there is an
  adapter.
- We test with a simulated bank, ledger, lamp and pump. The messages, the rights, the encryption and the
  logs are real.
- We checked the security ourselves, with the help of AI. There has been no independent audit yet. So do not
  use Volmandaat where a mistake can put people in danger. You use it at your own risk, please read the
  [disclaimer](../DISCLAIMER.md).

Volmandaat is free and open source. There is no subscription. It runs on your own devices, so your data does
not pass through us.

## Try it in five minutes

The app is the easiest way. [Download it](https://stijnmollemans.github.io/axl/?lang=en#download) for Windows,
macOS or Linux, install it like any other program and pick one of the 13 jobs. We have no paid certificate for
the files, so Windows and macOS show a warning at the first start. The download page says what to choose.

You can also use Python 3.10 or newer, free at [python.org](https://www.python.org/downloads/). Open a command
window (on Windows it is called "Terminal" or "PowerShell", on a Mac "Terminal") and type these two lines:

```
pip install "https://github.com/stijnmollemans/axl/archive/refs/heads/main.zip#subdirectory=python"
python -m volmandaat demo
```

You give an assistant the right to set a lamp to at most 60 %. The lamp does 40 % and refuses 90 %. Then there
is a trial run, and the lamp signs a receipt. Somebody who copied the right is refused. When you withdraw the
right, the lamp does nothing any more. The lamp is simulated. The keys, the encryption and the checks are real.

Do you want to remove Volmandaat? Uninstall the app like any other program, or type `pip uninstall volmandaat`.

## Using it with your own assistant

There are four steps. The commands are in the guide to the [MCP bridge](mcp-bridge.md). Give that to whoever
sets it up for you.

1. **Make keys.** You, the assistant and every program or device each get a key. Keep your own key as you
   would keep a bank card, because whoever has it can hand out rights.
2. **Choose what the assistant gets to see.** You get a list of actions, such as "create invoice" or "read
   balance", and approve them one by one. If the description of an action changes later, it is blocked until
   you approve it again.
3. **Give a right.** You decide what it may do, up to which limit, on which device and for how long. Start
   small, for example with a right that lasts eight hours and can only read.
4. **Connect the assistant.** In Claude Desktop you add one block to the settings. After that you just ask for
   what you need.

## When the assistant says something did not work

| The assistant reports | What happened | What you do |
| --- | --- | --- |
| refused (`denied`) | The request is outside the right. The amount is too high, it is another device, or the right has ended. | If that is what you wanted, you do nothing. Otherwise give a wider or a new right. |
| approval needed (`approval_required`) | A second person has to sign this request. | Read the sentence and have that person sign. |
| budget used up (`over_budget`) | The maximum number or amount has been reached. | If the right has a budget per day or month, wait for the next one. Otherwise give a new right. |
| withdrawn (`revoked`) | The right was stopped. | If the assistant may go on, give it a new right. |
| changed (`changed`) | An action looks different from when you approved it. | Look at what changed. If it is fine, approve it again. |
| unavailable (`unavailable`) | The device did not answer or could not save its count. We do not know whether the request was carried out. | Let the assistant try again. It sends the same key, so nothing happens twice. |

## Words you will come across

| Word | Meaning |
| --- | --- |
| Agent | An AI assistant that carries out steps itself. |
| Right (capability, token) | A note that the owner signs: who may do what, up to which limit, on which device and until when. |
| Device | Everything at the other end. That can be a lamp or a robot, but also a bookkeeping package or a website. |
| Bridge (gateway) | The program that translates between your assistant and a device. |
| Plan | One message with a whole series of steps, for example booking fifty invoices. |
| Trial run (dry run) | Checking everything without carrying anything out. |
| Receipt | Proof of what happened, signed by the device. |
| Handshake | The start of a connection, when both sides exchange keys. |
| Hybrid, post-quantum | Two ways of protecting a connection that are also made to withstand future quantum computers. See [security modes](security-modes.md). |
| Log (audit log) | The list of everything that was asked, done and refused. If somebody changes it later, that shows. |

## Read on

- [Why Volmandaat](why-volmandaat.md): examples from bookkeeping, shops, warehouses and legal work, with measurements
- [Budget, second signature, withdrawal and receipt](certainty.md)
- [All tested cases](scenarios.md)
- [The website](https://stijnmollemans.github.io/axl/?lang=en)
