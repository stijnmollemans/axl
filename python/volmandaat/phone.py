"""Approve a proposal of the office (office.py) on your own telephone.

    phone = Phone(office, lock, lang)
    phone.link()            # the window shows phone.view()["qr"], the telephone's camera reads it
    phone.code("123456")    # the digits that the telephone shows, typed by the person

Switched off in the app (READY): ntfy.sh does not accept what the telephone's page sends.

The computer and the telephone never meet: both make outgoing HTTPS connections to a public message
service (ntfy.sh), and the telephone shows a page of the website (site/phone). So neither the service
nor the network is trusted. Everything is sealed with a key that only the two of them have, and an
approval counts only with a signature of the passkey of the linked telephone, which that telephone
makes after a fingerprint, a face or its code.

Linking. The QR code holds a public key, so a photo of the screen gives nobody anything. The telephone
answers with a public key of its own, and both compute the same secret (ECDH on P-256). The digits come
from that secret and from the passkey; the person types them in the window, and only then is this
telephone the one.

Approving. The telephone gets each proposal as a card and signs the SHA-256 of its answer, which names
the SHA-256 of the card. The computer makes the card again from what still waits: when a single
character differs, nothing is approved. Then ClientFile.answer() checks every line, as it does for the
button in the window.

What this does not stop: whoever controls the page controls what it shows. A service that holds
messages back delays an answer. A program that may write in the office folder can link a telephone.
Standard library and cryptography only. Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import base64
import binascii
import collections
import hashlib
import hmac
import http.client
import json
import os
import re
import threading
import time
import urllib.request

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .office import OfficeError, _write
from .qr import matrix

RP_ID = "stijnmollemans.github.io"
ORIGIN = "https://" + RP_ID
PAGE = ORIGIN + "/axl/phone/"
RELAY = "https://ntfy.sh"
READY = False           # ntfy.sh refuses messages sent by web pages of others since 2026-12-16, so the telephone cannot
                        # answer. The window offers no linking until there is a service that takes them (intent 0019).

PIECE = 2900            # bytes of one piece; the service takes messages of at most 4096 characters
MAX_PIECES = 20
MAX_TEXT = 40000        # of the cards in one message, before it is cut in pieces
LINK_TIME = 600
MAX_TRIES = 5
MAX_FOUND = 20          # telephones that answered one QR code
MAX_AGE = 13 * 3600     # of an answer; the service keeps a message twelve hours
RING_EVERY = 60
TROUBLE = (OSError, ValueError, http.client.HTTPException)

_LABEL = b"volmandaat phone 1 "
_PIECE = re.compile(r"1\.([A-Za-z0-9_-]{11})\.([0-9]{1,2})\.([0-9]{1,2})\.([A-Za-z0-9_-]{38,4000})")
_LINKING = re.compile(r"1\.link\.([A-Za-z0-9_-]{100,4000})")
_DAY = re.compile(r"\d{4}-\d\d-\d\d")

RING = {"en": "A proposal is waiting for your approval.", "nl": "Er wacht een voorstel op uw goedkeuring.",
        "fr": "Une proposition attend votre accord."}


def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text):
    if not isinstance(text, str) or not re.fullmatch(r"[A-Za-z0-9_-]*", text):
        raise ValueError("not base64url")
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except binascii.Error:
        raise ValueError("not base64url") from None


def _derive(secret, what, salt=None):
    return HKDF(hashes.SHA256(), 32, salt, _LABEL + what).derive(secret)


def _canon(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(card):
    return hashlib.sha256(card.encode("utf-8")).hexdigest()


def pair_topic(point):
    return "vm-" + _b64(_derive(point, b"link topic"))[:32]


# ---- the sealed line between the two ---------------------------------------------------------------

class Line:
    """Seals and opens what goes over the service, for one 32-byte key. "up" is towards the computer."""

    def __init__(self, key):
        self.key = key
        self._aead = {way: AESGCM(_derive(key, way.encode())) for way in ("up", "down")}
        self.topics = {way: "vm-" + _b64(_derive(key, b"topic " + way.encode()))[:32] for way in ("up", "down", "ring")}
        self._parts = collections.OrderedDict()

    @staticmethod
    def _about(way, number, i, n):
        return _LABEL + f"{way} {number} {i} {n}".encode()

    def seal(self, way, value):
        """The value as pieces of text, each of them sealed on its own."""
        data = _canon(value).encode("utf-8")
        cuts = [data[i:i + PIECE] for i in range(0, len(data), PIECE)]
        if len(cuts) > MAX_PIECES:
            raise ValueError("too long for the telephone")
        number, out = _b64(os.urandom(8)), []
        for i, cut in enumerate(cuts):
            nonce = os.urandom(12)
            sealed = self._aead[way].encrypt(nonce, cut, self._about(way, number, i, len(cuts)))
            out.append(f"1.{number}.{i}.{len(cuts)}.{_b64(nonce + sealed)}")
        return out

    def open(self, way, text):
        """The value once its last piece is in, else None. What does not open is dropped."""
        found = _PIECE.fullmatch(text) if isinstance(text, str) else None
        if not found:
            return None
        number, i, n = found[1], int(found[2]), int(found[3])
        if not 0 <= i < n <= MAX_PIECES:
            return None
        try:
            raw = _unb64(found[4])
            cut = self._aead[way].decrypt(raw[:12], raw[12:], self._about(way, number, i, n))
        except (InvalidTag, ValueError):
            return None
        parts = self._parts.setdefault((way, number, n), {})
        parts[i] = cut
        while len(self._parts) > 8:
            self._parts.popitem(last=False)
        if len(parts) < n:
            return None
        self._parts.pop((way, number, n), None)
        try:
            value = json.loads(b"".join(parts[j] for j in range(n)).decode("utf-8"))
        except (ValueError, RecursionError):
            return None
        return value if isinstance(value, dict) else None

    def code(self, spki, credential):
        """The six digits that both sides compute."""
        mac = hmac.new(_derive(self.key, b"code"), len(spki).to_bytes(2, "big") + spki + credential, hashlib.sha256).digest()
        return f"{int.from_bytes(mac[:8], 'big') % 10 ** 6:06d}"


def _public(spki):
    key = serialization.load_der_public_key(spki)
    if not isinstance(key, ec.EllipticCurvePublicKey) or not isinstance(key.curve, ec.SECP256R1):
        raise ValueError("not a P-256 key")
    return key


class Linking:
    """One QR code: the computer's half of the key exchange, and the telephones that answered."""

    def __init__(self, now):
        self._private = ec.generate_private_key(ec.SECP256R1())
        self.point = self._private.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        self.topic, self.until, self.tries, self.found = pair_topic(self.point), now + LINK_TIME, 0, []

    def hear(self, text):
        """A telephone answers: its public key, and sealed with the common secret its passkey."""
        found = _LINKING.fullmatch(text) if isinstance(text, str) else None
        if not found or len(self.found) >= MAX_FOUND:
            return False
        try:
            raw = _unb64(found[1])
            theirs, nonce, sealed = raw[:65], raw[65:77], raw[77:]
            shared = self._private.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs))
            key = _derive(shared, b"key", self.point + theirs)
            said = json.loads(AESGCM(_derive(key, b"link")).decrypt(nonce, sealed, _LABEL + b"link"))
            spki, credential = _unb64(said["spki"]), _unb64(said["id"])
            _public(spki)
            name = " ".join("".join(c if c.isprintable() else " " for c in str(said.get("name", ""))).split())[:30]
        except (InvalidTag, ValueError, KeyError, TypeError, AttributeError, RecursionError):
            return False
        phone = {"key": _b64(key), "spki": _b64(spki), "id": _b64(credential), "name": name}
        if phone not in self.found:
            self.found.append(phone)
        return True

    def match(self, digits):
        """The telephone that shows these digits."""
        self.tries += 1
        digits = "".join(str(digits).split())
        hits = [p for p in self.found
                if hmac.compare_digest(Line(_unb64(p["key"])).code(_unb64(p["spki"]), _unb64(p["id"])).encode(), digits.encode())]
        return hits[0] if len(hits) == 1 else None


# ---- an answer --------------------------------------------------------------------------------------

def challenge(answer):
    """What the passkey signs, for this answer as text."""
    return hashlib.sha256(_LABEL + b"answer\n" + answer.encode("utf-8")).digest()


def check_answer(said, spki, now):
    """The answer inside a message of the telephone, or a ValueError: the signature is of this passkey, on our
    page, after a check of the person, and it is recent."""
    text = said["answer"]
    auth, client, signature = (_unb64(said[k]) for k in ("auth", "client", "signature"))
    about = json.loads(client.decode("utf-8"))
    if about.get("type") != "webauthn.get" or about.get("origin") != ORIGIN or about.get("crossOrigin", False) is not False:
        raise ValueError("signed for something else")
    if not hmac.compare_digest(_unb64(about.get("challenge")), challenge(text)):
        raise ValueError("signed another answer")
    if len(auth) < 37 or not hmac.compare_digest(auth[:32], hashlib.sha256(RP_ID.encode()).digest()):
        raise ValueError("signed for another site")
    if auth[32] & 0x05 != 0x05:         # present, and verified by a fingerprint, a face or the code
        raise ValueError("the person was not verified")
    try:
        _public(spki).verify(signature, auth + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
    except InvalidSignature:
        raise ValueError("not a signature of this telephone") from None
    a = json.loads(text)
    yes, day, t = a["yes"], a["day"], a["t"]
    if a["v"] != 1 or not isinstance(a["card"], str) or type(t) is not int or not isinstance(yes, list) \
            or not all(isinstance(k, str) for k in yes) or not (day is None or isinstance(day, str) and _DAY.fullmatch(day)):
        raise ValueError("not an answer")
    if not now - MAX_AGE <= t <= now + 600:
        raise ValueError("too old, or a clock is wrong")
    return a


# ---- the message service -----------------------------------------------------------------------------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


class Relay:
    """ntfy (https://docs.ntfy.sh): a message is sent with a POST to its topic, and read as lines of JSON."""

    def __init__(self, url=RELAY):
        self.url, self._open = url, urllib.request.build_opener(_NoRedirect).open

    def _request(self, path, data=None, headers=()):
        return urllib.request.Request(f"{self.url}/{path}", data, {"User-Agent": "volmandaat", **dict(headers)})

    def send(self, topic, text, **headers):
        """Firebase: no keeps the sealed messages away from Google; the one that must ring goes there."""
        with self._open(self._request(topic, text.encode("utf-8"), headers or {"Firebase": "no"}), timeout=20) as r:
            r.read(4096)

    def read(self, topic, since):
        """The messages since this time and then the new ones, until the line breaks. None: nothing new, still there."""
        with self._open(self._request(f"{topic}/json?since={since}"), timeout=100) as r:   # a sign of life every 45 s
            while True:
                line = r.readline(20000)
                if not line:
                    return
                try:
                    e = json.loads(line)
                    if e.get("event") == "message":
                        yield str(e.get("message", "")), int(e["time"])
                    else:
                        yield None, int(e["time"])
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue


# ---- the computer's side -----------------------------------------------------------------------------

class Phone:
    """The linked telephone of an office. lock: held while something in the office changes. lang(): the
    language of the window. relay=None: nothing is sent, for a walk through the window without the internet."""

    def __init__(self, office, lock, lang, relay=None, clock=time.time, pause=2.0):
        self.office, self.lock, self.lang, self.relay, self.clock, self.pause = office, lock, lang, relay, clock, pause
        self._path = os.path.join(office.folder, "phone.json")
        self._guard = threading.RLock()
        self._linking = self._run = None
        self.phone = self._load()
        if self.phone:
            self._begin()

    def _load(self):
        try:
            with open(self._path, encoding="utf-8") as f:
                p = json.load(f)
            _public(_unb64(p["spki"]))
            return p if p["v"] == 1 and len(_unb64(p["key"])) == 32 and isinstance(p["name"], str) and int(p["since"]) >= 0 else None
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None

    def _save(self):
        _write(self._path, json.dumps(self.phone).encode())

    # ---- what the window shows and does

    def view(self):
        with self._guard:
            if self._linking and self.clock() >= self._linking.until:
                self.stop()
            if self._linking:
                link = self._linking
                return {"state": "linking", "url": link.url, "qr": link.qr, "seen": bool(link.found), "problem": link.problem}
            if self.phone:
                run = self._run
                return {"state": "on", "name": self.phone["name"], "added": self.phone["added"], "heard": self.phone.get("heard"),
                        "problem": bool(run and run.problem), "page": PAGE}
            return {"state": "off"}

    def link(self):
        with self._guard:
            if not self.phone and self._load():         # another window linked one
                self.phone = self._load()
                self._begin()
            if self.phone:
                raise OfficeError("remove the linked telephone first")
            self.stop()
            self._linking = link = Linking(self.clock())
            link.problem, link.stopped = False, threading.Event()
            link.url = f"{PAGE}#{self.lang()}.{_b64(link.point)}"
            link.qr = ["".join("1" if d else "0" for d in row) for row in matrix(link.url)]
            if self.relay:
                threading.Thread(target=self._listen_link, args=(link,), daemon=True).start()

    def _listen_link(self, link):
        while not link.stopped.is_set():
            try:
                for text, _ in self.relay.read(link.topic, "all"):
                    link.problem = False
                    if link.stopped.is_set():
                        return
                    if text is not None:
                        with self._guard:
                            link.hear(text)
            except TROUBLE:
                link.problem = True
            link.stopped.wait(3)

    def stop(self):
        """Stop linking: the QR code on the screen is worth nothing any more."""
        with self._guard:
            if self._linking:
                self._linking.stopped.set()
                self._linking = None

    def code(self, digits):
        """The person typed what the telephone shows."""
        with self._guard:
            link = self._linking
            if link is None or self.clock() >= link.until:
                self.stop()
                raise OfficeError("this QR code is no longer valid, make a new one")
            found = link.match(digits)
            if found is None:
                if link.tries >= MAX_TRIES:
                    self.stop()
                    raise OfficeError("five wrong codes, so the linking was stopped")
                raise OfficeError("no telephone shows this code")
            self.stop()
            now = int(self.clock())
            self.phone = dict(found, v=1, added=now, since=now - 60, heard=now)
            self._save()
            self._begin()

    def remove(self):
        with self._guard:
            run, self._run, self.phone = self._run, None, None
            if run:
                run.end()
            try:
                os.remove(self._path)
            except FileNotFoundError:
                pass

    def linked(self, about):
        """Whether this is still the telephone of the office. Another window on this folder may have removed it."""
        with self._guard:
            now = self._load()
            if now and now["key"] == about["key"]:
                return True
            if self.phone is about:
                self.phone = now
                if self._run:
                    self._run.stopped.set()
                    self._run = None
                if now:
                    self._begin()
            return False

    def _begin(self):
        if self.relay:
            self._run = _Run(self)
            self._run.start()

    def close(self):
        with self._guard:
            self.stop()
            if self._run:
                self._run.stopped.set()
                self._run = None

    # ---- cards and answers

    def cards(self):
        """{digest: (card as text, client number, proposal id)} of what waits, oldest first."""
        out = []
        with self.lock:
            clients = self.office.clients()
            for number, waits in self.office.waiting().items():
                if waits:
                    out += [(p["t"], self.card(number, clients[number], p), number, p["id"])
                            for p in self.office.client(number).proposals.waiting()]
        return {digest(card): (card, number, ident) for _, card, number, ident in sorted(out)}

    @staticmethod
    def card(number, about, p):
        """Exactly what the telephone shows, as text. Its digest is what an answer names."""
        rows = []
        for r in p["rows"]:
            if p["kind"] == "pay":
                rows.append({k: r[k] for k in ("key", "nr", "name", "iban", "eur", "due", "ref")})
            else:
                d = r["data"]
                rows.append({"key": r["key"], "nr": d["nr"], "name": (d.get("seller") or {}).get("name"), "due": d.get("due"),
                             "total": d.get("total"), "cur": d.get("cur"), "credit": d.get("kind") == "credit", "account": r["account"]})
        return _canon({"v": 1, "client": number, "name": about["name"], "vat": about["vat"], "id": p["id"], "kind": p["kind"],
                       "t": p["t"], "rows": rows})

    def state(self, cards, have=()):
        """What the telephone needs to know: the digests that wait, and the cards that it does not have."""
        send, room, left = [], MAX_TEXT, 0
        names = []
        for mark, (card, _, _) in cards.items():
            if mark not in have:
                size = len(_canon(card).encode("utf-8"))
                if size > room:
                    left += 1           # it stays in the window
                    continue
                room -= size
                send.append(card)
            names.append(mark)
        return {"k": "state", "t": int(self.clock()), "lang": self.lang(), "today": time.strftime("%Y-%m-%d", time.localtime(self.clock())),
                "list": names[:200], "cards": send, "left": left}

    def answer(self, said, spki):
        """Carry out an answer of the telephone. Returns the message that says how it went, or None for one that is not
        an answer of this telephone: a stranger hears nothing."""
        from .apptext import refusal
        try:
            a = check_answer(said, spki, self.clock())
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            return None
        out = {"k": "done", "card": a["card"], "t": a["t"]}
        with self.lock:
            try:
                card, number, ident = self.cards().get(a["card"], (None, None, None))
                if card is None:
                    raise OfficeError("this proposal no longer waits, or it changed")
                keys = [r["key"] for r in json.loads(card)["rows"]]
                if len(set(a["yes"])) != len(a["yes"]) or not set(a["yes"]) <= set(keys):
                    raise OfficeError("this proposal no longer waits, or it changed")
                name = self.office.client(number).answer(ident, a["yes"], day=a["day"], lang=self.lang(), by="phone")
            except (ValueError, OSError) as e:
                return dict(out, bad=refusal(str(e), self.lang()))
        return dict(out, file=name)


class _Run:
    """The two threads of a linked telephone: one listens, one sends."""

    def __init__(self, phone):
        self.phone, self.relay, self.about = phone, phone.relay, phone.phone
        self.line, self.spki = Line(_unb64(self.about["key"])), _unb64(self.about["spki"])
        self.stopped, self.wake, self.problem = threading.Event(), threading.Event(), False
        self.out = collections.deque(maxlen=50)
        self._sent, self._ring_at, self._ring = None, 0, False

    def start(self):
        for target in (self._listen, self._send):
            threading.Thread(target=target, daemon=True).start()

    def end(self):
        """The telephone was removed. It is told so, when the service can be reached."""
        self.stopped.set()
        self.wake.set()

        def tell():
            try:
                for piece in self.line.seal("down", {"k": "gone", "t": int(self.phone.clock())}):
                    self.relay.send(self.line.topics["down"], piece)
            except TROUBLE:
                pass
        threading.Thread(target=tell, daemon=True).start()

    def _listen(self):
        wait = 3
        while not self.stopped.is_set():
            try:
                began = None
                for text, t in self.relay.read(self.line.topics["up"], self.about["since"]):
                    if self.stopped.is_set():
                        return
                    began, wait = began or t, 3
                    if text is not None:
                        self.hear(text, t, fresh=t >= began - 60)
            except TROUBLE:
                self.problem = True
            self.stopped.wait(wait)
            wait = min(wait * 2, 120)

    def hear(self, text, t, fresh=True):
        """One message towards the computer. t: when the service got it. fresh: not left over from hours ago."""
        mark = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:24]
        if mark in self.about.get("seen", ()):      # the service gives the last second again after each break
            return
        said = self.line.open("up", text)
        if said is None or not self.phone.linked(self.about):
            return
        reply = None
        if said.get("k") == "hi" and fresh:
            have = said.get("have")
            reply = ("hi", {h for h in have if isinstance(h, str)} if isinstance(have, list) else set())
        elif said.get("k") == "answer":
            done = self.phone.answer(said, self.spki)
            if done is None:
                return
            reply = ("say", done)
        with self.phone._guard:
            if self.stopped.is_set() or not self.phone.linked(self.about):
                return
            self.about.update(heard=int(self.phone.clock()), since=max(self.about["since"], t), seen=[*self.about.get("seen", ()), mark][-50:])
            try:
                self.phone._save()
            except OSError:
                pass            # the message comes again at the next start, and then it changes nothing
        if reply:
            self.out.append(reply)
            self.wake.set()

    def _send(self):
        wait = self.phone.pause
        while not self.stopped.is_set():
            try:
                self.step()
                self.problem, wait = False, self.phone.pause
            except TROUBLE:       # the service, or an office folder that cannot be read
                self.problem, wait = True, min(max(wait, 5) * 2, 300)
            if self.wake.wait(wait):
                self.wake.clear()

    def _down(self, value):
        for piece in self.line.seal("down", value):
            self.relay.send(self.line.topics["down"], piece)

    def step(self):
        """Send what the telephone does not know yet. What fails is tried again at the next step."""
        if not self.phone.linked(self.about):
            return
        while self.out:
            kind, value = self.out[0]
            if kind == "hi":
                cards = self.phone.cards()
                self._down(self.phone.state(cards, value))
                self._sent = set(cards)
            else:
                self._down(value)
            self.out.popleft()
        cards = self.phone.cards()
        if self._sent is None or set(cards) != self._sent:
            self._down(self.phone.state(cards, self._sent or ()))
            self._ring = self._ring or self._sent is not None and bool(set(cards) - self._sent)     # what waited at the start is no news
            self._sent = set(cards)
        if self._ring and cards and self.phone.clock() - self._ring_at >= RING_EVERY:
            self.relay.send(self.line.topics["ring"], RING[self.phone.lang()], Title="Volmandaat", Click=PAGE)
            self._ring_at, self._ring = self.phone.clock(), False
