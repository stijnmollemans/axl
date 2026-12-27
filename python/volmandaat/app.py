"""The Volmandaat app: one window for people who would rather not use a terminal.

    python -m volmandaat app            (after `pip install`: volmandaat app)

The installers in app/ start this same window. It holds your own client files (office.py,
officeview.py) and shows Volmandaat at work on jobs from daily work
(questions you decide, an inbox of invoices, limits an assistant cannot cross), checks a message, checks your own e-invoices and holds
the primer to paste into an assistant. English, Nederlands and français.

The window is a page (app.html) that this program serves to this computer only, behind the
guards of the desk (SPEC 7.1). It opens in Edge, Chrome or Chromium without an address bar, or
else in the browser you normally use. The program stops when the window closes. It contacts the
internet only when you press the button that looks for a newer version; it then reads one small
file and never downloads or starts anything itself.

Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import base64
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time

from . import __version__, primer
from . import message as m
from .appcases import ASKS, ASSISTANT, DEVICES, FIELDS, ITEMS, LIMITS, STORY, WORK, ask_words, say
from .apptext import T, finding
from .desk import LocalPage
from .office import Office
from .officeview import OfficeView
from .phone import READY, Relay

SITE = "https://stijnmollemans.github.io/axl/"
REPO = "https://github.com/stijnmollemans/axl"
DOWNLOAD = SITE + "?lang={lang}#download"
LATEST = REPO + "/releases/download/app/version.json"  # written by .github/workflows/app.yml
GUIDE = {"en": "first-steps.md", "nl": "eerste-stappen.md", "fr": "premiers-pas.md"}
LANGS = {"en": "English", "nl": "Nederlands", "fr": "Français"}
THEMES = ("system", "light", "dark")
HERE = os.path.dirname(os.path.abspath(__file__))
OWN_MAX = 8 << 20      # bytes of one e-invoice of your own, attachments included


# ---- the language, the build, and the look for a newer one ----

def guess_lang(name=None):
    """nl, fr or en, from the language of the operating system."""
    if name is None:
        import locale
        try:
            name = locale.getlocale()[0]
        except (ValueError, TypeError):
            name = None
        name = name or os.environ.get("LC_ALL") or os.environ.get("LANG") or ""
    name = name.lower()
    if name.startswith(("nl", "dutch", "flemish")):
        return "nl"
    if name.startswith(("fr", "french")):
        return "fr"
    return "en"


def parse_build(raw):
    """The build an installer was made from: {"version", "commit", "built"}, or None.

    The same shape is read from the file inside the app and from the internet, so every field
    is checked before any of it is shown."""
    try:
        if isinstance(raw, (bytes, bytearray)):
            if len(raw) > 1024:
                return None
            raw = bytes(raw).decode("ascii")
        d = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return None
    if not isinstance(d, dict) or not all(isinstance(d.get(k), str) for k in ("version", "commit", "built")):
        return None
    if not (re.fullmatch(r"\d+\.\d+\.\d+", d["version"]) and re.fullmatch(r"[0-9a-f]{40}", d["commit"])
            and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", d["built"])):
        return None
    return {k: d[k] for k in ("version", "commit", "built")}


def build_info():
    """The build of this copy, or None when it runs from source."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "_build.json"), "rb") as f:
            return parse_build(f.read())
    except OSError:
        return None


def _allowed(url):
    from urllib.parse import urlsplit
    u = urlsplit(url)
    host = (u.hostname or "").lower()
    return u.scheme == "https" and (host == "github.com" or host.endswith(".githubusercontent.com"))


def fetch_latest(url=LATEST, timeout=10):
    """The newest published build, or None. Reads one small file over https from GitHub."""
    import urllib.error
    import urllib.request

    class OnlyGitHub(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if not _allowed(newurl):
                raise urllib.error.URLError("redirect to another site refused")
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    if not _allowed(url):
        return None
    try:
        opener = urllib.request.build_opener(OnlyGitHub)
        with opener.open(urllib.request.Request(url, headers={"User-Agent": "volmandaat-app"}), timeout=timeout) as r:
            return parse_build(r.read(1025))
    except (OSError, ValueError):
        return None


def compare(mine, latest):
    """same, newer (the published build is newer than this copy) or unknown."""
    if not latest or not mine:
        return "unknown"
    if latest["commit"] == mine["commit"] or latest["built"] <= mine["built"]:
        return "same"
    return "newer"


def update_text(mine, latest, lang="en"):
    t = T.get(lang, T["en"])
    if not latest:
        return t["update_fail"]
    return t["update_" + compare(mine, latest)].format(version=latest["version"], built=latest["built"][:10])


def version_text(lang="en"):
    t = T.get(lang, T["en"])
    b = build_info()
    detail = t["build"].format(built=b["built"][:10], commit=b["commit"][:7]) if b else t["source"]
    return t["version"].format(version=__version__) + ", " + detail


# ---- limits: a permission with a limit, and an assistant that tries to go over it ----

class Limit:
    """One stand-in device with a real key, reached over a real encrypted channel on this computer.

    name: a row of appcases.LIMITS. The device checks each call; this class only passes on what it said."""

    TIMES, MINUTES = 5, 10

    def __init__(self, name, lang="en"):
        from .bridge import ToolHost
        from .link import serve
        from .noise import KeyPair
        from .token import Signer
        self.name, self.lang, self.case = name, lang, LIMITS[name]
        self.owner, self.id, self.agent, self.stranger = Signer(), Signer(), Signer(), Signer()
        self.state, self.done = {"on": False, "pct": 0}, []
        self.right, self.talk, self.conns, self.lock = None, [], {}, threading.Lock()
        host = ToolHost(self.id, self.owner.public, name=name)
        for tool, schema in self.case["tools"].items():
            host.add_tool(tool, "A stand-in: it only writes down what it was told.", schema, lambda args, tool=tool: self._do(tool, args))
        self.server = serve("127.0.0.1", 0, self.id, KeyPair(), host.handle)

    def _do(self, tool, args):
        """What the device does once a call is allowed."""
        if tool == "lamp.set":
            self.state.update(args)
            return dict(self.state)
        self.done.append(args)
        return {"done": len(self.done)}

    def _conn(self, who):
        from .link import connect
        from .noise import KeyPair
        if who not in self.conns:
            self.conns[who] = connect("127.0.0.1", self.server.address[1], {"agent": self.agent, "stranger": self.stranger,
                                      "you": self.owner}[who], static=KeyPair(), expect_peer=self.id.public)
        return self.conns[who]

    def _say(self, who, ok, key, **more):
        self.talk.append(dict({"t": time.time(), "case": self.name, "who": who, "ok": ok, "key": key}, **more))
        del self.talk[:-40]

    def give(self, most):
        from .token import issue
        if "choices" in self.case:
            if most not in self.case["choices"]:
                raise ValueError("not one of the choices")
        else:
            low, high = self.case["range"][:2]
            most = max(low, min(high, most))
        with self.lock:
            arg, until, bud = self.case["arg"], time.time() + 60 * self.MINUTES, {"n": self.TIMES}
            if self.case["sum"]:
                bud["sum"] = {arg: 2 * most}
            tool = next(iter(self.case["tools"]))  # the first tool only: reading a file is not sending it
            token = issue(self.owner, self.agent.public, tool, ["call", "discover"], until,
                          lim={arg: [most if "choices" in self.case else 0, most]}, rsc=self.id.public, bud=bud)
            self.right = {"token": token, "tool": tool, "max": most, "left": self.TIMES, "spent": 0, "until": until, "gone": False}
            self._say("you", True, "a_gave", max=most)

    def withdraw(self):
        from .guard import revoke, revoke_args
        with self.lock:
            if not self.right or self.right["gone"]:
                return
            conn, token = self._conn("you"), self.right["token"]
            r = conn.request({"v": 1, "op": "call", "id": conn.next_id(), "to": "axl.revoke",
                              "args": revoke_args(revoke(self.owner, token), [token])})
            if r["op"] == "result":
                self.right["gone"] = True
                self._say("you", True, "a_took")

    def ask(self, item, dry=False, proof=False, who="agent"):
        """One call to the device, a row of "tries". What the device answered goes to the talk."""
        from .guard import verify_receipt
        tool, args = self.case["tries"][item]
        args = dict(args, what=ITEMS[item][self.lang]) if tool == "shop.buy" else dict(args)
        with self.lock:
            if not self.right:
                return
            conn, right, arg = self._conn(who), self.right, self.case["arg"]
            msg = {"v": 1, "op": "call", "id": conn.next_id(), "to": tool, "args": args,
                   "cap": {"chain": ["b64:" + m.b64e(right["token"])]}}
            meta = {k: True for k, v in (("dry", dry), ("rcpt", proof and not dry)) if v}
            if meta:
                msg["meta"] = meta
            reply = conn.request(msg)
            shown = {k: v for k, v in msg.items() if k != "cap"}
            more = {"item": item, "ask": m.dump_text(shown), "answer": m.dump_text(reply), "max": right["max"],
                    "sizes": [len(m.to_binary(msg)), len(m.to_binary(reply))], "args": args, "dry": dry}
            if reply["op"] == "result":
                if dry:
                    return self._say(who, True, "a_dry", **more)
                right["left"] -= 1
                right["spent"] = round(right["spent"] + (args[arg] if self.case["sum"] else 0), 2)
                if proof:
                    receipt = m.b64d(reply["meta"]["rcpt"][4:])
                    verify_receipt(receipt, self.id.public, tool, args, reply["res"], caller=self.agent.public)
                    more["proof"] = len(receipt)
                    more["answer"] = m.dump_text({k: v for k, v in reply.items() if k != "meta"})
                return self._say(who, True, "a_off" if args.get("on") is False else "a_done", **more)
            code, value = reply["err"].get("code"), args.get(arg, 0)
            key = {"over_budget": "a_budget", "revoked": "a_revoked"}.get(code, "a_other")
            if who == "stranger":
                key = "a_stranger" if code == "denied" else key
            elif time.time() > right["until"]:
                key = "a_expired"
            elif code == "denied" and tool != right["tool"]:
                key = "a_tool"
            elif code == "denied" and (value > right["max"] or "choices" in self.case and value != right["max"]):
                key = "a_limit"
            elif code == "over_budget" and right["left"]:
                key = "a_sum"
            self._say(who, False, key, **more)

    def view(self):
        with self.lock:
            r = self.right
            left = max(0, r["until"] - time.time()) if r else 0
            return {"case": self.name, "on": self.state["on"], "pct": self.state["pct"], "talk": list(self.talk),
                    "done": [e for e in self.talk if e["key"] in ("a_done", "a_off")],
                    "right": r and {"max": r["max"], "left": r["left"], "spent": r["spent"], "minutes": int(-(-left // 60)),
                                    "live": bool(not r["gone"] and r["left"] and left)}}

    def close(self):
        for c in self.conns.values():
            c.close()
        self.server.close()


class Limits:
    """The examples of LIMITS; each starts when it is first looked at."""

    def __init__(self, lang="en"):
        self.lang, self.cases, self.lock = lang, {}, threading.Lock()

    def case(self, name):
        with self.lock:
            if name not in self.cases:
                self.cases[name] = Limit(name, self.lang)
            return self.cases[name]

    def again(self, name):
        with self.lock:
            old = self.cases.pop(name, None)
        if old:
            old.close()

    def views(self):
        with self.lock:
            return [c.view() for c in self.cases.values()]

    def close(self):
        for c in self.cases.values():
            c.close()


# ---- the invoices: the example door of the desk, and an assistant that works through it ----

def _plain(v):
    """A value without the mark that says it came from outside. For showing as text only."""
    return v.get("$untrusted") if isinstance(v, dict) and set(v) == {"$untrusted"} else v


def invoice_row(rec, lang="en"):
    """A checked record as the window shows it."""
    seller = rec.get("seller") if isinstance(rec.get("seller"), dict) else {}
    row = {k: _plain(rec.get(k)) for k in ("nr", "date", "due", "cur", "net", "tax", "total", "iban", "ref", "kind", "note", "file")}
    return dict(row, seller=_plain(seller.get("name")), vat=_plain(seller.get("vat")), ok=rec["ok"],
                problems=[finding(p, lang) for p in rec["problems"]], notes=[finding(p, lang) for p in rec["notes"]])


class Books:
    """The door with example invoices, a bank statement and a stand-in ledger (volmandaat/desk.py)."""

    def __init__(self, lang="en"):
        from .desk import demo_door
        self.lang, self.lock, self.bank = lang, threading.Lock(), None
        self.folder = tempfile.mkdtemp(prefix="volmandaat-books-")
        self.server, self.peer, self.chain, self.booked = demo_door(self.folder)
        self.log = []

    def call(self, to, **args):
        from .bridge import DeviceBridge
        r = DeviceBridge._ask(self.peer, {"v": 1, "op": "call", "id": 0, "to": to, "args": args,
                                          "cap": {"chain": ["b64:" + m.b64e(t) for t in self.chain]}}, self.chain)
        if r["op"] != "result":
            raise ValueError(str(r["err"].get("msg")))
        return r["res"]

    def _items(self):
        items = self.call("inv.list")["items"]
        for i in items:
            i["mine"] = i.get("known")  # the state on the follow-up list, when this very document is on it
        taken = {i["key"] for i in items if i["mine"]}
        for i in items:
            i["status"] = i["mine"] or ("clean" if i["ok"] else "copy" if i["key"] in taken else "look")
        return items

    def _put(self, i, state):
        name = (_plain(i["seller"].get("name")) or "") + " " + str(_plain(i["nr"]))
        if not i["mine"]:
            self.call("todo.add", key=i["key"], what=name.strip()[:200], due=i["due"],
                      data={k: i[k] for k in ("nr", "ref", "iban", "payable", "net", "tax", "total", "cur", "digest", "seller")
                            if k in i})
        self.call("todo.step", key=i["key"], state=state)

    def _book(self, i):
        self.call("ledger.book", key=i["key"], net=i["net"], tax=i["tax"], total=i["total"])
        self.call("todo.step", key=i["key"], state="booked")
        self.log.append({"t": time.time(), "key": "booked", "what": f"{_plain(i['seller']['name'])} {_plain(i['nr'])}"})

    def work(self):
        """What the assistant does: book what is in order or was checked by a person, leave the rest."""
        with self.lock:
            done = 0
            for i in self._items():
                if i["status"] == "clean":
                    self._put(i, "checked")
                if i["status"] in ("clean", "checked"):
                    self._book(i)
                    done += 1
            return {"booked": done, "left": sum(i["status"] == "look" for i in self._items())}

    def decide(self, file, yes):
        """A person looked at one document: book it, or dispute it."""
        with self.lock:
            for i in self._items():
                if i["file"] == file and i["status"] in ("look", "disputed"):
                    if yes:
                        self._put(i, "checked")
                        self._book(i)
                    elif i["status"] == "look":
                        self._put(i, "disputed")
                        self.log.append({"t": time.time(), "key": "disputed",
                                         "what": f"{_plain(i['seller']['name'])} {_plain(i['nr'])}"})

    def settle(self):
        """Read the statement: only the bank can say that an invoice was paid."""
        with self.lock:
            r = self.call("bank.settle")
            names = {i["key"]: i for i in self._items() if i["mine"]}
            old = self.bank or {"paid": 0, "flags": []}
            flags = {(f["statement"], f["n"]): f for f in old["flags"]}
            for f in r["flagged"]:
                i = names.get(f.get("key"), {})
                flags[f["statement"], f["n"]] = {
                    "statement": f["statement"], "n": f["n"], "amount": f["amount"], "text": finding(f["problem"], self.lang),
                    "name": _plain((i.get("seller") or {}).get("name")), "nr": _plain(i.get("nr"))}
            self.bank = {"paid": old["paid"] + r["paid"], "flags": list(flags.values()), "new": r["paid"]}
            if r["paid"]:
                self.log.append({"t": time.time(), "key": "paid", "what": str(r["paid"])})

    def view(self):
        with self.lock:
            items = self._items()
            rows = [dict(invoice_row(i, self.lang), status=i["status"], entry=self.booked.get(i["key"]) if i["mine"] else None)
                    for i in items]
            count = {s: sum(i["status"] == s for i in items) for s in ("clean", "look", "copy", "checked", "booked", "paid", "disputed")}
            return {"rows": rows, "count": count, "bank": self.bank}

    def close(self):
        self.server.close()
        shutil.rmtree(self.folder, ignore_errors=True)


def read_own(text, lang="en"):
    """One e-invoice of the user, recomputed on this computer. Nothing is kept."""
    from .invoice import InvoiceError, check, digest, key, read_ubl
    try:
        rec = read_ubl(text.encode("utf-8"))
        rec.update(check(rec))
        return dict(invoice_row(rec, lang), key=key(rec), digest=digest(rec))
    except InvoiceError as e:
        return {"error": str(e)}


# ---- the questions: the person screen with a practising assistant ----

class Practice:
    """The decision screen (volmandaat/person.py) with stand-in devices of a small office (appcases.ASKS)."""

    ASKS = 20  # as many questions as the right to ask allows

    def __init__(self, lang="en"):
        from .person import Demo
        i = list(LANGS).index(lang)
        devices = {name: (label[lang], {c[1]: (c[2], c[5][i]) for c in ASKS.values() if c[0] == name}) for name, label in DEVICES.items()}
        self.lang, self.i, self.answers, self.n, self.open = lang, i, [], 0, set()
        self.folder = tempfile.mkdtemp(prefix="volmandaat-person-")
        self.demo = Demo(self.folder, lang, devices=devices, assistant=ASSISTANT[lang])
        self.lock = threading.Lock()
        self.more(STORY[0])
        end = time.monotonic() + 2
        while not self.demo.screen.questions and time.monotonic() < end:  # so that the first question stands first
            time.sleep(0.01)
        self.more(STORY[1])

    def more(self, which=None):
        """The assistant asks a question: "asked", "open" when it is already waiting, "many" when too many
        wait (a rule of the screen), or "full" when it has none left."""
        from .person import MAX_OPEN_EACH
        with self.lock:
            if which is None:
                which = next((s for s in STORY[self.n % len(STORY):] + STORY if s not in self.open), STORY[0])
            if which not in ASKS:
                raise ValueError("no such example")
            if which in self.open:
                return "open"
            if len(self.open) >= MAX_OPEN_EACH:
                return "many"
            if self.n >= self.ASKS:
                return "full"
            self.n += 1
            self.open.add(which)
        threading.Thread(target=self._ask, args=(which,), daemon=True).start()
        return "asked"

    def _ask(self, which):
        from .bridge import Peer
        from .person import Asker, signed_call
        device, to, _, args, _, _, why, done = ASKS[which]
        demo, peer, args = self.demo, self.demo.peers[device], args(self.lang)
        # a line of its own to the screen: waiting for one answer must not hold up the next question
        line = Peer("screen", demo.asker.peer._connect, demo.asker.peer.tokens)
        msg = {"v": 1, "op": "call", "id": 0, "to": to, "args": args,
               "cap": {"chain": ["b64:" + m.b64e(t) for t in peer.tokens[0]]}}
        try:
            reply, note = signed_call(peer.request, msg, demo.keys[device], [Asker(line, demo.asker.key)], 3600, why[self.i])
        except Exception:  # the window closed while the question was open
            return
        finally:
            with self.lock:
                self.open.discard(which)
            if line.conn is not None:
                line.conn.close()
        state, ok = note["state"] if note else "yes", reply["op"] == "result"
        t = T[self.lang]
        text = say(done[self.i], note["args"] if state == "changed" else args, self.lang) if ok else t.get("ans_" + state, t["ans_other"])
        self.answers.append({"t": time.time(), "ok": ok, "state": state, "what": which, "text": text})

    def close(self):
        self.demo.close()
        shutil.rmtree(self.folder, ignore_errors=True)


# ---- settings, kept in the folder of this user ----

def data_dir():
    home = os.path.expanduser("~")
    if sys.platform == "win32":
        return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local"), "Volmandaat")
    if sys.platform == "darwin":
        return os.path.join(home, "Library", "Application Support", "Volmandaat")
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share"), "volmandaat")


def load_settings(folder):
    """{"lang", "theme"} as far as they were chosen and are still valid."""
    try:
        with open(os.path.join(folder, "settings.json"), encoding="utf-8") as f:
            raw = json.loads(f.read(4096))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {k: raw[k] for k, valid in (("lang", tuple(LANGS)), ("theme", THEMES)) if raw.get(k) in valid}


def save_settings(folder, settings):
    try:
        os.makedirs(folder, mode=0o700, exist_ok=True)
        with open(os.path.join(folder, "settings.json"), "w", encoding="utf-8") as f:
            json.dump(settings, f)
    except OSError:
        pass  # a choice that cannot be kept is no reason to stop


# ---- the page ----

def _json(value):
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


class AppPage(LocalPage):
    """The window's page and what its script may ask.

    The address with the secret never goes on a command line, where other users of this computer
    could read it: the browser starts at `start_url`, a code that works once and leads to it. When
    the code is used a second time within a minute, someone else may have been first: `stolen` is
    set and the app stops."""

    images = "data:"
    limits = {"own": 2 * OWN_MAX, "office": 2 * OWN_MAX}
    LINKS = {"site": SITE, "repo": REPO, "download": DOWNLOAD, "guide": REPO + "/blob/main/docs/{guide}",
             "bridge": REPO + "/blob/main/docs/quickstart.md"}

    def __init__(self, lang=None, folder=None, port=0, test=False):
        self.folder, self.test, self.results = folder, test, {}
        self.settings = load_settings(folder) if folder else {}
        self.lang = lang if lang in T else self.settings.get("lang") or guess_lang()
        self._temp = None if folder else tempfile.mkdtemp(prefix="volmandaat-office-")
        self.office = OfficeView(Office(os.path.join(folder or self._temp, "office")), lambda: self.lang, Relay() if READY and not test else None)
        self.theme = self.settings.get("theme", "system")
        self._parts, self._lock = {}, threading.RLock()
        self.heard = 0            # requests so far: the main loop reads it to see that the window is open
        self.opened = self.bye = self.stolen = False
        self._code, self._code_until = secrets.token_urlsafe(32), None
        self.posts = {name: self._counted(fn) for name, fn in {
            "home": self._home, "again": self._again, "set": self._set, "open": self._open, "bye": self._bye,
            "ask": lambda a: {"state": self.part("person").more(a.get("which"))}, "answers": lambda a: self.part("person").answers[-20:],
            "books": self._books, "own": lambda a: read_own(str(a["xml"]), self.lang), "limits": self._limits,
            "office": self.office.post, "office-waiting": self.office.waiting, "check": self._check, "update": lambda a: {"text": update_text(build_info(), fetch_latest(), self.lang)},
            "result": self._result}.items()}
        for name in ("state", "yes", "no", "check", "stop", "resume"):
            self.posts["person-" + name] = self._person(name)
        super().__init__(port)
        self.start_url = f"http://127.0.0.1:{self.port}/{self._code}"

    # the examples start when they are first looked at, and again in another language
    def part(self, name):
        with self._lock:
            if name not in self._parts:
                self._parts[name] = {"limits": lambda: Limits(self.lang), "books": lambda: Books(self.lang), "person": lambda: Practice(self.lang)}[name]()
            return self._parts[name]

    def drop(self, *names):
        with self._lock:
            gone = [self._parts.pop(n) for n in (names or tuple(self._parts)) if n in self._parts]
        for g in gone:
            g.close()

    def close(self):
        super().close()
        self.drop()
        self.office.close()
        if self._temp:
            shutil.rmtree(self._temp, ignore_errors=True)

    # ---- posts

    def _counted(self, fn):
        def run(body):
            self.heard += 1
            try:
                a = json.loads(body.decode("utf-8"), object_pairs_hook=m._no_duplicates)
                if not isinstance(a, dict):
                    raise ValueError("not an object")
                return 200, _json(fn(a))
            except (m.VolmandaatError, ValueError, KeyError, TypeError, AttributeError, RecursionError, OSError) as e:
                return 400, _json({"error": f"{type(e).__name__}: {e}"[:300]})
        return run

    def _person(self, name):
        def run(body):
            from .person import PersonPage
            self.heard += 1
            status, reply = PersonPage.actions(self.part("person").demo.screen)[name](body)
            return status, _json(reply)
        return run

    def _home(self, a):
        limits, books, log = self.part("limits").views(), self.part("books"), []
        for v in limits:
            log += [dict(e, view="limits") for e in v["talk"][-6:]]
        for e in books.log[-6:]:
            log.append({"t": e["t"], "view": "books", "ok": e["key"] != "disputed", "key": e["key"], "what": e["what"]})
        for e in self.part("person").answers[-6:]:
            log.append(dict(e, view="decide"))
        return {"live": sum(bool(v["right"] and v["right"]["live"]) for v in limits), "count": books.view()["count"],
                "log": sorted(log, key=lambda e: -e["t"])[:6]}

    def _books(self, a):
        books, said = self.part("books"), None
        if a.get("do") == "work":
            said = books.work()
        elif a.get("do") == "bank":
            books.settle()
        elif a.get("do") in ("yes", "no"):
            books.decide(str(a["file"]), a["do"] == "yes")
        return dict(books.view(), said=said)

    def _limits(self, a):
        name, do = a.get("case"), a.get("do")
        if name not in LIMITS:
            raise ValueError("no such example")
        if do == "again":
            self.part("limits").again(name)
        case = self.part("limits").case(name)
        if do == "give":
            case.give(int(a["max"]))
        elif do == "back":
            case.withdraw()
        elif do in ("agent", "stranger"):
            case.ask(a["item"], dry=a.get("dry") is True, proof=a.get("proof") is True, who=do)
        return case.view()

    def _check(self, a):
        from .check import check
        report = check(str(a["text"])[:60000], self.lang)
        msg = report.get("message") if report["ok"] else report.get("fixed")
        out = {"ok": report["ok"], "problems": report["problems"]}
        if msg is not None:
            text = m.dump_text(msg)
            out.update(text=text, sentence=report["sentence"], json=len(text.encode("utf-8")), binary=len(m.to_binary(msg)),
                       hex=m.to_binary(msg).hex(" "))
        return out

    def _again(self, a):
        if a["what"] in ("books", "person"):
            self.drop(a["what"])
        return {}

    def _set(self, a):
        with self._lock:
            if a.get("theme") in THEMES:
                self.theme = self.settings["theme"] = a["theme"]
            if a.get("lang") in T and a["lang"] != self.lang:
                self.lang = self.settings["lang"] = a["lang"]
                self.drop()
            if self.folder:
                save_settings(self.folder, self.settings)
        return {}

    def _open(self, a):
        """A link opens in the browser the user normally uses, and only one of these."""
        import webbrowser
        return {"done": webbrowser.open(self.LINKS[a["what"]].format(lang=self.lang, guide=GUIDE[self.lang]))}

    def _bye(self, a):
        self.bye = True
        return {}

    @staticmethod
    def _sample():  # the self-test: an invoice and a statement to drop in a client file
        from .bank import example_coda
        from .invoice import example_ubl
        return {"peeters.xml": base64.b64encode(example_ubl()).decode(), "december.cod": base64.b64encode(example_coda()).decode()}

    def _result(self, a):  # the self-test: what one walk through the window gave
        if self.test:
            self.results[self.lang] = a
        return {}

    # ---- pages

    def _handler(door):  # noqa: N805
        base = super()._handler()

        class Handler(base):
            def do_GET(self):
                if self._own() and secrets.compare_digest(self.path.encode(), b"/" + door._code.encode()):
                    return self._first()
                return super().do_GET()

            def _first(self):
                with door._lock:
                    now = time.monotonic()
                    fresh = door._code_until is None
                    if fresh:
                        door._code_until = now + 60
                    elif now < door._code_until:
                        door.stolen = True
                if not fresh:
                    return self._refuse(410)
                nonce = secrets.token_urlsafe(16)
                self._send(200, (f'<!doctype html><title>Volmandaat</title><script nonce="{nonce}">'
                                 f'location.replace("/{door.secret}/")</script>').encode(), "text/html; charset=utf-8", nonce)

        return Handler

    def page(self):
        from .__main__ import ERRORS
        from .person import _CARDS
        from .person import T as PERSON
        self.heard += 1
        self.opened, self.bye = True, False
        nonce, t = secrets.token_urlsafe(16), T[self.lang]
        with open(os.path.join(HERE, "app.html"), encoding="utf-8") as f:
            out = f.read()
        with open(os.path.join(HERE, "app.png"), "rb") as f:
            logo = "data:image/png;base64," + base64.b64encode(f.read()).decode()
        with open(os.path.join(HERE, "watermark.webp"), "rb") as f:
            mark = "data:image/webp;base64," + base64.b64encode(f.read()).decode()
        data = {"t": t, "lang": self.lang, "langs": LANGS, "theme": self.theme, "themes": THEMES, "primer": primer(),
                "errors": {k: {"means": e["means"], "do": e["do"]} for k, e in ERRORS.items()}, "version": version_text(self.lang),
                "short": __version__, "test": self.test, "sample": self._sample() if self.test else None, "ownmax": OWN_MAX, "work": WORK, "asks": ask_words(self.lang),
                "limits": {k: {n: c.get(n) for n in ("range", "choices", "sum", "arg")} | {"tries": {i: x[1] for i, x in c["tries"].items()}}
                           for k, c in LIMITS.items()}, "items": {k: v[self.lang] for k, v in ITEMS.items()}}
        person = dict(PERSON[self.lang], lang=self.lang, title="Volmandaat", path="person-", comma=self.lang != "en", gave=t["gave"],
                      fields={k: v[self.lang] for k, v in FIELDS.items()},
                      tools={c[1]: c[4][list(LANGS).index(self.lang)] for c in reversed(ASKS.values())})
        for name, value in (("DATA", data), ("PERSON", person)):
            out = out.replace(f"@{name}@", json.dumps(value).replace("<", "\\u003c"))
        return (out.replace("@CARDS@", _CARDS).replace("@LOGO@", logo).replace("@MARK@", mark).replace("@LANG@", self.lang)
                .replace("@THEME@", self.theme).replace("@NONCE@", nonce)), nonce


# ---- the window ----

def find_browser():
    """A browser that can show a page as a window of its own, or None. VOLMANDAAT_BROWSER names another one."""
    named = os.environ.get("VOLMANDAAT_BROWSER")
    if named:
        return named if os.path.isfile(named) else shutil.which(named)
    if sys.platform == "win32":
        bases = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        tails = (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe")
        paths = [os.path.join(b, t) for t in tails for b in bases if b]
    elif sys.platform == "darwin":
        names = ("Google Chrome", "Microsoft Edge", "Chromium", "Brave Browser")
        paths = [f"{base}/{n}.app/Contents/MacOS/{n}" for n in names for base in ("/Applications", os.path.expanduser("~/Applications"))]
    else:
        names = ("google-chrome-stable", "google-chrome", "microsoft-edge", "microsoft-edge-stable", "chromium",
                 "chromium-browser", "brave-browser")
        paths = [p for p in map(shutil.which, names) if p]
    return next((p for p in paths if os.path.isfile(p)), None)


def browser_command(browser, url, profile):
    """The command that opens url as a window. A profile of its own keeps extensions and history out."""
    cmd = [browser, f"--app={url}", "--no-first-run", "--no-default-browser-check", "--window-size=1240,860",
           "--disable-features=Translate"]  # translating would send the page to someone else
    snap = sys.platform.startswith("linux") and os.path.exists("/snap/bin/chromium") and "chromium" in os.path.basename(browser)
    if profile and not snap:  # a snap may not write in a hidden folder: it then uses its own profile
        cmd += [f"--user-data-dir={profile}", "--disable-sync", "--disable-background-networking", "--disable-component-update"]
    return cmd


def _clean_surroundings():
    """A packed app looks for libraries in its own folder first. A browser it starts must not."""
    if not getattr(sys, "frozen", False):
        return
    if sys.platform.startswith("linux"):
        old = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
        os.environ.pop("LD_LIBRARY_PATH", None)
        if old is not None:
            os.environ["LD_LIBRARY_PATH"] = old
    elif sys.platform == "win32":
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)


def _tell(text):
    if sys.stderr is not None:
        print("volmandaat app: " + text, file=sys.stderr)
    elif sys.platform == "win32":  # the installed app has no console
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "Volmandaat", 0x30)


class Watch:
    """Decides when the window is gone. One tick is about a second that this computer was awake,
    so a night of sleep does not count."""

    NEVER_OPENED, AFTER_BYE, SILENT, SILENT_RUNNING = 120, 5, 900, 12 * 3600
    ITS_OWN, BROWSER_GONE = 20, 10  # a browser that ran this long held the window itself

    def __init__(self, page):
        self.page, self.heard, self.quiet, self.ran = page, 0, 0, 0

    def tick(self, running):
        """True when the app should stop. running: the browser we started is still there."""
        p = self.page
        self.ran += running
        if p.heard != self.heard:
            self.heard, self.quiet = p.heard, 0
        else:
            self.quiet += 1
        if p.stolen:
            return True
        if not p.opened:
            return self.quiet >= self.NEVER_OPENED
        if p.bye:
            return self.quiet >= self.AFTER_BYE
        if running:
            return self.quiet >= self.SILENT_RUNNING
        # a browser that handed the window to one that was already open ended at once: then only silence tells
        return self.quiet >= (self.BROWSER_GONE if self.ran >= self.ITS_OWN else self.SILENT)


def show(page):
    """Open the window and wait until it is closed."""
    import webbrowser
    profile = os.path.join(page.folder, "window")
    browser, window = find_browser(), None
    if browser:
        try:
            os.makedirs(profile, mode=0o700, exist_ok=True)
            window = subprocess.Popen(browser_command(browser, page.start_url, profile), stdin=subprocess.DEVNULL,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            window = None
    fell_back = False
    watch = Watch(page)
    while True:
        running = window is not None and window.poll() is None
        failed = window is None or (not running and window.returncode != 0)
        if failed and not page.opened and not fell_back:
            fell_back = True
            if not webbrowser.open(page.start_url):
                _tell("no browser found to open the window in")
                return 1
        if watch.tick(running):
            break
        time.sleep(1)
    if page.stolen:
        _tell("the start code of the window was used twice, so another program may have read it. Volmandaat stopped. Start it again.")
        return 1
    return 0


# ---- the self-test of an installed copy ----

def selftest(path):
    """Walk through the whole window in three languages, in a browser without a screen, and write
    what happened to a file. "window" is false when this computer has no browser for it."""
    result = {"ok": False, "version": __version__, "build": build_info(), "window": False}
    folder = tempfile.mkdtemp(prefix="volmandaat-selftest-")
    page = AppPage("en", None, test=True)
    window = None
    try:
        page.start()
        browser = find_browser()
        if browser:
            cmd = browser_command(browser, page.start_url, os.path.join(folder, "window")) + ["--headless=new", "--disable-gpu"]
            if hasattr(os, "geteuid") and os.geteuid() == 0:
                cmd.append("--no-sandbox")  # Chromium refuses its sandbox to root; the only page here is ours
            with open(os.path.join(folder, "browser.txt"), "wb") as log:
                window = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
            deadline = time.monotonic() + 120
            while len(page.results) < len(LANGS) and time.monotonic() < deadline and not page.stolen:
                time.sleep(0.1)
            result["window"] = True
            result["walk"] = page.results
            if len(page.results) < len(LANGS):
                with open(os.path.join(folder, "browser.txt"), encoding="utf-8", errors="replace") as log:
                    raise RuntimeError(f"the walk stopped after {sorted(page.results)}: " + log.read()[-1500:])
            errors = {k: r["errors"] for k, r in page.results.items() if r["errors"]}
            if errors:
                raise RuntimeError(f"the window reported: {errors}")
        else:
            html, _ = page.page()
            if "@" + "DATA@" in html or page.part("books").work()["booked"] != 1:
                raise RuntimeError("the page or its examples do not work")
        result["ok"] = True
    except Exception as e:  # the result file must say what failed
        import traceback
        result["error"] = f"{type(e).__name__}: {e}"
        result["trace"] = traceback.format_exc()
    finally:
        if window is not None:
            window.terminate()
            try:
                window.wait(10)
            except subprocess.TimeoutExpired:
                window.kill()
        page.close()
        shutil.rmtree(folder, ignore_errors=True)
    text = json.dumps(result, indent=1)
    if path == "-":
        print(text)
    else:
        with open(path, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    return 0 if result["ok"] else 1


def main(argv=None):
    import argparse
    p = argparse.ArgumentParser(prog="volmandaat app", description="The Volmandaat app: see Volmandaat work, check a message or an "
                                                            "e-invoice, and copy the primer, in a window.")
    p.add_argument("--lang", choices=sorted(T), help="start in this language (default: your last choice, or the system's)")
    p.add_argument("--selftest", metavar="FILE", nargs="?", const="-", help="test the window and write the result")
    a = p.parse_args(argv)
    _clean_surroundings()
    if a.selftest:
        return selftest(a.selftest)
    with AppPage(a.lang, data_dir()) as page:
        try:
            return show(page)
        except KeyboardInterrupt:
            return 0


if __name__ == "__main__":
    sys.exit(main())
