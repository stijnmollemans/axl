"""The AXL app: one window for people who would rather not use a terminal.

    python -m axl app            (after `pip install`: axl app)

The installers in app/ start this same window. It has five tabs: the demo (a lamp and an
assistant on this machine), a checker for one message, the primer to paste into an assistant,
what each refusal means, and a page about this copy. English, Nederlands and français.

It needs tkinter, which is part of Python's standard library, and nothing else. The app contacts
the internet only when you press the button that looks for a newer version; it then reads one
small file and never downloads or starts anything itself.

AXL was conceived by Stijn Mollemans. See NOTICE.
"""
import json
import os
import re
import sys

from . import __version__, primer
from . import message as m

SITE = "https://stijnmollemans.github.io/axl/"
REPO = "https://github.com/stijnmollemans/axl"
DOWNLOAD = SITE + "?lang={lang}#download"
LATEST = REPO + "/releases/download/app/version.json"  # written by .github/workflows/app.yml
GUIDE = {"en": "first-steps.md", "nl": "eerste-stappen.md", "fr": "premiers-pas.md"}
LANGS = {"en": "English", "nl": "Nederlands", "fr": "Français"}
EXAMPLE = '{"op":"call","tool":"lamp.set","arguments":{"pct":40}}'

T = {
    "en": {
        "title": "AXL", "lang": "Language",
        "tab_demo": "Demo", "tab_check": "Check a message", "tab_primer": "For your assistant",
        "tab_errors": "Refusals", "tab_about": "About",
        "demo_intro": "A lamp and an assistant on this computer. You give a right, the lamp carries out what "
                      "the right allows, refuses the rest, signs a receipt and stops when you withdraw the "
                      "right. The lamp is a stand-in; the keys, the encrypted channel and the checks are real.",
        "demo_start": "Start the demo", "demo_busy": "Running...",
        "demo_ok": "All {n} steps ended as described.",
        "demo_bad": "These steps did not end as described: {names}",
        "demo_err": "The demo could not run: {err}",
        "check_intro": "Paste one message as JSON. You read whether it is valid AXL, what it means and how "
                       "many bytes it takes. A message with a wrong shape is repaired; its content is never guessed.",
        "check_go": "Check", "check_example": "Example", "check_clear": "Clear",
        "valid": "Valid AXL.", "invalid": "Not valid AXL.",
        "problems": "What is wrong (in English, as an assistant reads it):",
        "fixed": "Repaired message:", "means": "Means:", "binary": "Binary form ({n} bytes):",
        "primer_intro": "This text teaches a language model AXL. Paste it into the instructions (system prompt) "
                        "of your assistant.",
        "copy": "Copy", "copied": "Copied.",
        "errors_intro": "What a device can answer when it refuses, and what the assistant does next. In "
                        "English, because this is the text an assistant reads.",
        "means_col": "means", "do_col": "do",
        "about_what": "AXL (Agent eXchange Language) is a compact, always-encrypted language between AI "
                      "assistants and computers, servers, websites and small devices.",
        "about_status": "Experimental. The security reviews were done internally, with the help of AI. There "
                        "is no independent external audit yet. Do not use AXL where a mistake puts people "
                        "in danger. You use it at your own risk.",
        "about_cmd": "This copy also holds the command `axl` for a terminal, for example: axl demo --lang en",
        "about_net": "The app contacts the internet only when you press the button below.",
        "version": "Version {version}", "build": "built {built} from {commit}",
        "source": "running from source, not from an installer",
        "update": "Look for a newer version", "update_busy": "Looking...",
        "update_same": "This is the newest build.",
        "update_newer": "A newer build exists: version {version}, built {built}.",
        "update_unknown": "The newest build is version {version}, built {built}.",
        "update_fail": "Could not look it up. The download page shows the newest build.",
        "open_download": "Open the download page", "open_site": "Website", "open_guide": "First steps",
        "open_repo": "Source on GitHub",
        "credit": "Conceived by Stijn Mollemans. Free and open source (Apache 2.0).",
    },
    "nl": {
        "title": "AXL", "lang": "Taal",
        "tab_demo": "Demo", "tab_check": "Bericht nakijken", "tab_primer": "Voor uw assistent",
        "tab_errors": "Weigeringen", "tab_about": "Over",
        "demo_intro": "Een lamp en een assistent op deze computer. U geeft een recht, de lamp voert uit wat het "
                      "recht toelaat, weigert de rest, ondertekent een bewijs en stopt wanneer u het recht "
                      "intrekt. De lamp is nagebootst; de sleutels, het versleutelde kanaal en de controles zijn echt.",
        "demo_start": "Start de demo", "demo_busy": "Bezig...",
        "demo_ok": "Alle {n} stappen eindigden zoals beschreven.",
        "demo_bad": "Deze stappen eindigden niet zoals beschreven: {names}",
        "demo_err": "De demo kon niet draaien: {err}",
        "check_intro": "Plak één bericht als JSON. U leest of het geldig AXL is, wat het betekent en hoeveel "
                       "bytes het inneemt. Een bericht met een verkeerde vorm wordt hersteld; de inhoud wordt nooit geraden.",
        "check_go": "Nakijken", "check_example": "Voorbeeld", "check_clear": "Wissen",
        "valid": "Geldig AXL.", "invalid": "Geen geldig AXL.",
        "problems": "Wat er mis is (in het Engels, zoals een assistent het leest):",
        "fixed": "Hersteld bericht:", "means": "Betekent:", "binary": "Binaire vorm ({n} bytes):",
        "primer_intro": "Deze tekst leert een taalmodel AXL. Plak hem in de instructies (systeemprompt) van uw "
                        "assistent.",
        "copy": "Kopiëren", "copied": "Gekopieerd.",
        "errors_intro": "Wat een toestel kan antwoorden wanneer het weigert, en wat de assistent daarna doet. "
                        "In het Engels, omdat dit de tekst is die een assistent leest.",
        "means_col": "betekent", "do_col": "doe",
        "about_what": "AXL (Agent eXchange Language) is een compacte, altijd versleutelde taal tussen "
                      "AI-assistenten en computers, servers, websites en kleine toestellen.",
        "about_status": "Experimenteel. De controles op de veiligheid zijn intern gebeurd, met hulp van AI. Er "
                        "is nog geen onafhankelijke externe audit. Gebruik AXL niet waar een fout mensen in "
                        "gevaar brengt. U gebruikt het op eigen risico.",
        "about_cmd": "Deze installatie bevat ook het commando `axl` voor een opdrachtvenster, bijvoorbeeld: "
                     "axl demo --lang nl",
        "about_net": "De app maakt alleen verbinding met het internet wanneer u op de knop hieronder drukt.",
        "version": "Versie {version}", "build": "gebouwd op {built} uit {commit}",
        "source": "draait vanuit de broncode, niet vanuit een installatieprogramma",
        "update": "Zoek een nieuwere versie", "update_busy": "Bezig...",
        "update_same": "Dit is de nieuwste build.",
        "update_newer": "Er is een nieuwere build: versie {version}, gebouwd op {built}.",
        "update_unknown": "De nieuwste build is versie {version}, gebouwd op {built}.",
        "update_fail": "Opzoeken lukte niet. De downloadpagina toont de nieuwste build.",
        "open_download": "Open de downloadpagina", "open_site": "Website", "open_guide": "Eerste stappen",
        "open_repo": "Broncode op GitHub",
        "credit": "Bedacht door Stijn Mollemans. Gratis en open source (Apache 2.0).",
    },
    "fr": {
        "title": "AXL", "lang": "Langue",
        "tab_demo": "Démo", "tab_check": "Vérifier un message", "tab_primer": "Pour votre assistant",
        "tab_errors": "Refus", "tab_about": "À propos",
        "demo_intro": "Une lampe et un assistant sur cet ordinateur. Vous donnez un droit, la lampe exécute ce "
                      "que le droit permet, refuse le reste, signe un reçu et s'arrête quand vous retirez le "
                      "droit. La lampe est simulée ; les clés, le canal chiffré et les contrôles sont réels.",
        "demo_start": "Lancer la démo", "demo_busy": "En cours...",
        "demo_ok": "Les {n} étapes se sont terminées comme décrit.",
        "demo_bad": "Ces étapes ne se sont pas terminées comme décrit : {names}",
        "demo_err": "La démo n'a pas pu tourner : {err}",
        "check_intro": "Collez un message en JSON. Vous lisez s'il est valide en AXL, ce qu'il signifie et "
                       "combien d'octets il occupe. Un message de forme incorrecte est réparé ; son contenu n'est jamais deviné.",
        "check_go": "Vérifier", "check_example": "Exemple", "check_clear": "Effacer",
        "valid": "AXL valide.", "invalid": "Pas de l'AXL valide.",
        "problems": "Ce qui ne va pas (en anglais, comme un assistant le lit) :",
        "fixed": "Message réparé :", "means": "Signifie :", "binary": "Forme binaire ({n} octets) :",
        "primer_intro": "Ce texte apprend AXL à un modèle de langage. Collez-le dans les instructions (prompt "
                        "système) de votre assistant.",
        "copy": "Copier", "copied": "Copié.",
        "errors_intro": "Ce qu'un appareil peut répondre quand il refuse, et ce que l'assistant fait ensuite. "
                        "En anglais, parce que c'est le texte qu'un assistant lit.",
        "means_col": "signifie", "do_col": "à faire",
        "about_what": "AXL (Agent eXchange Language) est un langage compact et toujours chiffré entre des "
                      "assistants IA et des ordinateurs, des serveurs, des sites web et de petits appareils.",
        "about_status": "Expérimental. Les contrôles de sécurité ont été faits en interne, avec l'aide de l'IA. "
                        "Il n'y a pas encore d'audit externe indépendant. N'utilisez pas AXL là où une erreur "
                        "met des personnes en danger. Vous l'utilisez à vos propres risques.",
        "about_cmd": "Cette installation contient aussi la commande `axl` pour un terminal, par exemple : "
                     "axl demo --lang fr",
        "about_net": "L'application ne contacte Internet que lorsque vous appuyez sur le bouton ci-dessous.",
        "version": "Version {version}", "build": "construite le {built} à partir de {commit}",
        "source": "lancée depuis le code source, pas depuis un programme d'installation",
        "update": "Chercher une version plus récente", "update_busy": "Recherche...",
        "update_same": "C'est la version la plus récente.",
        "update_newer": "Une version plus récente existe : version {version}, construite le {built}.",
        "update_unknown": "La version la plus récente est la {version}, construite le {built}.",
        "update_fail": "La recherche a échoué. La page de téléchargement montre la version la plus récente.",
        "open_download": "Ouvrir la page de téléchargement", "open_site": "Site web", "open_guide": "Premiers pas",
        "open_repo": "Code source sur GitHub",
        "credit": "Conçu par Stijn Mollemans. Gratuit et open source (Apache 2.0).",
    },
}


# ---- what the window shows, without the window (so a test needs no screen) ----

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
        with opener.open(urllib.request.Request(url, headers={"User-Agent": "axl-app"}), timeout=timeout) as r:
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


def check_text(source, lang="en"):
    """The report of axl.check.check() in the words of the window."""
    from .check import check
    t = T.get(lang, T["en"])
    report = check(source, lang)
    lines = [t["valid"] if report["ok"] else t["invalid"]]
    if report["problems"]:
        lines += ["", t["problems"]] + [f"  - {p['what']}: {p['fix']}" for p in report["problems"]]
    msg = report.get("message") if report["ok"] else report.get("fixed")
    if msg is not None:
        if not report["ok"]:
            lines += ["", t["fixed"], "  " + m.dump_text(msg)]
        lines += ["", f"{t['means']} {report['sentence']}", "",
                  t["binary"].format(n=report["bytes"]), "  " + m.to_binary(msg).hex(" ")]
    return "\n".join(lines)


def errors_text(lang="en"):
    from .__main__ import ERRORS
    t = T.get(lang, T["en"])
    width = max(len(t["means_col"]), len(t["do_col"])) + 1
    return "\n\n".join(f"{code}\n  {t['means_col'] + ':':<{width}} {e['means']}\n  {t['do_col'] + ':':<{width}} {e['do']}"
                       for code, e in ERRORS.items())


class _Lines:
    """A file-like object that hands every piece of text to a function."""

    def __init__(self, emit):
        self.emit = emit

    def write(self, s):
        self.emit(s)
        return len(s)

    def flush(self):
        pass


def run_demo(lang="en", emit=print):
    """Play the demo and hand its text to emit. Returns the closing line and whether all steps passed."""
    from . import demo
    t = T.get(lang, T["en"])
    try:
        checks = demo.run(lang, out=_Lines(emit))
    except Exception as e:  # the window must stay open whatever goes wrong; the text says what did
        return t["demo_err"].format(err=f"{type(e).__name__}: {e}"), False
    failed = [name for name, passed in checks if not passed]
    if failed:
        return t["demo_bad"].format(names=", ".join(failed)), False
    return t["demo_ok"].format(n=len(checks)), True


# ---- the window ----

class App:
    def __init__(self, lang=None):
        import queue
        import tkinter as tk
        from tkinter import ttk
        self.tk, self.ttk = tk, ttk
        if sys.platform == "win32":  # sharp text on a screen that is scaled above 100 %
            try:
                import ctypes
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except (AttributeError, OSError):
                pass
        self.root = tk.Tk()
        if self.root.tk.call("tk", "windowingsystem") == "x11":
            ttk.Style(self.root).theme_use("clam")  # the default theme on Linux dates from the nineties
        self.root.geometry("900x640")
        self.root.minsize(640, 460)
        self.lang = lang if lang in T else guess_lang()
        self.queue = queue.Queue()
        self.busy = False
        self.check_input = EXAMPLE
        self.tab = 0
        try:
            icon = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.png")
            self._icon = tk.PhotoImage(file=icon)
            self.root.iconphoto(True, self._icon)
        except (tk.TclError, OSError):
            pass  # a missing icon is no reason to stop
        self.build()
        self.root.after(50, self.poll)

    # every label is made again when the language changes
    def build(self):
        tk, ttk = self.tk, self.ttk
        t = self.t = T[self.lang]
        for child in self.root.winfo_children():
            child.destroy()
        self.root.title(f"{t['title']} {__version__}")
        top = ttk.Frame(self.root, padding=(12, 10, 12, 4))
        top.pack(fill="x")
        ttk.Label(top, text="AXL", font=("TkDefaultFont", 16, "bold")).pack(side="left")
        choice = ttk.Combobox(top, values=list(LANGS.values()), state="readonly", width=12)
        choice.set(LANGS[self.lang])
        choice.pack(side="right")
        choice.bind("<<ComboboxSelected>>", lambda e: self.set_lang(choice.get()))
        ttk.Label(top, text=t["lang"] + ":").pack(side="right", padx=(0, 6))
        self.book = ttk.Notebook(self.root)
        self.book.pack(fill="both", expand=True, padx=12, pady=(4, 12))
        for name, make in (("demo", self.tab_demo), ("check", self.tab_check), ("primer", self.tab_primer),
                           ("errors", self.tab_errors), ("about", self.tab_about)):
            frame = ttk.Frame(self.book, padding=12)
            self.book.add(frame, text=t["tab_" + name])
            make(frame)
        self.book.select(self.tab)
        self.book.bind("<<NotebookTabChanged>>", lambda e: setattr(self, "tab", self.book.index("current")))

    def set_lang(self, shown):
        if self.busy:
            return
        if hasattr(self, "check_in"):
            self.check_input = self.check_in.get("1.0", "end-1c")
        self.lang = next(k for k, v in LANGS.items() if v == shown)
        self.build()

    def intro(self, parent, key):
        label = self.ttk.Label(parent, text=self.t[key], wraplength=820, justify="left")
        label.pack(fill="x", anchor="w", pady=(0, 10))
        parent.bind("<Configure>", lambda e: label.configure(wraplength=max(200, e.width - 30)), add="+")

    def text(self, parent, height=10, fixed=True, editable=False):
        tk, ttk = self.tk, self.ttk
        frame = ttk.Frame(parent)
        box = tk.Text(frame, height=height, wrap="word", font="TkFixedFont" if fixed else "TkTextFont",
                      padx=8, pady=6, relief="solid", borderwidth=1, undo=editable)
        bar = ttk.Scrollbar(frame, command=box.yview)
        box.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        box.pack(side="left", fill="both", expand=True)
        if not editable:  # readable and selectable, not changeable
            box.bind("<Key>", lambda e: None if (e.state & 0x4 and e.keysym.lower() in "ac") else "break")
        return frame, box

    @staticmethod
    def fill(box, content):
        box.delete("1.0", "end")
        box.insert("1.0", content)

    def tab_demo(self, f):
        self.intro(f, "demo_intro")
        row = self.ttk.Frame(f)
        row.pack(fill="x", pady=(0, 8))
        self.demo_button = self.ttk.Button(row, text=self.t["demo_start"], command=self.start_demo)
        self.demo_button.pack(side="left")
        self.demo_state = self.ttk.Label(row, text="")
        self.demo_state.pack(side="left", padx=10)
        frame, self.demo_out = self.text(f, height=18)
        frame.pack(fill="both", expand=True)

    def start_demo(self):
        import threading
        if self.busy:
            return
        self.busy = True
        self.demo_button.state(["disabled"])
        self.demo_state.configure(text=self.t["demo_busy"])
        self.fill(self.demo_out, "")
        lang = self.lang

        def work():
            closing, ok = run_demo(lang, lambda s: self.queue.put(("demo", s)))
            self.queue.put(("demo_done", closing))

        threading.Thread(target=work, daemon=True).start()

    def tab_check(self, f):
        self.intro(f, "check_intro")
        frame, self.check_in = self.text(f, height=5, editable=True)
        frame.pack(fill="x")
        self.fill(self.check_in, self.check_input)
        row = self.ttk.Frame(f)
        row.pack(fill="x", pady=8)
        self.ttk.Button(row, text=self.t["check_go"], command=self.do_check).pack(side="left")
        self.ttk.Button(row, text=self.t["check_example"],
                        command=lambda: (self.fill(self.check_in, EXAMPLE), self.do_check())).pack(side="left", padx=6)
        self.ttk.Button(row, text=self.t["check_clear"],
                        command=lambda: (self.fill(self.check_in, ""), self.fill(self.check_out, ""))).pack(side="left")
        frame, self.check_out = self.text(f, height=12)
        frame.pack(fill="both", expand=True)

    def do_check(self):
        source = self.check_in.get("1.0", "end-1c").strip()
        self.fill(self.check_out, check_text(source, self.lang) if source else "")

    def tab_primer(self, f):
        self.intro(f, "primer_intro")
        row = self.ttk.Frame(f)
        row.pack(fill="x", pady=(0, 8))
        said = self.ttk.Label(row, text="")

        def copy():
            self.root.clipboard_clear()
            self.root.clipboard_append(primer())
            said.configure(text=self.t["copied"])

        self.ttk.Button(row, text=self.t["copy"], command=copy).pack(side="left")
        said.pack(side="left", padx=10)
        frame, box = self.text(f, height=18)
        frame.pack(fill="both", expand=True)
        self.fill(box, primer())

    def tab_errors(self, f):
        self.intro(f, "errors_intro")
        frame, box = self.text(f, height=18)
        frame.pack(fill="both", expand=True)
        self.fill(box, errors_text(self.lang))

    def tab_about(self, f):
        import webbrowser
        ttk, t = self.ttk, self.t
        ttk.Label(f, text=version_text(self.lang), font=("TkDefaultFont", 11, "bold")).pack(anchor="w", pady=(0, 10))
        for key in ("about_what", "about_status", "about_cmd"):
            self.intro(f, key)
        row = ttk.Frame(f)
        row.pack(fill="x", pady=(0, 14))
        for key, url in (("open_site", SITE + "?lang=" + self.lang),
                         ("open_guide", f"{REPO}/blob/main/docs/{GUIDE[self.lang]}"),
                         ("open_repo", REPO)):
            ttk.Button(row, text=t[key], command=lambda u=url: webbrowser.open(u)).pack(side="left", padx=(0, 6))
        ttk.Separator(f).pack(fill="x", pady=(0, 12))
        self.intro(f, "about_net")
        row = ttk.Frame(f)
        row.pack(fill="x")
        self.update_button = ttk.Button(row, text=t["update"], command=self.start_update)
        self.update_button.pack(side="left")
        ttk.Button(row, text=t["open_download"],
                   command=lambda: webbrowser.open(DOWNLOAD.format(lang=self.lang))).pack(side="left", padx=6)
        self.update_state = ttk.Label(f, text="", wraplength=820, justify="left")
        self.update_state.pack(anchor="w", pady=10)
        ttk.Label(f, text=t["credit"]).pack(side="bottom", anchor="w")

    def start_update(self):
        import threading
        if self.busy:
            return
        self.busy = True
        self.update_button.state(["disabled"])
        self.update_state.configure(text=self.t["update_busy"])
        lang = self.lang
        threading.Thread(target=lambda: self.queue.put(("update", update_text(build_info(), fetch_latest(), lang))),
                         daemon=True).start()

    def poll(self):
        import queue
        try:
            while True:
                kind, value = self.queue.get_nowait()
                if kind == "demo":
                    self.demo_out.insert("end", value)
                    self.demo_out.see("end")
                elif kind == "demo_done":
                    self.demo_out.insert("end", "\n" + value + "\n")
                    self.demo_out.see("end")
                    self.demo_state.configure(text="")
                    self.demo_button.state(["!disabled"])
                    self.busy = False
                elif kind == "update":
                    self.update_state.configure(text=value)
                    self.update_button.state(["!disabled"])
                    self.busy = False
        except queue.Empty:
            pass
        self.root.after(50, self.poll)


def selftest(path="-"):
    """Open the window in every language, run what each tab runs, and write the result as JSON.

    The installers are tested with this in CI: an app without a console cannot print."""
    result = {"ok": False, "version": __version__, "build": build_info()}
    try:
        app = App("en")
        for lang in T:
            app.set_lang(LANGS[lang])
            app.root.update()
            for i in range(app.book.index("end")):
                app.book.select(i)
                app.root.update()
            app.fill(app.check_in, EXAMPLE)
            app.do_check()
            assert T[lang]["fixed"] in app.check_out.get("1.0", "end"), "the checker did not repair the example"
        import time
        app.set_lang(LANGS["en"])
        app.book.select(0)
        app.start_demo()  # the way the button does it: in a thread, shown line by line
        deadline = time.monotonic() + 120
        while app.busy and time.monotonic() < deadline:
            app.root.update()
            time.sleep(0.02)
        shown = app.demo_out.get("1.0", "end")
        closing = T["en"]["demo_ok"].format(n=8)
        assert not app.busy and closing in shown, shown[-400:]
        result.update(tk=str(app.root.tk.call("info", "patchlevel")), demo=closing, primer=len(primer()),
                      demo_chars=len(shown))
        app.root.destroy()
        result["ok"] = True
    except Exception as e:  # the result file must say what failed
        import traceback
        result["error"] = f"{type(e).__name__}: {e}"
        result["trace"] = traceback.format_exc()
    text = json.dumps(result, indent=1)
    if path == "-":
        print(text)
    else:
        with open(path, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    return 0 if result["ok"] else 1


def main(argv=None):
    import argparse
    p = argparse.ArgumentParser(prog="axl app", description="The AXL app: demo, message checker and primer in a window.")
    p.add_argument("--lang", choices=sorted(T), help="start in this language (default: the system's)")
    p.add_argument("--demo", action="store_true", help="start with the demo playing")
    p.add_argument("--selftest", metavar="FILE", nargs="?", const="-", help="test the window and write the result")
    a = p.parse_args(argv)
    if a.selftest:
        return selftest(a.selftest)
    try:
        app = App(a.lang)
    except ImportError:
        print("axl app: this Python has no tkinter. Install it (Debian, Ubuntu: sudo apt install python3-tk) "
              "or use the installer from " + SITE, file=sys.stderr)
        return 1
    except Exception as e:
        if type(e).__name__ != "TclError":
            raise
        print(f"axl app: no screen to open a window on ({e})", file=sys.stderr)
        return 1
    if a.demo:
        app.root.after(300, app.start_demo)
    app.root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
