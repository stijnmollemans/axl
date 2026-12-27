# Volmandaat over geluid, en de Gibberlink-vertaler

Twee toestellen met een luidspreker en een microfoon kunnen Volmandaat spreken zonder netwerk: een gsm en
een kiosk, twee spraakagenten die elkaar via luidsprekers horen, een tablet en een machine op de
werkvloer. De tonen komen van [ggwave](https://github.com/ggerganov/ggwave) (MIT), dezelfde modem
die de Gibberlink-demo gebruikt. Volmandaat voegt toe wat ggwave en Gibberlink niet hebben: versleuteling,
bewijs van wie spreekt, rechten die gecontroleerd kunnen worden en bescherming tegen opnames die
opnieuw worden afgespeeld.

Stand: Python-referentie, toegevoegd op 19 december 2026. Getest op echte ggwave-audio die in het
geheugen wordt doorgegeven, met en zonder toegevoegde ruis. **We hebben het nog niet getest via
echte luidsprekers en microfoons, en ook niet tegen een draaiende Gibberlink-agent.** De vertaler
volgt de gepubliceerde broncode van de demo.

## Bouwen en proberen

    make -C c sound                         # bouwt de ggwave-modem (C++11), ongeveer één seconde
    cd python
    PYTHONPATH=. python examples/gibberlink_demo.py --wav out
    PYTHONPATH=. python -m volmandaat.gibberlink say "Twee nachten, 240 euro in totaal." hallo.wav
    PYTHONPATH=. python -m volmandaat.gibberlink listen hallo.wav

Met `--wav out` wordt elke uitzending als WAV-bestand bewaard. Speel een van de Gibberlink-bestanden
af naast een gsm met een ggwave-ontvanger, bijvoorbeeld de app Waver van het ggwave-project. De zin
zou daar moeten verschijnen. Dat is de snelste manier om de vertaler op echte toestellen na te
kijken.

ggwave zit in `c/third_party/ggwave` (versie 0.4.3), dus er wordt niets gedownload. De Python-module
laadt de gebouwde bibliotheek met `ctypes` en heeft geen extra Python-afhankelijkheid. Gebouwd en
getest in CI op Linux (x86-64 en ARM64) en macOS. Op Windows moet de bibliotheek met de hand gebouwd
worden (`make sound SOUNDLIB=build/ggwave.dll` met MinGW). Dat hebben we niet getest.

De module opent zelf geen geluidskaart. Ze geeft 16-bit mono-audio om af te spelen en neemt de audio
die u hebt opgenomen, en werkt dus met elke audiobibliotheek of met bestanden.

## Wat het kost in tijd

Gemeten met ggwave 0.4.3 op het protocol "audible fast" (de standaard van Gibberlink):

| Stap | Geluid | Tijd |
| --- | --- | --- |
| Baken "hier wordt Volmandaat gesproken" | 16 bytes | 1,9 s |
| Versleuteld kanaal openen tussen onbekenden (`NN`) | 2 uitzendingen | 7 s |
| Beide identiteiten bewijzen (`hello` in beide richtingen) | 4 uitzendingen | 20 s extra |
| Eén korte opdracht, bijvoorbeeld `lamp.set on = true` | 1 uitzending | 3,7 s |
| Eén Gibberlink-zin van 50 tekens | 1 uitzending | 4 s |

"Audible fastest" neemt de helft tot twee derde van die tijden. De ultrasone protocollen zijn even
snel en onhoorbaar, maar vragen luidsprekers en microfoons die 15 tot 20 kHz halen.

Geluid is traag. Gebruik het om elkaar te vinden en sleutels af te spreken, en schakel daarna over
op een netwerkverbinding als die er is (SPEC §8, stap 5).

## Regels die het veilig houden

- Alleen de klassieke beveiligingsmodus past. Een hybride of post-quantumsleutel (1.184 bytes of
  meer) zou minuten geluid kosten. Gebruik `hybrid` of `pq` na de overstap naar een netwerk.
- `hello` staat standaard aan. `NN` met `hello=False` geeft een versleuteld maar anoniem kanaal.
  Aanvaard daarop geen tokens.
- Tussen onbekenden bewijst `hello` dat één en dezelfde partij het hele gesprek lang een sleutel
  bezit. Het zegt niet wie die partij is. Leg de sleutel vast (`expect_peer`) of vraag een token
  wanneer dat belangrijk is.
- Een opname die opnieuw wordt afgespeeld wordt geweigerd, net als een pakket waarvan bytes
  veranderd zijn. Beide zijn getest.
- Twee toestellen mogen niet tegelijk spelen. De handshake wisselt vanzelf af. Daarna moet uw
  toepassing dat doen.
- Een toestel hoort zijn eigen luidspreker. Zijn eigen pakketten worden herkend en genegeerd.

## Wat we over ggwave geleerd hebben

De foutcorrectie van ggwave zelf is niet te vertrouwen voor korte berichten. Op een zuivere
digitale lus, zonder enige ruis, kwamen berichten korter dan 15 bytes soms als andere bytes aan,
zonder foutmelding:

| Bericht | Fout op "audible fast" | Fout op "audible fastest" |
| --- | --- | --- |
| 3 bytes | 29 van 100 | 34 van 100 |
| 8 bytes | 4 van 100 | 5 van 100 |
| 15, 20 en 33 bytes | telkens 0 van 300 | telkens 0 van 300 |

Volmandaat-pakketten zijn minstens 33 bytes en worden door de versleuteling gecontroleerd. Een fout
pakket wordt dus weggegooid en nooit uitgevoerd. Daarom is ook het baken 16 bytes lang, met een
eigen controle. Gibberlink heeft zo'n controle niet, dus een korte Gibberlink-zin kan als een andere
zin aankomen. De vertaler vult zijn eigen korte zinnen aan tot 15 bytes, en alles wat hij ontvangt
krijgt het merk "onbetrouwbaar".

ggwave mist af en toe ook een hele uitzending. Op een zuivere lus gingen 10 van 17.000 pakketten van
33 tot 140 bytes verloren, ongeveer één op 1.700. Welke dat zijn, hangt af van de exacte samples. Op
"ultrasound-normal" stuurden we daarna 12.999 pakketten, elk tot vier keer. De eerste keer gingen er
19 verloren. Daarvan gingen er 7 (één pakket op 1.900) elke keer verloren, hoe vaak we ze ook op
hetzelfde volume afspeelden. Alle 7 kwamen door op elk van twaalf andere volumes.

`SoundPeer.retry()` herhaalt daarom de handshake en `hello` enkele milliseconden verschoven en iets
zachter of luider. Daarna moet uw toepassing een verzoek dat geen antwoord kreeg herhalen, met
`meta.idem` als het maar één keer mag gebeuren.

In een simulatie met toegevoegde witte ruis, van 20 dB stiller dan het signaal tot 5 dB luider,
kwamen 299 van de 300 pakketten van 64 bytes aan. Een gesimuleerde telefoonlijn (300 tot 3.400 Hz)
hield alle 40 pakketten tegen, want de hoorbare tonen van ggwave liggen tussen 1,9 en 6,3 kHz.
Geluid over een klassiek telefoongesprek vraagt dus andere tonen. Dat staat als open vraag op de
roadmap.

## De Gibberlink-vertaler

Gibberlink zet gewone tekst in de lucht: een afzender van twee tekens, een `$` en een zin
(`K7$Do you have rooms on 14 June?`). Het heeft geen versleuteling, geen identiteit en geen
controle.

| Richting | Wat er gebeurt |
| --- | --- |
| Gibberlink naar Volmandaat | De zin wordt een Volmandaat-`event` naar `gibberlink`. Tekst en afzender krijgen het merk `$untrusted`, want een onbekende partij zei het. Het is nooit een opdracht en nooit een bewijs van een recht. |
| Volmandaat naar Gibberlink | Een `event` naar `gibberlink` wordt uitgesproken als zijn tekst. Elk ander bericht wordt uitgesproken in zijn zinsvorm, bijvoorbeeld `Roep hotel.book aan met nights = 2 (#7).` Tokens en `ext` worden nooit uitgesproken, want iedereen in de ruimte kan meeluisteren. |

Volmandaat-pakketten en Gibberlink-zinnen kunnen dezelfde luidspreker delen. Een Volmandaat-pakket kan nooit als
tekst gelezen worden, en vreemde tekst wordt aan de vertaler doorgegeven.

Codevoorbeelden en de lijst van gebeurtenissen staan in de Engelse handleiding:
[sound.md](sound.md).

## Nog niet gedaan

- Tests via echte luidsprekers, microfoons en ruimtes.
- Een test tegen een draaiende Gibberlink-agent.
- Een C-voorbeeld voor ESP32 en RP2040 (ggwave heeft ontvangers voor beide).
- Tonen die door een klassieke telefoonlijn gaan.
- Volmandaat in de browser, zodat een gsm niets moet installeren (ggwave bestaat ook als WebAssembly).
