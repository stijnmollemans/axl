"""A hotel that answers a Gibberlink caller, then moves to a Volmandaat channel over the same speaker.

    make -C c sound
    cd python && PYTHONPATH=. python examples/gibberlink_demo.py            # prints the conversation
    cd python && PYTHONPATH=. python examples/gibberlink_demo.py --wav out  # also writes the audio as WAV files

The audio is real ggwave sound, passed from one side to the other in memory. Play the WAV files
next to a phone that runs a ggwave receiver (for example the Waver app of the ggwave project): the
Gibberlink sentences should appear there as text, the Volmandaat packets as unreadable bytes.
"""
import argparse
import os
import sys

from volmandaat import gibberlink as gl
from volmandaat import sound
from volmandaat.explain import explain
from volmandaat.token import Signer


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--wav", metavar="DIR", help="write every transmission as a WAV file in DIR")
    a = p.parse_args(argv)
    if not sound.available():
        print("The ggwave library is not built here: run `make -C c sound` first.")
        return 0
    if a.wav:
        os.makedirs(a.wav, exist_ok=True)
    count, total = [0], [0.0]

    def play(who, pcm, what):
        """Stands in for a speaker: counts the seconds and optionally keeps the audio."""
        count[0] += 1
        secs = len(pcm) / 2 / sound.SAMPLE_RATE
        total[0] += secs
        print(f"  [{secs:4.1f} s] {who}: {what}")
        if a.wav:
            sound.write_wav(os.path.join(a.wav, f"{count[0]:02d}-{who}.wav"), pcm)
        return pcm

    def hear(listener, pcm):
        """Stands in for a microphone. ggwave misses about one transmission in 1,700 even
        without noise; a sender that gets no answer plays it again a moment later."""
        for shift in (0, 300, 500, 700):
            before = listener.modem.received
            out = listener.hear(b"\x00" * (2 * shift) + pcm)
            if listener.modem.received > before:
                return out
        raise SystemExit("a transmission was lost four times in a row")

    print("1. A caller that speaks only Gibberlink asks a question.")
    caller = gl.Translator(sender="K7")
    hotel = gl.Translator(sender="H1")
    question = "Do you have a double room on 14 June, two nights?"
    heard = hear(hotel, play("caller", caller.say(question)[0], question))[0]
    print("     the hotel's agent receives:", explain(heard))
    print("     (marked untrusted: the hotel does not know who spoke, and treats it as a question only)")

    print("2. The hotel answers in Gibberlink. Its answer is a Volmandaat result, spoken as a sentence.")
    result = {"v": 1, "op": "result", "id": 2, "res": {"room": "double", "nights": 2, "total_eur": 240}}
    spoken = hotel.payloads(result)[0].decode().strip()
    back = hear(caller, play("hotel", hotel.say(result)[0], spoken))[0]
    print("     the caller reads:", gl.to_text(back))

    print("3. To book, identity and rights matter. The hotel announces Volmandaat; a Volmandaat caller answers.")
    desk = sound.SoundPeer(Signer(), "NN", initiator=False, modem=hotel.modem)
    guest = sound.SoundPeer(Signer(), "NN", initiator=True, modem=caller.modem)
    desk.beacon()
    print("     the caller hears:", hear(guest, play("hotel", desk.outbox.pop(0), "Volmandaat beacon"))[0])
    guest.start()
    names = {id(guest): "caller", id(desk): "hotel"}
    moved = True
    while moved:
        moved = False
        for src, dst in ((guest, desk), (desk, guest)):
            while src.outbox:
                moved = True
                for event in hear(dst, play(names[id(src)], src.outbox.pop(0), "Volmandaat packet (encrypted)")):
                    if event[0] == "ready":
                        print(f"     {names[id(dst)]}: channel ready, peer key {event[1].hex()[:16]}...")
    booking = {"v": 1, "op": "call", "id": 3, "to": "hotel.book",
               "args": {"room": "double", "date": "2027-06-14", "nights": 2}}
    guest.send(booking)
    got = hear(desk, play("caller", guest.outbox.pop(0), "Volmandaat packet (encrypted)"))[0][1]
    print("     the hotel's agent receives:", explain(got))
    print("     (encrypted and tied to the caller's key; with a capability token the hotel can also check")
    print("      that this caller may book, which Gibberlink text can never prove)")
    print(f"Total sound: {total[0]:.0f} seconds in {count[0]} transmissions.")
    caller.close()
    hotel.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
