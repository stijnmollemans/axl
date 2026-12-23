"""Translator between Gibberlink and Volmandaat, in both directions.

Gibberlink (github.com/PennyroyalTea/gibberlink, MIT) is the 2025 demo in which two voice agents
switch from speech to ggwave tones. What it puts on the air is plain text:

    <sender id> "$" <sentence>        e.g.  K7$Do you have rooms on 14 June?

sent as one ggwave transmission (protocol "audible fast" or "audible fastest", 48 kHz, at most 140
bytes). The sender id is two characters (0-9, A-Z) that a device uses to ignore its own echo. There
is no encryption, no identity and no check that the text arrived unchanged. (Format read from the
demo source, commit 693ef3e of 2025-07-28.)

What the translator does:

    Gibberlink -> Volmandaat   every received sentence becomes a Volmandaat `event` to "gibberlink" whose text and
                        sender are marked $untrusted: it is something an unknown party said, never an
                        instruction and never proof of a right.
    Volmandaat -> Gibberlink   a message is spoken as text. An event to "gibberlink" is spoken as its text;
                        any other message is spoken in its sentence form (volmandaat.explain), for example
                        "Call hotel.book with nights = 2 (#7)." Capability tokens and `ext` are never
                        spoken: everyone in the room can hear a Gibberlink sentence.

Use it as a gateway: keep the Gibberlink side for talking to agents that only speak Gibberlink, and
do anything that needs certainty (who is calling, what they may do) on a Volmandaat channel.

    t = Translator()
    for msg in t.hear(pcm_from_microphone): ...        # Volmandaat events
    for pcm in t.say("Two nights, EUR 240 in total."): ...  # audio to play

Command line (WAV files, 16-bit mono):

    python -m volmandaat.gibberlink say "Two nights, EUR 240." out.wav
    python -m volmandaat.gibberlink listen in.wav
"""
import argparse
import json
import os
import re
import sys

from . import message as m
from .explain import explain
from .sound import MAX_PAYLOAD, MIN_RELIABLE, Modem, SoundError, is_axl, read_wav, write_wav

TOPIC = "gibberlink"
_ID = re.compile(r"[0-9A-Z]{1,2}")
_ID_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def new_id():
    """A random two-character sender id, as the demo makes one."""
    a, b = os.urandom(2)
    return _ID_CHARS[a % 36] + _ID_CHARS[b % 36]


def pack(sender, text):
    """The ggwave payload for one Gibberlink sentence. Short sentences are padded with spaces to
    15 bytes, because ggwave sometimes delivers shorter payloads wrongly (see volmandaat.sound)."""
    if not (isinstance(sender, str) and _ID.fullmatch(sender)):
        raise SoundError("a Gibberlink sender id is one or two characters from 0-9 and A-Z")
    if not isinstance(text, str) or not text.strip():
        raise SoundError("text must not be empty")
    payload = f"{sender}${text}".encode()
    if len(payload) > MAX_PAYLOAD:
        raise SoundError(f"sentence is {len(payload)} bytes with its id; one transmission carries {MAX_PAYLOAD} "
                         "(use split)")
    return payload.ljust(MIN_RELIABLE, b" ")


def unpack(payload):
    """(sender, text) of a received payload. sender is None when the text has no id in front
    (plain ggwave text from another application)."""
    text = bytes(payload).decode("utf-8", "replace")
    head, sep, rest = text.partition("$")
    if sep and _ID.fullmatch(head):
        return head, rest.strip()
    return None, text.strip()


def split(text, limit):
    """Cut text into pieces of at most `limit` bytes of UTF-8, at spaces where possible."""
    if limit < 8:
        raise SoundError("limit is too small")
    pieces, rest = [], text.strip()
    while len(rest.encode()) > limit:
        cut = len(rest.encode()[:limit].decode("utf-8", "ignore"))
        space = rest.rfind(" ", 0, cut + 1)
        if space > cut // 2:
            cut = space
        pieces.append(rest[:cut].strip())
        rest = rest[cut:].strip()
    if rest:
        pieces.append(rest)
    return pieces


def to_axl(payload, msg_id):
    """The Volmandaat event for one received Gibberlink payload."""
    sender, text = unpack(payload)
    res = {"text": {"$untrusted": text}}
    if sender is not None:
        res["from"] = {"$untrusted": sender}
    return m.validate({"v": m.VERSION, "op": "event", "id": msg_id, "to": TOPIC, "res": res})


def to_text(msg, lang="en"):
    """The sentence to speak for a Volmandaat message (see the module text)."""
    m.validate(msg)
    if msg["op"] == "event" and msg.get("to") == TOPIC and isinstance(msg.get("res"), dict):
        text = msg["res"].get("text")
        if isinstance(text, dict) and set(text) == {"$untrusted"}:
            text = text["$untrusted"]
        if isinstance(text, str) and text.strip():
            return text.strip()
    spoken = {k: v for k, v in msg.items() if k not in ("cap", "ext")}
    return explain(spoken, lang)


class Translator:
    """Hears and speaks Gibberlink; talks Volmandaat messages to the caller.

    sender: our two-character id (random by default). Sentences that carry it are our own echo
    and are ignored. protocol: "audible-fast" (the demo's default) or another ggwave protocol.
    """

    def __init__(self, modem=None, sender=None, lang="en", protocol="audible-fast"):
        self.sender = sender or new_id()
        if not _ID.fullmatch(self.sender):
            raise SoundError("a Gibberlink sender id is one or two characters from 0-9 and A-Z")
        self.modem = modem or Modem(protocol=protocol)
        self.protocol, self.lang = protocol, lang
        self._next_id = 1

    def hear_payload(self, payload):
        """One ggwave payload -> a Volmandaat event, or None for Volmandaat packets, our own echo and blanks."""
        if is_axl(payload):
            return None
        sender, text = unpack(payload)
        if sender == self.sender or not text:
            return None
        msg = to_axl(payload, self._next_id)
        self._next_id += 1
        return msg

    def hear(self, pcm):
        """Captured audio -> list of Volmandaat events."""
        return [msg for msg in map(self.hear_payload, self.modem.feed(pcm)) if msg is not None]

    def payloads(self, what):
        """The ggwave payloads for a sentence (str) or a Volmandaat message (dict)."""
        text = what if isinstance(what, str) else to_text(what, self.lang)
        limit = MAX_PAYLOAD - len(self.sender) - 1
        return [pack(self.sender, piece) for piece in split(text, limit)]

    def say(self, what):
        """A sentence or a Volmandaat message -> list of audio (one item per transmission)."""
        return [self.modem.encode(p, self.protocol) for p in self.payloads(what)]

    def close(self):
        self.modem.close()


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m volmandaat.gibberlink", description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("say", help="write a WAV file that says a sentence in Gibberlink")
    s.add_argument("text")
    s.add_argument("wav")
    s.add_argument("--id", default=None, help="sender id, two characters (random by default)")
    s.add_argument("--protocol", default="audible-fast")
    ls = sub.add_parser("listen", help="print the Volmandaat events for the Gibberlink sentences in a WAV file")
    ls.add_argument("wav")
    a = p.parse_args(argv)
    try:
        if a.cmd == "say":
            t = Translator(sender=a.id, protocol=a.protocol)
            pcm = b"".join(t.say(a.text))
            write_wav(a.wav, pcm, t.modem.sample_rate)
            print(f"{a.wav}: {t.modem.seconds(pcm):.1f} s, sender id {t.sender}")
        else:
            pcm, rate = read_wav(a.wav)
            t = Translator(modem=Modem(sample_rate=rate))
            for msg in t.hear(pcm + b"\x00" * rate):
                print(json.dumps(msg, ensure_ascii=False))
    except (SoundError, m.VolmandaatError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
