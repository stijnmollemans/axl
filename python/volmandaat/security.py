"""The three security modes of Volmandaat, side by side, so the user can choose (SPEC §5.5).

    python -m volmandaat.security                    # the comparison, measured on this machine
    python -m volmandaat.security --lang nl          # in Dutch (also: fr)
    python -m volmandaat.security --keep-years 10 --rules eu      # with a suggestion for your case
    python -m volmandaat.security --json

    from volmandaat.security import compare, advise
    advise(keep_years=10, rules="eu")         # -> ("hybrid", ["years", "rules_eu"])

Volmandaat never picks a mode by itself and never negotiates one on the wire: both ends are configured
with the same mode (link.connect(..., security="hybrid")), so an attacker cannot talk a
connection down to a weaker one.

Volmandaat was conceived by Stijn Mollemans. See NOTICE.
"""
import argparse
import json
import statistics
import sys
import time

from . import message as m
from .noise import Handshake, KemKeyPair, KeyPair, MODES, RESUME_PATTERN, pattern_for, pq_available
from .token import PQSigner, Signer, issue, pq_signatures_available

FACTS = {
    "classic": {"key_exchange": "X25519", "channel_keys": "X25519", "signatures": "Ed25519",
                "nano": True, "datagram": True, "quantum_safe_secrecy": False, "quantum_safe_identity": False,
                "c_core": True},
    "hybrid": {"key_exchange": "X25519 + ML-KEM-768", "channel_keys": "X25519",
               "signatures": "Ed25519, optional ML-DSA-87",
               "nano": False, "datagram": False, "quantum_safe_secrecy": True, "quantum_safe_identity": False,
               "c_core": True},
    "pq": {"key_exchange": "ML-KEM-1024", "channel_keys": "ML-KEM-1024", "signatures": "Ed25519 + ML-DSA-87",
           "nano": False, "datagram": False, "quantum_safe_secrecy": True, "quantum_safe_identity": True,
           "c_core": False},
}
# Measured on a Cortex-M4 with c/bench/stack.c (GCC 13, -Os): what the hybrid handshake needs in the C core.
C_HYBRID = {"flash_bytes": 9000, "stack_bytes": 17200, "state_bytes": 2912}

_T = {
    "en": {
        "title": "Volmandaat security modes, measured on this machine",
        "rows": {"key_exchange": "Key exchange", "channel_keys": "Device keys in the handshake",
                 "signatures": "Signatures (identity, rights)", "handshake": "Handshake (XX), bytes",
                 "messages": "Handshake messages", "ms": "Handshake, CPU both sides",
                 "hello": "Proof of identity (hello), bytes", "token": "One right (token), bytes",
                 "secrecy": "Recorded traffic safe from a future quantum computer",
                 "identity": "Identity and rights safe from a quantum computer",
                 "breaks": "Stays secret if ...", "nano": "Runs on the smallest chips (Nano)",
                 "c_core": "In the C core for chips",
                 "reopen": "Reopening the channel with a ticket, bytes",
                 "reopen_ms": "Reopening, CPU both sides"},
        "c_v": {"classic": "yes, from the smallest chips up", "hybrid": "yes, on chips with about 20 kB of free RAM",
                "pq": "not yet"},
        "yes": "yes", "no": "no",
        "breaks_v": {"classic": "X25519 holds", "hybrid": "X25519 or ML-KEM holds", "pq": "ML-KEM holds"},
        "sig_v": {"hybrid": "Ed25519, ML-DSA-87 optional"},
        "names": {"classic": "classic", "hybrid": "hybrid", "pq": "post-quantum"},
        "suggest": "Suggestion for your case", "because": "because",
        "unavailable": "ML-KEM/ML-DSA not available here (needs cryptography >= 48): only classic was measured.",
        "reasons": {
            "nano": "the device is a Nano chip or the link carries small packets only (LoRa, sound, one UDP "
                    "datagram): the larger handshakes do not fit",
            "psk": "add a pre-shared key (psk=, 32 bytes on both ends): nothing gets bigger, and recorded traffic "
                   "then stays secret from a quantum computer as long as that key stays secret. Or put a gateway "
                   "in front and use hybrid or post-quantum from there on",
            "rules_pure": "your rules ask for post-quantum algorithms without a classical part "
                          "(for example NSA CNSA 2.0, or the Australian ISM)",
            "rules_eu": "European guidance (BSI, ANSSI, the EU's agreed mechanisms) asks to combine ML-KEM with a "
                        "classical algorithm",
            "no_curves": "you do not want to depend on elliptic curves at all",
            "years": "the data must stay secret for years, and traffic recorded today can be decrypted later",
            "default": "it costs about 2 kB and a fraction of a millisecond once per connection, and it is safe "
                       "as long as one of the two algorithms holds",
        },
    },
    "nl": {
        "title": "Beveiligingsmodi van Volmandaat, gemeten op deze machine",
        "rows": {"key_exchange": "Sleuteluitwisseling", "channel_keys": "Toestelsleutels in de handshake",
                 "signatures": "Handtekeningen (identiteit, rechten)", "handshake": "Handshake (XX), bytes",
                 "messages": "Berichten in de handshake", "ms": "Handshake, rekentijd beide kanten",
                 "hello": "Identiteitsbewijs (hello), bytes", "token": "Eén recht (token), bytes",
                 "secrecy": "Opgenomen verkeer veilig voor een toekomstige kwantumcomputer",
                 "identity": "Identiteit en rechten veilig voor een kwantumcomputer",
                 "breaks": "Blijft geheim als ...", "nano": "Draait op de kleinste chips (Nano)",
                 "c_core": "In de C-kern voor chips",
                 "reopen": "Kanaal heropenen met een ticket, bytes",
                 "reopen_ms": "Heropenen, rekentijd beide kanten"},
        "c_v": {"classic": "ja, vanaf de kleinste chips", "hybrid": "ja, op chips met ongeveer 20 kB vrij werkgeheugen",
                "pq": "nog niet"},
        "yes": "ja", "no": "nee",
        "breaks_v": {"classic": "X25519 standhoudt", "hybrid": "X25519 of ML-KEM standhoudt",
                     "pq": "ML-KEM standhoudt"},
        "sig_v": {"hybrid": "Ed25519, ML-DSA-87 optioneel"},
        "names": {"classic": "klassiek", "hybrid": "hybride", "pq": "post-quantum"},
        "suggest": "Suggestie voor uw geval", "because": "omdat",
        "unavailable": "ML-KEM/ML-DSA is hier niet beschikbaar (vereist cryptography >= 48): alleen klassiek is gemeten.",
        "reasons": {
            "nano": "het toestel een Nano-chip is of de verbinding alleen kleine pakketten draagt (LoRa, geluid, "
                    "één UDP-datagram): de grotere handshakes passen niet",
            "psk": "u er best een vooraf gedeelde sleutel bij zet (psk=, 32 bytes aan beide kanten): er wordt niets "
                   "groter, en opgenomen verkeer blijft dan ook voor een kwantumcomputer geheim zolang die sleutel "
                   "geheim blijft. Of zet er een gateway voor en gebruik vanaf daar hybride of post-quantum",
            "rules_pure": "uw regels post-quantumalgoritmen zonder klassiek deel vragen "
                          "(bijvoorbeeld NSA CNSA 2.0 of de Australische ISM)",
            "rules_eu": "Europese richtlijnen (BSI, ANSSI, de afgesproken mechanismen van de EU) vragen om ML-KEM "
                        "te combineren met een klassiek algoritme",
            "no_curves": "u helemaal niet van elliptische curven wilt afhangen",
            "years": "de gegevens jaren geheim moeten blijven, en verkeer dat vandaag wordt opgenomen later "
                     "ontcijferd kan worden",
            "default": "het één keer per verbinding ongeveer 2 kB en een fractie van een milliseconde kost, en "
                       "veilig is zolang één van de twee algoritmen standhoudt",
        },
    },
    "fr": {
        "title": "Modes de sécurité de Volmandaat, mesurés sur cette machine",
        "rows": {"key_exchange": "Échange de clés", "channel_keys": "Clés des appareils dans la poignée de main",
                 "signatures": "Signatures (identité, droits)", "handshake": "Poignée de main (XX), octets",
                 "messages": "Messages de la poignée de main", "ms": "Poignée de main, calcul des deux côtés",
                 "hello": "Preuve d'identité (hello), octets", "token": "Un droit (jeton), octets",
                 "secrecy": "Trafic enregistré à l'abri d'un futur ordinateur quantique",
                 "identity": "Identité et droits à l'abri d'un ordinateur quantique",
                 "breaks": "Reste secret si ...", "nano": "Fonctionne sur les plus petites puces (Nano)",
                 "c_core": "Dans le cœur C pour les puces",
                 "reopen": "Rouvrir le canal avec un ticket, octets",
                 "reopen_ms": "Réouverture, calcul des deux côtés"},
        "c_v": {"classic": "oui, dès les plus petites puces", "hybrid": "oui, sur les puces avec environ 20 ko de RAM libre",
                "pq": "pas encore"},
        "yes": "oui", "no": "non",
        "breaks_v": {"classic": "X25519 tient", "hybrid": "X25519 ou ML-KEM tient", "pq": "ML-KEM tient"},
        "sig_v": {"hybrid": "Ed25519, ML-DSA-87 en option"},
        "names": {"classic": "classique", "hybrid": "hybride", "pq": "post-quantique"},
        "suggest": "Suggestion pour votre cas", "because": "parce que",
        "unavailable": "ML-KEM/ML-DSA n'est pas disponible ici (cryptography >= 48 requis) : seul le mode classique "
                       "a été mesuré.",
        "reasons": {
            "nano": "l'appareil est une puce Nano ou la liaison ne porte que de petits paquets (LoRa, son, un seul "
                    "datagramme UDP) : les poignées de main plus grandes n'y tiennent pas",
            "psk": "ajoutez une clé pré-partagée (psk=, 32 octets des deux côtés) : rien ne grossit, et le trafic "
                   "enregistré reste alors secret face à un ordinateur quantique tant que cette clé reste secrète. "
                   "Ou placez une passerelle devant et utilisez l'hybride ou le post-quantique à partir de là",
            "rules_pure": "vos règles demandent des algorithmes post-quantiques sans partie classique "
                          "(par exemple NSA CNSA 2.0 ou l'ISM australien)",
            "rules_eu": "les recommandations européennes (BSI, ANSSI, mécanismes agréés de l'UE) demandent de "
                        "combiner ML-KEM avec un algorithme classique",
            "no_curves": "vous ne voulez dépendre d'aucune courbe elliptique",
            "years": "les données doivent rester secrètes pendant des années, et le trafic enregistré aujourd'hui "
                     "peut être déchiffré plus tard",
            "default": "cela coûte environ 2 ko et une fraction de milliseconde, une fois par connexion, et reste "
                       "sûr tant que l'un des deux algorithmes tient",
        },
    },
}
LANGS = tuple(_T)


def advise(keep_years=0, rules=None, nano=False, no_curves=False):
    """Suggest a mode. Returns (mode, [reason keys]); the reasons are in _T[lang]["reasons"].

    keep_years: how long the data must stay secret. rules: "eu" (guidance that asks for hybrid),
    "pure" (rules that ask for post-quantum only), or None. nano: the device is a Nano chip or
    the link carries small packets only (classic, best with a pre-shared key). no_curves: you do
    not want elliptic curves at all. The suggestion is advice; the choice stays with the user.
    """
    if rules not in (None, "eu", "pure"):
        raise ValueError('rules must be None, "eu" or "pure"')
    if nano:
        return "classic", ["nano", "psk"]
    if rules == "pure":
        return "pq", ["rules_pure"]
    if no_curves:
        return "pq", ["no_curves"]
    reasons = []
    if rules == "eu":
        reasons.append("rules_eu")
    if keep_years and keep_years >= 1:
        reasons.append("years")
    return "hybrid", reasons or ["default"]


def _handshake(mode, base="XX"):
    pattern = pattern_for(base, mode)
    key = KemKeyPair if mode == "pq" else KeyPair
    si, sr = key(), key()
    t0 = time.perf_counter()
    i = Handshake(pattern, True, s=si, rs=sr.public if base in ("IK", "KK") else None, resume=True)
    r = Handshake(pattern, False, s=sr, rs=si.public if base == "KK" else None, resume=True)
    sizes, k = [], 0
    while not (i.complete and r.complete):
        a, b = (i, r) if k % 2 == 0 else (r, i)
        msg = a.write(b"")
        sizes.append(len(msg))
        b.read(msg)
        k += 1
    return sizes, (time.perf_counter() - t0) * 1000, i.result


def _reopen(transport):
    """Reopen a channel with its ticket (SPEC §5.8): bytes of the two handshake messages and of the
    initiator's confirmation, and CPU time of both sides."""
    tid, key = transport.take_ticket()
    t0 = time.perf_counter()
    i = Handshake(RESUME_PATTERN, True, psk=key)
    r = Handshake(RESUME_PATTERN, False, psk=lambda rs: key)
    m1 = i.write(tid)
    r.read(m1)
    m2 = r.write(b"")
    i.read(m2)
    m3 = i.result.encrypt(b"")          # shows the responder that the initiator holds the ticket
    r.result.decrypt(m3)
    return len(m1) + len(m2) + len(m3), (time.perf_counter() - t0) * 1000


def compare(repeat=15):
    """Measure the three modes here: bytes and CPU time of the handshake, size of hello and of
    one capability token. Modes that this installation cannot run are left out."""
    from .session import Session
    out = {}
    for mode in MODES:
        if mode != "classic" and not (pq_available() and pq_signatures_available()):
            continue
        runs = [_handshake(mode) for _ in range(max(1, repeat))]
        sizes, _, transport = runs[0]
        again = [_reopen(r[2]) for r in runs[1:]] + [_reopen(_handshake(mode)[2])]
        pqs = PQSigner() if mode == "pq" else None
        hello = len(m.to_binary(Session(transport, Signer(), pq_signer=pqs).hello()))
        holder = PQSigner() if mode == "pq" else None
        token = len(issue(Signer(), Signer().public, "ledger.*", ["call"], time.time() + 3600,
                          pq=pqs, aud_pq=holder.id if holder else None))
        out[mode] = dict(FACTS[mode], pattern=pattern_for("XX", mode), handshake_bytes=sum(sizes),
                         handshake_messages=len(sizes), handshake_ms=round(statistics.median(r[1] for r in runs), 2),
                         hello_bytes=hello, token_bytes=token, reopen_bytes=again[0][0], reopen_messages=3,
                         reopen_ms=round(statistics.median(a[1] for a in again), 2))
    return out


def shared_key(base="XX"):
    """What a pre-shared key adds to the classic handshake: bytes without and with it."""
    import os
    out = {}
    for psk in (None, os.urandom(32)):
        pattern = pattern_for(base, "classic", psk=psk is not None)
        si, sr = KeyPair(), KeyPair()
        i = Handshake(pattern, True, s=si, rs=sr.public if base in ("IK", "KK") else None, psk=psk)
        r = Handshake(pattern, False, s=sr, rs=si.public if base == "KK" else None, psk=psk)
        sizes = []
        for k in range(len(i.msgs)):
            a, b = (i, r) if k % 2 == 0 else (r, i)
            msg = a.write(b"")
            sizes.append(len(msg))
            b.read(msg)
        out["with_key" if psk else "without_key"] = {"pattern": pattern, "handshake_bytes": sum(sizes)}
    return out


def render(data, lang="en", suggestion=None):
    """The comparison as plain text for a terminal."""
    t = _T[lang]
    yn = lambda b: t["yes"] if b else t["no"]  # noqa: E731
    modes = list(data)
    rows = [("", [t["names"][x] for x in modes]),
            (t["rows"]["key_exchange"], [data[x]["key_exchange"] for x in modes]),
            (t["rows"]["channel_keys"], [data[x]["channel_keys"] for x in modes]),
            (t["rows"]["signatures"], [t["sig_v"].get(x, data[x]["signatures"]) for x in modes]),
            (t["rows"]["breaks"], [t["breaks_v"][x] for x in modes]),
            (t["rows"]["secrecy"], [yn(data[x]["quantum_safe_secrecy"]) for x in modes]),
            (t["rows"]["identity"], [yn(data[x]["quantum_safe_identity"]) for x in modes]),
            (t["rows"]["nano"], [yn(data[x]["nano"]) for x in modes]),
            (t["rows"]["c_core"], [t["c_v"][x] for x in modes]),
            (t["rows"]["handshake"], [f"{data[x]['handshake_bytes']:,}" for x in modes]),
            (t["rows"]["messages"], [str(data[x]["handshake_messages"]) for x in modes]),
            (t["rows"]["ms"], [f"{data[x]['handshake_ms']} ms" for x in modes]),
            (t["rows"]["hello"], [f"{data[x]['hello_bytes']:,}" for x in modes]),
            (t["rows"]["token"], [f"{data[x]['token_bytes']:,}" for x in modes]),
            (t["rows"]["reopen"], [f"{data[x]['reopen_bytes']:,}" for x in modes]),
            (t["rows"]["reopen_ms"], [f"{data[x]['reopen_ms']} ms" for x in modes])]
    w0 = max(len(r[0]) for r in rows)
    ws = [max(len(r[1][i]) for r in rows) for i in range(len(modes))]
    lines = [t["title"], ""]
    for label, cells in rows:
        lines.append("  ".join([label.ljust(w0)] + [c.ljust(ws[i]) for i, c in enumerate(cells)]).rstrip())
    if len(modes) < len(MODES):
        lines += ["", t["unavailable"]]
    if suggestion:
        mode, reasons = suggestion
        lines += ["", f"{t['suggest']}: {t['names'][mode]} (security=\"{mode}\"), {t['because']} "
                      + "; ".join(t["reasons"][r] for r in reasons) + "."]
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m volmandaat.security", description=__doc__.split("\n")[0])
    p.add_argument("--lang", default="en", choices=LANGS)
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.add_argument("--keep-years", type=float, help="how long your data must stay secret")
    p.add_argument("--rules", choices=["eu", "pure"],
                   help="eu: guidance that asks for hybrid (BSI, ANSSI, EU); pure: rules that ask for "
                        "post-quantum only (NSA CNSA 2.0, Australian ISM)")
    p.add_argument("--nano", action="store_true", help="a Nano chip, or small packets only (LoRa, sound)")
    p.add_argument("--no-curves", action="store_true", help="you do not want elliptic curves at all")
    a = p.parse_args(argv)
    asked = a.keep_years is not None or a.rules or a.nano or a.no_curves
    suggestion = advise(a.keep_years or 0, a.rules, a.nano, a.no_curves) if asked else None
    data = compare()
    if a.json:
        out = {"modes": data}
        if suggestion:
            out["suggestion"] = {"mode": suggestion[0], "reasons": suggestion[1]}
        print(json.dumps(out, indent=1))
    else:
        print(render(data, a.lang, suggestion))


if __name__ == "__main__":
    main(sys.argv[1:])
