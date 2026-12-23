"""A first look at Volmandaat in one minute: a lamp and an assistant on this machine, told in plain words.

    python -m volmandaat demo            (English)
    python -m volmandaat demo --lang nl  (Nederlands)
    python -m volmandaat demo --lang fr  (français)

Everything that is shown really happens: the keys are made here, the channel is an encrypted
Noise channel over TCP on 127.0.0.1, the right is a signed capability token and the lamp checks
it itself. Only the lamp is a stand-in: a few lines of Python instead of a chip.

Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import sys
import time

from . import message as m
from .bridge import ToolHost
from .explain import catalog_text, explain
from .guard import revoke, revoke_args, verify_receipt
from .link import connect, serve
from .noise import KeyPair
from .token import Signer, issue, token_hash

T = {
    "en": {
        "title": "Volmandaat demo: an assistant, a lamp, and the rights you give",
        "real": "Real keys, a real encrypted channel and real signed rights, all on this machine.\n"
                "Only the lamp is a stand-in (a few lines of Python instead of a chip).",
        "you": "you", "agent": "assistant", "lamp": "lamp", "stranger": "stranger",
        "s1": "You give the assistant one right",
        "s1d": "It may switch the lamp, up to 60 % brightness, for ten minutes, five times at most.\n"
               "The right is {n} bytes, signed by you, and names this assistant and this lamp only.",
        "s2": "The assistant opens an encrypted channel to the lamp",
        "s2d": "Both sides proved who they are. Nobody in between can read or change a message.",
        "s3": "The assistant asks what it may do here",
        "s3d": "It sees only what your right covers:",
        "s4": "\"Turn the lamp on, at about 40 percent.\"",
        "s4d": "Within the right: the lamp did it.",
        "s5": "\"Make it 90 percent.\"",
        "s5d": "Refused by the lamp itself. Nothing happened; the lamp is still at {pct} %.",
        "s6": "A trial run first: \"Would I be allowed to switch it off?\"",
        "s6d": "Checked, not carried out. The lamp is still on.",
        "s7": "\"Dim to 20 percent, and give me proof.\"",
        "s7d": "The lamp signed a receipt of {n} bytes. Anyone can check it later with the lamp's\n"
               "public key alone, without a network: checked here, it is genuine.",
        "s8": "A stranger copies the right and tries it",
        "s8d": "Refused: the right names the assistant's key, and the stranger cannot prove that key.",
        "s9": "You withdraw the right",
        "s9d": "From now on the lamp refuses this right, and every right that was passed on from it.",
        "end": "What you saw: limits, a trial run, proof and withdrawal, all checked by the device.\n"
               "Next: the guide for users (docs/first-steps.md) or for developers (docs/quickstart.md).",
        "bytes": "bytes", "doc": "Switch the lamp and set its brightness.",
        "s4n": "The first call carried the whole right; from now on its 32-byte hash is enough.",
    },
    "nl": {
        "title": "Volmandaat-demo: een assistent, een lamp, en de rechten die u geeft",
        "real": "Echte sleutels, een echt versleuteld kanaal en echte ondertekende rechten, allemaal op deze\n"
                "computer. Alleen de lamp is nagebootst (een paar regels Python in plaats van een chip).",
        "you": "u", "agent": "assistent", "lamp": "lamp", "stranger": "vreemde",
        "s1": "U geeft de assistent één recht",
        "s1d": "Hij mag de lamp bedienen, tot 60 % helderheid, tien minuten lang, hooguit vijf keer.\n"
               "Het recht is {n} bytes, door u ondertekend, en geldt alleen voor deze assistent en deze lamp.",
        "s2": "De assistent opent een versleuteld kanaal naar de lamp",
        "s2d": "Beide kanten hebben bewezen wie ze zijn. Niemand ertussen kan een bericht lezen of wijzigen.",
        "s3": "De assistent vraagt wat hij hier mag doen",
        "s3d": "Hij ziet alleen wat uw recht toelaat:",
        "s4": "\"Zet de lamp aan, op zo'n 40 procent.\"",
        "s4d": "Binnen het recht: de lamp heeft het gedaan.",
        "s5": "\"Zet hem op 90 procent.\"",
        "s5d": "Geweigerd door de lamp zelf. Er is niets gebeurd; de lamp staat nog op {pct} %.",
        "s6": "Eerst een proefrun: \"Zou ik hem mogen uitzetten?\"",
        "s6d": "Gecontroleerd, niet uitgevoerd. De lamp brandt nog.",
        "s7": "\"Dim naar 20 procent, en geef me een bewijs.\"",
        "s7d": "De lamp ondertekende een ontvangstbewijs van {n} bytes. Iedereen kan het later nakijken met\n"
               "alleen de publieke sleutel van de lamp, zonder netwerk: hier nagekeken, het is echt.",
        "s8": "Een vreemde kopieert het recht en probeert het",
        "s8d": "Geweigerd: het recht noemt de sleutel van de assistent, en die kan de vreemde niet bewijzen.",
        "s9": "U trekt het recht in",
        "s9d": "Vanaf nu weigert de lamp dit recht, en elk recht dat ervan werd doorgegeven.",
        "end": "Wat u zag: grenzen, een proefrun, een bewijs en een intrekking, telkens gecontroleerd door het\n"
               "toestel zelf. Verder: de gids voor gebruikers (docs/eerste-stappen.md) of voor ontwikkelaars\n"
               "(docs/quickstart.md).",
        "bytes": "bytes", "doc": "Schakel de lamp en stel de helderheid in.",
        "s4n": "De eerste aanroep droeg het hele recht mee; vanaf nu volstaat de hash van 32 bytes.",
    },
    "fr": {
        "title": "Démo Volmandaat : un assistant, une lampe, et les droits que vous donnez",
        "real": "De vraies clés, un vrai canal chiffré et de vrais droits signés, le tout sur cet ordinateur.\n"
                "Seule la lampe est simulée (quelques lignes de Python au lieu d'une puce).",
        "you": "vous", "agent": "assistant", "lamp": "lampe", "stranger": "inconnu",
        "s1": "Vous donnez un seul droit à l'assistant",
        "s1d": "Il peut commander la lampe, jusqu'à 60 % de luminosité, pendant dix minutes, cinq fois au plus.\n"
               "Le droit fait {n} octets, il est signé par vous et ne vaut que pour cet assistant et cette lampe.",
        "s2": "L'assistant ouvre un canal chiffré vers la lampe",
        "s2d": "Les deux côtés ont prouvé qui ils sont. Personne entre les deux ne peut lire ni modifier un message.",
        "s3": "L'assistant demande ce qu'il peut faire ici",
        "s3d": "Il ne voit que ce que votre droit couvre :",
        "s4": "« Allume la lampe, à environ 40 pour cent. »",
        "s4d": "Dans les limites du droit : la lampe l'a fait.",
        "s5": "« Mets-la à 90 pour cent. »",
        "s5d": "Refusé par la lampe elle-même. Rien ne s'est passé ; la lampe est toujours à {pct} %.",
        "s6": "D'abord un essai à blanc : « Aurais-je le droit de l'éteindre ? »",
        "s6d": "Vérifié, pas exécuté. La lampe est toujours allumée.",
        "s7": "« Baisse à 20 pour cent, et donne-moi une preuve. »",
        "s7d": "La lampe a signé un reçu de {n} octets. Chacun peut le vérifier plus tard avec la seule clé\n"
               "publique de la lampe, sans réseau : vérifié ici, il est authentique.",
        "s8": "Un inconnu copie le droit et l'essaie",
        "s8d": "Refusé : le droit nomme la clé de l'assistant, et l'inconnu ne peut pas prouver cette clé.",
        "s9": "Vous retirez le droit",
        "s9d": "Désormais la lampe refuse ce droit, et tout droit qui en a été transmis.",
        "end": "Ce que vous avez vu : des limites, un essai à blanc, une preuve et un retrait, chaque fois\n"
               "vérifiés par l'appareil lui-même. Ensuite : le guide pour les utilisateurs\n"
               "(docs/premiers-pas.md) ou pour les développeurs (docs/quickstart.md).",
        "bytes": "octets", "doc": "Allume ou éteint la lampe et règle sa luminosité.",
        "s4n": "Le premier appel portait le droit entier ; désormais son empreinte de 32 octets suffit.",
    },
}


def run(lang="en", out=None):
    """Play the story. Returns a list of (step, passed) so a test can check that every step
    ended the way the text says."""
    t = T.get(lang, T["en"])
    lang = lang if lang in T else "en"
    say = (lambda s="": print(s, file=out or sys.stdout))
    checks = []
    state = {"on": False, "pct": 0}

    def lamp_set(args):
        state.update(args)
        return dict(state)

    owner, lamp_id, agent_id, stranger_id = Signer(), Signer(), Signer(), Signer()
    host = ToolHost(lamp_id, owner.public, name="lamp")
    host.add_tool("lamp.set", t["doc"], "{on?: bool, pct?: int<0..100>}", lamp_set)

    step = [0]

    def head(key, **kw):
        step[0] += 1
        say(f"\n{step[0]}. {t[key]}")
        return kw

    def note(key, **kw):
        for line in t[key].format(**kw).split("\n"):
            say(f"   {line}")

    def ask(conn, who, to, args, cap, meta=None):
        msg = {"v": 1, "op": "call", "id": conn.next_id(), "to": to, "args": args, "cap": cap}
        if meta:
            msg["meta"] = meta
        shown = {k: v for k, v in msg.items() if k != "cap"}
        width = max(len(t[who]), len(t["lamp"])) + 1
        say(f"   {t[who] + ':':<{width}} {explain(shown, lang)}")
        reply = conn.request(msg)
        say(f"   {t['lamp'] + ':':<{width}} {explain(reply, lang)}")
        say(f"   {'':<{width}} [{len(m.to_binary(msg))} + {len(m.to_binary(reply))} {t['bytes']}]")
        return reply

    say(t["title"])
    say("=" * len(t["title"]))
    say(t["real"])

    head("s1")
    token = issue(owner, agent_id.public, "lamp.*", ["call", "discover"], time.time() + 600,
                  lim={"pct": [0, 60]}, rsc=lamp_id.public, bud={"n": 5})
    cap = {"chain": ["b64:" + m.b64e(token)]}
    note("s1d", n=len(token))

    with serve("127.0.0.1", 0, lamp_id, KeyPair(), host.handle) as server:
        port = server.address[1]
        head("s2")
        conn = connect("127.0.0.1", port, agent_id, static=KeyPair(), expect_peer=lamp_id.public)
        checks.append(("channel", conn.peer_key == lamp_id.public))
        note("s2d")

        head("s3")
        found = conn.request({"v": 1, "op": "discover", "id": conn.next_id(), "cap": cap})
        note("s3d")
        say("     " + catalog_text(found["res"]["items"], lang).replace("\n", "\n     "))
        checks.append(("discover", [i["name"] for i in found["res"]["items"]] == ["lamp.set"]))

        head("s4")
        r = ask(conn, "agent", "lamp.set", {"on": True, "pct": 40}, cap)
        checks.append(("allowed", r["op"] == "result" and state == {"on": True, "pct": 40}))
        note("s4d")
        note("s4n")
        full, cap = cap, {"h": "b64:" + m.b64e(token_hash(token))}

        head("s5")
        r = ask(conn, "agent", "lamp.set", {"pct": 90}, cap)
        checks.append(("limit", r["op"] == "error" and r["err"]["code"] == "denied" and state["pct"] == 40))
        note("s5d", pct=state["pct"])

        head("s6")
        r = ask(conn, "agent", "lamp.set", {"on": False}, cap, meta={"dry": True})
        checks.append(("dry run", r["op"] == "result" and state["on"] is True))
        note("s6d")

        head("s7")
        args = {"pct": 20}
        r = ask(conn, "agent", "lamp.set", args, cap, meta={"rcpt": True})
        receipt = m.b64d(r["meta"]["rcpt"][4:])
        verify_receipt(receipt, lamp_id.public, "lamp.set", args, r["res"], caller=agent_id.public)
        checks.append(("receipt", state["pct"] == 20))
        note("s7d", n=len(receipt))

        head("s8")
        other = connect("127.0.0.1", port, stranger_id, static=KeyPair(), expect_peer=lamp_id.public)
        r = ask(other, "stranger", "lamp.set", {"pct": 5}, full)
        other.close()
        checks.append(("stranger", r["op"] == "error" and state["pct"] == 20))
        note("s8d")

        head("s9")
        gone = conn.request({"v": 1, "op": "call", "id": conn.next_id(), "to": "axl.revoke",
                             "args": revoke_args(revoke(owner, token), [token])})
        r = ask(conn, "agent", "lamp.set", {"pct": 30}, cap)
        checks.append(("withdrawn", gone["op"] == "result" and r["op"] == "error"
                       and r["err"]["code"] == "revoked" and state["pct"] == 20))
        note("s9d")
        conn.close()

    say()
    say(t["end"])
    return checks


def main(argv=None):
    import argparse
    p = argparse.ArgumentParser(prog="python -m volmandaat demo", description=__doc__.split("\n")[0])
    p.add_argument("--lang", choices=sorted(T), default="en")
    a = p.parse_args(argv)
    try:  # a console that cannot show a character must not stop the demo
        sys.stdout.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass
    failed = [name for name, passed in run(a.lang) if not passed]
    if failed:
        print(f"demo steps that did not end as described: {failed}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
