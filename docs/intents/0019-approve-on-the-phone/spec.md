# Spec: approve on your telephone, and a first try at the bank

From [intent.md](intent.md). Nothing here changes SPEC.md.

## 1. The parts

- The computer (`phone.py`, in the program of the window), the telephone's browser with the page `site/phone`, and
  between them the public message service ntfy.sh. The computer only makes outgoing HTTPS connections.
- Two topics carry data, one for each direction. A third carries one fixed sentence for the ntfy app, so that the
  telephone can ring. The names of the topics come from the key and cannot be guessed.

## 2. Linking

- The computer makes a P-256 key for one linking, valid for ten minutes, and shows its public half as a QR code. The
  code holds no secret: a photo of the screen gives nobody access.
- The telephone makes a P-256 key of its own and both sides compute the same 32-byte key K (ECDH, HKDF-SHA256). It
  makes a passkey that asks for a fingerprint, a face or the code of the telephone, and keeps K as the handle of that
  passkey. The page stores nothing itself.
- The telephone shows six digits computed from K and its passkey. The person types them in the window. Only a
  telephone that knows K can be matched. Five wrong tries end the linking, and so do two telephones with the same digits.
- One telephone at a time. The window removes it, and then its approvals are refused.

## 3. What travels

- Each piece is sealed with AES-256-GCM: one key for each direction, a random nonce, and the direction, the number of
  the message and the place of the piece as associated data. A piece that does not open is dropped without a word.
- The computer sends each waiting proposal as a card: the client, the lines, and a SHA-256 digest of exactly those
  bytes. It sends a list of the digests that still wait.

## 4. An approval

- The answer names the digest, the lines that are approved, the day of payment and the time. The passkey signs the
  SHA-256 of that answer.
- The computer accepts it only when the signature is of the linked passkey, was made on the address of the page, says
  that the person was verified, is at most 13 hours old, and names a card that the computer itself would make right now.
- It then follows the same road as the button in the window: every line is checked again, a change stops everything.
- An answer that arrives twice changes nothing. The list of answers says which were given on the telephone.
- When the window is closed, an answer waits at ntfy.sh for at most twelve hours.

## 5. The bank

- After a CODA file is dropped, the window shows for each statement the account, the number, the date, both balances
  and the number of movements, or why the file was not used.
- A person can make a trial file: one payment of 0.01 euro from the account of the client file to an account that the
  person types. It is not on any list and changes no invoice.

## 6. What it does not stop

- Whoever controls the site of the page controls what the telephone shows and signs.
- ntfy.sh sees the internet addresses, the times and the sizes, and can hold messages back.
- A passkey is copied to the person's other devices when the telephone does so. Each of them can approve then.
