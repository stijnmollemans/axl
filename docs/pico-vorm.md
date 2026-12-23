# Pico: Volmandaat op een 8-bitchip van een paar euro

*Ook in het [Engels](pico.md) en het [Frans](forme-pico.md). Specificatie:
[SPEC §5.7](../SPEC.md#57-pico-an-installed-key-instead-of-a-handshake). Beslist door Stijn Mollemans
op 2026-12-19 en dezelfde dag gebouwd. Gemeten in een simulator, nog niet op een echte chip;
alleen binnen het project nagekeken.*

Een 8-bitchip, het soort dat in een Arduino Uno of in een goedkope sensor zit, kan niet wat
elk ander Volmandaat-toestel doet bij het begin van een verbinding: met publieke-sleutelrekenwerk verse
sleutels afspreken. We hebben het gemeten. Eén stap duurt 4,5 seconden, één handtekening
controleren 6,1 seconden, en de code alleen al is drie keer zo groot als het geheugen van de
chip. Tot nu toe had zo'n chip een adapter naast zich nodig.

Dezelfde chip verzegelt een kort bericht in 15 milliseconden. Pico gebruikt alleen dat. Eén keer,
over een kabel, wordt een sleutel in de chip geschreven wanneer hij aan zijn gateway gekoppeld
wordt. Daarna spreekt de chip zelf Volmandaat.

## Wat je opgeeft, in gewone woorden

Lees dit eerst. Pico is op drie punten zwakker dan elk ander Volmandaat-profiel, en dat is een bewuste keuze.

| | Elk ander Volmandaat-toestel | Een Pico-toestel |
| --- | --- | --- |
| **Als iemand het toestel openmaakt en de sleutel uitleest** | Hij kan dat toestel vanaf dan gebruiken. Wat hij vroeger heeft opgenomen blijft geheim, omdat de sleutels van elke sessie weggegooid zijn. | Hij kan ook **alles lezen wat hij ooit van dat toestel heeft opgenomen**, en alles wat hij later opneemt. Dit is de voornaamste prijs. |
| **Aan wie het toestel kan bewijzen wie het is** | Aan iedereen, met een handtekening. | Alleen aan zijn eigen gateway, die dezelfde sleutel heeft. |
| **Wie de rechten controleert** | Het toestel zelf controleert elk ondertekend recht. | De gateway controleert ze. De chip gehoorzaamt wie zijn sleutel heeft, binnen grenzen die vast in zijn eigen programma staan. |
| **Pakketten die in de verkeerde volgorde aankomen** | Aanvaard binnen een venster. | Geweigerd. Pico is voor één sprong: een kabel of één radioverbinding. |

Wat hetzelfde blijft:

- Niemand zonder de sleutel kan een pakket lezen, veranderen of een opname opnieuw afspelen. Een
  opname van gisteren opent vandaag niets, ook niet na een stroomonderbreking.
- Een vreemde die een openingspakket stuurt, verbreekt niets.
- Eén opengemaakt toestel legt alleen dat toestel bloot: elk toestel heeft zijn eigen sleutel.
- Er is geen publieke-sleutelrekenwerk, dus hier valt niets te breken voor een kwantumcomputer.
- Rechten, ondertekende grenzen, precies-één-keer en het logboek werken zoals overal in Volmandaat; ze
  zitten in de gateway.

**Gebruik Pico** voor een chip die niets sterkers aankan, die iets kleins meet of schakelt, en
die het niet waard is om met een soldeerbout open te maken: een diepvriesthermometer, een
deurcontact, een pomp, een lamp. **Gebruik Pico niet** voor een toestel dat het Nano-profiel
aankan (elke 32-bit microcontroller: die moet Nano gebruiken), voor iets waarvan een opname van
jaren geheim moet blijven ook als een toestel gestolen wordt, of voor een toestel dat aan
anderen moet bewijzen wie het is.

## Hoe het werkt

Koppelen, één keer, over een kabel op de werkbank: de gateway maakt 32 willekeurige bytes (de
sleutel) en 8 willekeurige bytes (een label, niet geheim) en schrijft beide in het toestel.

Een sessie kost twee korte pakketten en geen noemenswaardig rekenwerk:

```
gateway                                             toestel
open     0x50, label, 8 verse willekeurige bytes --->
         <---   0x51, label, 8 bytes die nooit terugkomen, bewijs   accept
data     0x53, teller, verzegeld Volmandaat-bericht     --->
         <---   0x54, teller, verzegeld Volmandaat-bericht                 data
```

Elk pakket wordt verzegeld met XChaCha20-Poly1305 onder de geïnstalleerde sleutel. Dat is een
standaardcijfer (dat van libsodium en Monocypher), gebruikt zoals het is. Wat van ons is, is
klein: hoe de nonce samengesteld wordt en wanneer een nieuwe sessie de oude vervangt. De nonce
van 24 bytes bestaat uit de 8 bytes van de gateway, de 8 bytes van het toestel, het pakkettype
en de teller. De 8 bytes van het toestel zijn zijn opstartteller en het nummer van de sessie
sinds die opstart, zodat geen nonce ooit twee keer gebruikt wordt. Het bewijs toont de gateway
dat het toestel de sleutel heeft en precies dit openingspakket gezien heeft.

In een datapakket zit een gewoon Volmandaat-bericht van ten hoogste 128 bytes. Het toestel kent `call`
en antwoordt met `result` of `error`, in gehele getallen (tienden van een graad, niet 18,7).

Groottes: 18 + 34 bytes om een sessie te openen, 21 bytes rond elk bericht.

## Gemeten

Het voorbeeldtoestel ([`c/examples/pico_freezer.c`](../c/examples/pico_freezer.c), een
diepvriesthermometer met een alarmgrens) gebouwd als firmware voor een **ATmega328P**: 32 kB
programmageheugen, 2 kB RAM, 16 MHz. `make -C c avr-pico` herhaalt het (vraagt `gcc-avr`,
`avr-libc`, `simavr`).

| | Pico op de 8-bitchip | De Noise-handshake op hetzelfde soort chip |
| --- | --- | --- |
| Programmageheugen | 24,8 kB van 32 kB, de hele firmware | 94 kB voor de cryptografie alleen: past niet |
| RAM | 0,6 kB vast + ten hoogste 0,8 kB stack, van 2 kB | 1,9 kB stack voor één handtekeningcontrole |
| Een sessie openen | 9 ms | ongeveer 40 s |
| Vraag, uitvoeren, antwoord | 30 ms | ongeveer hetzelfde, zodra er een sessie is |
| Bytes om een sessie te openen | 52 | 96 en meer |

De tijden en de stack komen uit de simulator `simavr`, die dezelfde code draait op een
ATmega1284P (dezelfde 8-bitkern met meer geheugen, omdat de testpakketten niet naast het toestel
in 2 kB passen). De groottes gelden voor avr-gcc 7.3; een nieuwere compiler geeft licht andere
getallen. In die run krijgt de chip de pakketten die de Python-referentie gemaakt heeft en moet
hij op elk ervan antwoorden met precies de bytes waarmee het Python-model van het toestel
antwoordt. Dat doet hij.

## Getest

| Wat | Hoeveel |
| --- | --- |
| Het cijfer is het gepubliceerde | de testvectoren van het XChaCha-ontwerp, in C en in Python; Python vergeleken met libsodium en Monocypher op willekeurige invoer |
| C-kern (`make -C c test`) | 976 controles: elk pakket byte voor byte zoals Python het maakt, elke afzonderlijk veranderde bit geweigerd (en niets erdoor veranderd), herhalingen, verkeerde volgorde, andere sleutel, andere opstart, teruggedraaide teller, tellers die op zijn |
| Python (`tests/test_pico.py`) | 28 tests, met de verbinding en de tools op de gateway |
| Python tegen C (`c/tests/test_differential.py`) | live sessies met telkens één kant in C; beschadigde pakketten door beide gelijk beoordeeld |
| Fuzzing (`c/fuzz/fuzz_pico.c`) | 14 miljoen invoeren in 4 minuten zonder bevinding; loopt bij elke push |
| 8-bit build | het voorbeeldtoestel onder `simavr` tegen de pakketten van Python |
| Scenario 17 ([scenarios.md](scenarios.md)) | 13 controles, waaronder één die de prijs toont: met de sleutel wordt een opgenomen vraag teruggelezen |

De toestellen in deze tests zijn gesimuleerd. Er heeft nog geen echte chip mee gedraaid.

## Als je een Pico-toestel bouwt

1. **Alles steunt op de opstartteller.** Bij het opstarten: lees hem uit het permanente
   geheugen, tel er één bij, sla hem op, lees hem terug, en antwoord pas dan op iets. Bewaar
   twee kopieën, zodat een stroomonderbreking tijdens het schrijven één goede kopie overlaat.
   Bewaar hem naast de sleutel, zodat wat de ene wist ook de andere wist. Als een waarde ooit
   twee keer gebruikt wordt, kunnen opgenomen opdrachten opnieuw afgespeeld worden en breekt de
   versleuteling van de antwoorden van het toestel.
   [`c/tools/avr_pico.c`](../c/tools/avr_pico.c) toont het voor EEPROM.
2. **Eén sleutel per toestel.** Nooit één sleutel voor een hele reeks.
3. **Zet de harde grenzen in het programma.** Het voorbeeld weigert een alarmgrens warmer dan
   -12,0 graden, wat de gateway ook vraagt. De gateway controleert eerst; de chip is de tweede lijn.
4. **Koppel op de werkbank**, over een kabel, en schakel het uitlezen van de chip uit (lock
   bits) als hij dat heeft.
5. **Bewaar de kopie van de sleutels in de gateway zoals je wachtwoorden bewaart**, en laat de
   gateway van elk toestel het hoogste sessienummer onthouden dat hij gezien heeft: zo merkt hij
   een teller op die teruggedraaid is.
6. **Als een toestel verloren of opengemaakt is**, wis je zijn sleutel in de gateway. Verder
   hoeft er niets te veranderen.

## Gebruik

Gateway, in Python:

```python
from volmandaat.pico import PicoLink, add_pico_tools, pair

kid, key = pair()                         # één keer; schrijf beide over een kabel in het toestel
link = PicoLink(transport, kid, key)      # transport: send(pakket), recv(timeout) -> pakket
add_pico_tools(host, link, {
    "read":  {"to": "t", "doc": "Temperatuur van de diepvrieskist.", "scale": {"c": 0.1}},
    "alarm": {"to": "a", "doc": "Stel de alarmgrens in.", "schema": "{c: num<-30..-12>}", "scale": {"c": 0.1}},
}, prefix="chest")
# tools voor agenten: chest.read, chest.alarm {c}, elk achter ondertekende rechten zoals elke Volmandaat-tool
```

Toestel, in C (de hele API is een tiental kleine functies, zie [`c/include/axl.h`](../c/include/axl.h)):

```c
axl_pico_device(&p, kid, key, boot);                 /* boot: zie punt 1 hierboven */
if (axl_pico_accept(&p, pkt, n, out) == AXL_OK) send(out, AXL_PICO_ACCEPT);
else if (axl_pico_unseal(&p, pkt, n, pkt + 5, n, &len) == AXL_OK) {
    /* pkt + 5 bevat nu een Volmandaat-bericht: axl_msg_decode, uitvoeren, axl_msg_simple, axl_pico_seal */
}
```

## Waar dit nuttig is

- **Winkels**: een thermometer in elke diepvrieskist en koeltoonbank voor enkele euro's per
  stuk, die via één gateway in het autocontroleregister schrijft; deur- en dekselcontacten; de
  lamp en de zoemer van een alarm. De grenzen in het voorbeeld zijn voorbeeldwaarden, niet de
  wettelijke.
- **Gebouwen en landbouw**: pompen, kleppen, bodem- en watersensoren op een kabel of één radiosprong.
- **Werkplaatsen en klaslokalen**: alles wat op een bord van de Arduino-klasse gebouwd is.

## Nog niet gedaan

- Een run op een echte chip (een Arduino Uno volstaat).
- Code voor de seriële framing (pakketten over een UART hebben een lengte en een controlesom
  nodig; de voorbeeldfirmware gebruikt één lengtebyte).
- Forward secrecy per opstart, door de sleutel bij elke start één stap vooruit te zetten. Het
  toestel schrijft dan toch al zijn opstartteller; de open vraag is wat er gebeurt als gateway
  en toestel uit de pas raken.
- Een sleutel vervangen zonder kabel.
- Een nazicht door iemand buiten het project. Tot dan: gebruik op eigen risico
  ([DISCLAIMER](../DISCLAIMER.md)).
