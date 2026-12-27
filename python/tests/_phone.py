"""For the tests of phone.py: a message service on this computer that speaks like ntfy, and a telephone
with a passkey, written in Python. site/phone does the same in a browser."""
import hashlib
import http.server
import json
import os
import re
import threading
import time
import urllib.parse

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from volmandaat import phone as ph


class Service:
    """POST /<topic> keeps a message, GET /<topic>/json?since= gives what is kept and then what comes."""

    def __init__(self):
        self.kept, self.more, self.requests, self.fail = [], threading.Condition(), [], 0
        service = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_):
                pass

            def do_POST(self):
                text = self.rfile.read(int(self.headers["Content-Length"])).decode()
                service.requests.append((self.path, dict(self.headers), text))
                if service.fail or len(text) > 4096:
                    self.send_response(service.fail or 413)
                else:
                    service.put(self.path[1:], text)
                    self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

            def do_GET(self):
                url = urllib.parse.urlsplit(self.path)
                topic, since = url.path[1:].removesuffix("/json"), urllib.parse.parse_qs(url.query)["since"][0]
                self.send_response(200)
                self.send_header("Connection", "close")
                self.end_headers()
                at = 0
                try:
                    self._line({"event": "open", "time": int(time.time())})
                    while not service.closed:
                        with service.more:
                            new, at = service.kept[at:], len(service.kept)
                            if not new:
                                service.more.wait(0.5)
                        for t, name, text in new:
                            if name == topic and (since == "all" or t >= int(since)):
                                self._line({"event": "message", "time": t, "message": text})
                except OSError:
                    pass
                self.close_connection = True

            def _line(self, value):
                self.wfile.write(json.dumps(value).encode() + b"\n")
                self.wfile.flush()

        self.closed = False
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def put(self, topic, text):
        with self.more:
            self.kept.append((int(time.time()), topic, text))
            self.more.notify_all()

    def close(self):
        self.closed = True
        self.server.shutdown()
        self.server.server_close()


class SoftPhone:
    """What site/phone/phone.js does. link() reads the address of the QR code and answers on the topic of the linking."""

    def __init__(self, name="iPhone"):
        self.name, self.passkey, self.credential = name, ec.generate_private_key(ec.SECP256R1()), os.urandom(20)
        self.spki = self.passkey.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        self.cards, self.list, self.done, self.last = {}, [], [], None

    def link(self, url):
        page, _, rest = url.partition("#")
        self.lang, _, point = rest.partition(".")
        assert page == ph.PAGE and re.fullmatch("en|nl|fr", self.lang)
        point = ph._unb64(point)
        mine = ec.generate_private_key(ec.SECP256R1())
        me = mine.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        shared = mine.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), point))
        key = ph._derive(shared, b"key", point + me)
        self.line, nonce = ph.Line(key), os.urandom(12)
        said = json.dumps({"spki": ph._b64(self.spki), "id": ph._b64(self.credential), "name": self.name}).encode()
        sealed = AESGCM(ph._derive(key, b"link")).encrypt(nonce, said, ph._LABEL + b"link")
        return ph.pair_topic(point), "1.link." + ph._b64(me + nonce + sealed)

    @property
    def code(self):
        return self.line.code(self.spki, self.credential)

    def hear(self, text):
        said = self.line.open("down", text)
        if said and said["k"] == "state":
            self.cards.update({ph.digest(c): c for c in said["cards"]})
            self.list, self.last = said["list"], said
        elif said:
            self.done.append(said)

    def answer(self, card, yes, day=None, t=None, flags=0x05, origin=ph.ORIGIN, site=ph.RP_ID, kind="webauthn.get", key=None, signed=None, **more):
        """The message with an approval. The other arguments make a wrong one."""
        text = json.dumps({"v": 1, "card": card, "yes": yes, "day": day, "t": int(time.time()) if t is None else t, **more})
        client = json.dumps({"type": kind, "challenge": ph._b64(ph.challenge(text if signed is None else signed)), "origin": origin,
                             "crossOrigin": False}).encode()
        auth = hashlib.sha256(site.encode()).digest() + bytes([flags]) + bytes(4)
        signature = (key or self.passkey).sign(auth + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return {"k": "answer", "answer": text, "auth": ph._b64(auth), "client": ph._b64(client), "signature": ph._b64(signature)}


def until(what, seconds=10):
    end = time.monotonic() + seconds
    while not what():
        assert time.monotonic() < end, "it did not happen"
        time.sleep(0.02)
