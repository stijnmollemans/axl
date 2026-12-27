# Volmandaat over sound, and the Gibberlink translator

Two devices that have a loudspeaker and a microphone can talk Volmandaat without any network: a phone and
a kiosk, two voice agents on a call through speakers, a tablet and a machine on a shop floor. The
tones come from [ggwave](https://github.com/ggerganov/ggwave) (MIT), the same modem that the
Gibberlink demo uses. Volmandaat adds what ggwave and Gibberlink do not have: encryption, proof of who is
speaking, rights that can be checked, and protection against replayed recordings.

Status: Python reference, added on 2026-12-19. Tested on real ggwave audio passed in memory, with
and without added noise. **We have not yet tested it through real loudspeakers and microphones, or
against a running Gibberlink agent.** The translator follows the published source of the demo.

## Build and try

    make -C c sound                         # builds the ggwave modem (C++11), about one second
    cd python
    PYTHONPATH=. python examples/gibberlink_demo.py --wav out
    PYTHONPATH=. python -m volmandaat.gibberlink say "Two nights, EUR 240 in total." hello.wav
    PYTHONPATH=. python -m volmandaat.gibberlink listen hello.wav

`--wav out` writes every transmission as a WAV file. Play one of the Gibberlink files next to a
phone with a ggwave receiver, for example the Waver app of the ggwave project. The sentence should
appear there. This is the quickest way to check the translator on real hardware.

ggwave is included in `c/third_party/ggwave` (version 0.4.3), so nothing is downloaded. The Python
module loads the built library with `ctypes`, and it has no extra Python dependency. Built and
tested in CI on Linux (x86-64 and ARM64) and macOS. On Windows the library has to be built by hand
(`make sound SOUNDLIB=build/ggwave.dll` with MinGW). We have not tested that.

The module never opens an audio device. It gives you 16-bit mono audio to play and takes the audio
you recorded, so it works with any audio library or with files.

## What it costs in time

Measured with ggwave 0.4.3 on the protocol "audible fast" (the Gibberlink default):

| Step | Sound | Time |
| --- | --- | --- |
| Beacon "Volmandaat spoken here" | 16 bytes | 1.9 s |
| Open an encrypted channel between strangers (`NN`) | 2 transmissions | 7 s |
| Prove both identities (`hello` in both directions) | 4 transmissions | 20 s more |
| One short call, for example `lamp.set on = true` | 1 transmission | 3.7 s |
| One Gibberlink sentence of 50 characters | 1 transmission | 4 s |

"Audible fastest" takes between half and two thirds of these times. The ultrasound protocols have the same
speeds and cannot be heard, but need loudspeakers and microphones that reach 15 to 20 kHz.

Sound is slow. Use it to meet and to agree on keys, then hand off to a network link when there is
one (SPEC §8, step 5).

## Rules that keep it safe

- Only the classic security mode fits. A hybrid or post-quantum key (1,184 bytes or more) would
  take minutes of sound. Use `hybrid` or `pq` after the hand-off to a network link.
- `hello` is on by default. `NN` with `hello=False` gives an encrypted but anonymous channel. Do not
  accept capability tokens on it.
- Between strangers, `hello` proves that one and the same party holds a key for the whole
  conversation. It does not tell you who that party is. Pin the key (`expect_peer`) or ask for a
  capability token when that matters.
- A recording that is played again is refused (replay window), and so is a packet whose bytes
  were changed. Both are tested.
- Two devices must not play at the same time. The handshake takes turns by itself. After that your
  application must do it.
- A device hears its own loudspeaker. Its own packets are recognised and dropped.

## What we found out about ggwave

ggwave's own error correction cannot be trusted for short payloads. On a clean digital loop, with
no noise at all, payloads under 15 bytes sometimes came out as different bytes, without an error:

| Payload | Wrong on "audible fast" | Wrong on "audible fastest" |
| --- | --- | --- |
| 3 bytes | 29 of 100 | 34 of 100 |
| 8 bytes | 4 of 100 | 5 of 100 |
| 15, 20 and 33 bytes | 0 of 300 each | 0 of 300 each |

Volmandaat packets are at least 33 bytes and are checked by the encryption, so a wrong packet is
dropped and never acted on. That is also why the beacon is 16 bytes long and has its own check.
Gibberlink has no such check, so a short Gibberlink sentence can arrive as a different sentence. The
translator pads its own short sentences to 15 bytes, and everything it receives is marked untrusted.

ggwave also misses a whole transmission now and then. On a clean loop it lost 10 of 17,000 packets
of 33 to 140 bytes, about one in 1,700. Which one depends on the exact samples. On
"ultrasound-normal" we then sent 12,999 packets, each up to four times. The first time 19 were lost.
Of those, 7 (one packet in 1,900) were lost every time, however often we played them at the same
volume. All 7 got through at each of twelve other volumes.

`SoundPeer.retry()` therefore repeats the handshake and `hello` a few milliseconds off and a little
softer or louder. After that your application must repeat a request that got no answer, with
`meta.idem` when it must happen only once.

In a simulation with added white noise, from 20 dB quieter than the signal to 5 dB louder, 299 of
300 packets of 64 bytes arrived. A simulated telephone line (300 to 3,400 Hz) stopped all 40 packets
sent through it, because ggwave's audible tones lie between 1.9 and 6.3 kHz. Sound over a classic
phone call therefore needs another set of tones. That is an open question on the roadmap.

## The Gibberlink translator

Gibberlink puts plain text on the air: a two-character sender id, a `$`, and a sentence
(`K7$Do you have rooms on 14 June?`). It has no encryption, no identity and no check.

| Direction | What happens |
| --- | --- |
| Gibberlink to Volmandaat | The sentence becomes a Volmandaat `event` to `gibberlink`. Text and sender id are marked `$untrusted`, because an unknown party said it. It is never an instruction and never proof of a right. |
| Volmandaat to Gibberlink | An `event` to `gibberlink` is spoken as its text. Any other message is spoken in its sentence form, for example `Call hotel.book with nights = 2 (#7).` Capability tokens and `ext` are never spoken, because everyone in the room can hear it. |

```python
from volmandaat import gibberlink

t = gibberlink.Translator()                 # picks a random sender id
for msg in t.hear(recorded_audio):          # Volmandaat events, one per sentence heard
    ...
for audio in t.say("Two nights, EUR 240 in total."):
    play(audio)
for audio in t.say({"v": 1, "op": "result", "id": 7, "res": {"rooms": 3}}):
    play(audio)                             # says "Result rooms = 3 (#7)."
```

Volmandaat packets and Gibberlink sentences can share one loudspeaker. A Volmandaat packet can never be read as
text (its first byte cannot start UTF-8), and `SoundPeer.hear` hands foreign text to you as
`("text", payload)` so that you can give it to the translator.

## Volmandaat over sound

```python
from volmandaat import sound
from volmandaat.token import Signer

a = sound.SoundPeer(Signer(), "NN", initiator=True)
b = sound.SoundPeer(Signer(), "NN")
a.start()                                   # a.outbox now holds audio to play
# play each item of a.outbox; give what b's microphone recorded to b.hear(audio); and back
a.send({"v": 1, "op": "call", "id": 1, "to": "lamp.set", "args": {"on": True}})
```

`hear` returns events: `("beacon", info)`, `("ready", peer_key)`, `("message", msg)`,
`("text", payload)`, `("dropped", reason)` and `("failed", reason)`. When the channel is not ready
and no answer comes, call `retry()`. A message longer than one transmission is sent in equal pieces
and joined again. The limit is 600 bytes per message.

## Not done yet

- Tests through real loudspeakers, microphones and rooms.
- A test against a running Gibberlink agent.
- A C example for ESP32 and RP2040 (ggwave has receivers for both).
- Tones that pass a classic telephone line.
- Volmandaat in the browser, so that a phone needs no install (ggwave also exists as WebAssembly).
