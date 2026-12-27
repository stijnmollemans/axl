# My office: work with your own client files

[Nederlands](eigen-kantoor.md) · [Français](mon-bureau.md)

The [app](../app/README.md) has a view called "My office". You make a file for each client there and drop
e-invoices and bank statements into it. Your assistant checks them and proposes bookings and payments. You
approve those proposals, and then there is a file for your bookkeeping or your bank.

Volmandaat is still experimental. Start with one client and look over the results. What does not work yet is
at the end.

## How to start

1. Open the app and choose "My office".
2. Fill in the name, the VAT number and the bank account of your client.
3. Import your suppliers from a CSV file of your bookkeeping. It needs a column with the VAT number and one
   with the IBAN. Every account in that file counts as checked by you, so look over the list first.
4. Drop e-invoices (`.xml`) and statements in CODA (`.cod`), the format of Belgian banks, into the window.

Without a list, the app holds back the first invoice of every supplier. You look up the account in a contract
or an older invoice and type its last four digits.

## What is held back

| On the invoice | What you see |
| --- | --- |
| The VAT number of another client | The invoice is addressed to another company |
| A supplier that is not on your list | This supplier is not on your list yet |
| A new account of a supplier you know | This account is not on your list. Call the supplier on a number you already had |
| A mistake in an amount, the VAT or a check digit | The calculation, with the right amount |

When you have checked such an invoice yourself, you can still have it booked. It can only be paid once the
account is on the list.

## Approving

A proposal is a list of 100 invoices at most. You untick what you do not want and approve the rest at once. The
app then checks every line again. If anything changed after the proposal, nothing happens and you see which
invoice it is about.

- After a booking there is a CSV file with one line for each VAT rate. You import it in your bookkeeping.
- After a payment there is a SEPA file (`pain.001.001.09`). You upload it at your bank and sign it there.
  Volmandaat pays nothing itself.
- An invoice is marked as paid when the payment is on a bank statement.

If you did not send a payment file to the bank after all, choose "take back". You can then have those invoices
paid again. An invoice that is in a payment file cannot go in a second one.

## Approving on your telephone

You can link one telephone, for example your iPhone or Android phone.

1. Choose "Link a telephone" on your computer and point the camera of the telephone at the code.
2. Press "Link" on the page that opens. The telephone makes a passkey and shows six digits.
3. Type those digits on your computer.

A new proposal is then also on that page, with every line. You untick what you do not want and approve with your
fingerprint, your face or the code of the telephone. Your computer checks every line again, as it does for the
button in the window. The file for your bank or bookkeeping is made on the computer.

- The window of Volmandaat has to stay open. When it is closed, your answer waits for at most twelve hours.
- For a message on your telephone you install the free app ntfy. The page tells you how. That message holds no
  names or amounts.
- The proposals travel sealed through the public service [ntfy.sh](https://ntfy.sh). It sees your internet address,
  when something is sent and how much, but not what it says. If you link no telephone, nothing is sent.
- Lost your telephone? Choose "Remove this telephone" in the window. It can then approve nothing.
- A telephone can copy its passkeys to your other devices, for example through iCloud. Those can approve too.

## Trying it at your bank

We have no account at your bank, so you do this part yourself. It costs one cent at most.

**The payment file**

1. Choose "Make the trial file" and fill in another account of the same client. The file is called
   `trial-<date>-<time>.xml` and holds one payment of 0.01 euro.
2. Upload it in your online banking, where payment files (SEPA, `pain.001`) go. Check that you see one payment, with
   the right name, account and day.
3. If that is right, the bank takes our files. You can sign the payment or delete it.
4. If the bank refuses the file, copy the text of the error and [tell us](https://github.com/stijnmollemans/axl/issues).
   Ask your bank which version of `pain.001` it takes. Ours is `pain.001.001.09`.

**The bank statement**

1. Ask your bank or your bookkeeping package for a statement in CODA (`.cod`) and drop it in the client file.
2. Under "Bank statements that were read" you see the opening balance, the closing balance and the number of
   movements. Put the PDF of the same statement next to it.
3. If everything is equal, the file was read correctly. If not, pass on the reason that is shown. Never send us the file
   itself, because it holds real names and accounts.

## Connecting Claude

Choose "Connect Claude on this computer" and restart the Claude app. Ask, for example: "Look at the new
invoices of client 1 and propose the bookings." The app changes the settings file of Claude and keeps the old
one next to it.

Claude can read and check invoices, and propose bookings and payments. It cannot approve a proposal, add a
client or change the supplier list. There is no command for those. You can also close a client file for it.

What Claude reads goes to Anthropic. Check whether your professional secrecy, the GDPR and your agreement with
the client allow that. You can also prepare bookings and payments without an assistant, by filling in the
ledger account yourself.

For another program that knows MCP, `volmandaat office config` prints the settings.

## Where everything is

The client files are in the folder of the app, on Windows `%LOCALAPPDATA%\Volmandaat\office`. Include that
folder in your backup. You get a message about a new proposal as long as the window is open.

## What does not work yet

- There is no direct link with a bookkeeping package. The CSV is a general file, and you match the columns in
  your package.
- We tried approving on a telephone in a browser that imitates one, with a copy of the ntfy service on our own computer. We
  have not tried it on a real telephone yet. Only one telephone can be linked at a time.
- Whoever controls our website controls the page on your telephone. So look at the amount again when you sign at the
  bank.
- We have not tried CODA or the payment file at a real bank. The payment file is valid against the official ISO
  20022 schema. Start with the trial file above.
- The payment file is for payments in euro inside the SEPA area.
- A program that may write in the office folder can write an approval or link a telephone too. So do not give your assistant access
  to that folder. Your signature at the bank remains the last check.
- No independent party has audited the security yet.

For developers: `python/volmandaat/office.py`, `suppliers.py`, `sepa.py` and `phone.py`, and the specs of
[the office](intents/0018-own-office/spec.md) and [the telephone](intents/0019-approve-on-the-phone/spec.md).
