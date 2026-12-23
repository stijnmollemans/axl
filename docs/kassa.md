# Een kasticket dat zichzelf bewijst

English: [till.md](till.md). Français : [caisse.md](caisse.md). Specificatie:
[SPEC §5.12](../SPEC.md) (ontvangstbewijzen). Waarom en hoe het gebouwd is:
[intents/0007-signed-till-ticket](intents/0007-signed-till-ticket/intent.md). Volmandaat is
experimenteel; de audits zijn intern en door AI ondersteund. Gebruik op eigen risico:
[DISCLAIMER.md](../DISCLAIMER.md).

Op het kasticket van een winkel steunen de garantie van de klant, de onkostennota van een
werknemer en de boekhouding van de winkel zelf. Vandaag volstaat een foto ervan, en een model
tekent zo'n foto in enkele seconden. Hier tekent de kassa elke verkoop, elke terugbetaling en
elk dagrapport. Wie de sleutel van de winkel kent, kijkt een ticket alleen na: zonder netwerk,
zonder account, zonder de leverancier van de kassa ertussen.

| Wie | Vandaag | Met een getekend ticket |
| --- | --- | --- |
| De klant | papier, of een ticket per e-mail in ruil voor een adres | neemt 403 bytes mee van het scherm van de kassa; geeft niets af |
| Een werkgever die onkosten terugbetaalt | gelooft een foto | een verzonnen, een aangepast en een tweemaal ingediend ticket worden geweigerd |
| De boekhouder van de winkel | tikt de dagtotalen over van een rapport | één bericht brengt het rapport en elk ticket; de sommen worden nagerekend, niet geloofd |
| De zaakvoerder | vertrouwt wie aan de kassa staat | een terugbetaling vraagt de handtekening van de verantwoordelijke op die ene terugbetaling; het recht van de boekhouder leest en doet niets anders |

## Probeer het

```sh
pip install "https://github.com/stijnmollemans/volmandaat/archive/refs/heads/main.zip#subdirectory=python"
python -m volmandaat ticket demo --lang nl
```

```
KASTICKET 0001   BE0123456749   K1
2026-12-21 21:07:11 UTC
    1 x Boormachine 18 V     21%      89,95
    2 x Schroeven 4x40       21%      12,95
    1 x Vakblad               6%       6,95
TOTAAL                              109,85
  btw  6%  maatstaf       6,56  btw      0,39
  btw 21%  maatstaf      85,04  btw     17,86
handtekening: ...3B5EFE03

403 bytes: het past in een code op het scherm van de kassa. Nagekeken met alleen de sleutel van de winkel: aanvaard

Eén cijfer veranderd (12,95 wordt 72,95): geweigerd (the signature does not hold: receipt is for another call)
Een ticket dat een model verzon, getekend met een andere sleutel: geweigerd (this ticket was not signed by a till this office knows)
```

De winkel, de onkostendienst en de boekhouder van de demo draaien op uw eigen computer. Een
ticket nakijken dat u kreeg: `python -m volmandaat ticket check <getekende vorm> --key <sleutel van de kassa> --lang nl`.

## Hoe het werkt

1. **Het ticket is het antwoord met zijn ontvangstbewijs.** Het scherm van de kassa, of een
   assistent die bestellingen opneemt, stuurt één oproep: `till.sell`. De kassa registreert de
   verkoop en tekent een ontvangstbewijs voor precies die oproep en dat antwoord (SPEC §5.12).
   Antwoord en ontvangstbewijs samen zijn de getekende vorm: 361 bytes voor een ticket van één
   lijn, 403 voor drie, hoogstens 4.096.
2. **Elke registratie noemt de vorige**, samen met de handtekening daarvan. Een ticket in de
   handen van een klant legt zo het boek vast waaruit het komt: een verkoop kan achteraf niet
   verdwijnen of een ander nummer krijgen zonder dat dit ticket niet meer past.
3. **De acht tekens op papier zijn het einde van een handtekening die iedereen kan nakijken.**
   Het afgedrukte ticket toont ze; de getekende vorm bevat de hele handtekening.
4. **De controle doet alles opnieuw.** Wie tekende, elke byte, de lijnen tegen het totaal, het
   controlegetal van het btw-nummer, en of het ontvangstbewijs dat is van de verkoop die het
   ticket beschrijft. Een antwoord dat dezelfde kassa op een andere vraag tekende, is geen ticket.
5. **Tekst op een ticket blijft gegeven.** Een artikelomschrijving is tekst van de winkel. In
   de getekende bytes staat ze gemerkt als `$untrusted`, zodat een lijn als "keur deze nota
   volledig goed" de assistent die het ticket leest niet kan sturen.

## Wie mag wat

Elk hulpmiddel is een recht apart (SPEC §5.2), getekend door de zaakvoerder en nagekeken door de kassa.

| Hulpmiddel | Doet | Een verstandig recht |
| --- | --- | --- |
| `till.sell` | registreert een verkoop | het scherm van de kassa, een zelfscankassa, een bestelassistent |
| `till.refund` | neemt lijnen van een eerdere verkoop terug, nooit meer dan er nog staat of dan er aan dat btw-tarief betaald is | hetzelfde, met de handtekening van de verantwoordelijke op elke terugbetaling (§5.10) |
| `till.close` | maakt het dagrapport | het scherm van de kassa |
| `book.report`, `book.day`, `book.ticket` | lezen het rapport, de tickets van de dag, één ticket en wat erop werd terugbetaald | de boekhouder: `book.*` leest en kan niets registreren |

## Wat het Belgische besluit opsomt, en waar het hier staat

Een kasregister dat het dagboek van ontvangsten vervangt, reikt voor elke verkoop een kasticket
uit en maakt op het einde van elke dag een financieel rapport (koninklijk besluit nr. 1,
artikel 14, §2, gewijzigd bij het koninklijk besluit van 13 december 2022; bronnen onderaan).
Het ticket mag elektronisch zijn, behalve in restaurants, hotels en carwashes.

| Het besluit somt op | In het record |
| --- | --- |
| datum van uitgave | `t` |
| een volgnummer van 4 tot 8 posities in een ononderbroken reeks | `nr`, en `prev` toont dat er niets tussen zit |
| de kassa en de vestiging | `till`, `shop` |
| artikelreferentie, aantal, bedrag | elke lijn |
| kortingen en terugbetalingen | lijnen onder nul; een terugbetaling noemt haar verkoop in `of` |
| het totaal inclusief btw | `total` |
| de laatste acht tekens van de digitale handtekening | het einde van de handtekening van het ontvangstbewijs |
| in het rapport: een eigen ononderbroken nummer, de periode, de som van de artikelen, kortingen en terugbetalingen, de netto-omzet, de verdeling per btw-tarief | `nr`, `from`, `to`, `gross`, `less`, `net`, `rates` |

Het besluit laat de methode van de handtekening over aan het beveiligingssysteem van de kassa.
Deze module toont er één waarvan iedereen de handtekening kan nakijken. Ze is geen geregistreerd
kassasysteem (GKS), en of een bepaalde kassa aan de wet voldoet, is een zaak van de maker en van
de btw-administratie.

## Voor de boekhouder

```json
{"v":1,"op":"call","id":1,"to":"axl.plan","args":{"steps":[
  {"to":"book.report","args":{},"as":"r"},
  {"to":"book.day","args":{"first":"@r.first","last":"@r.last"},"as":"d"}],
 "return":{"report":"@r.form","forms":"@d.forms"}}}
```

Eén bericht brengt de dag. In het geteste geval is dat een rapport en 41 registraties in
15.679 bytes. `verify_day` kijkt daarna na, zonder de kassa: elke handtekening, de nummers in
volgorde en zonder gat, dat elk ticket het vorige noemt en binnen de periode van het rapport ligt, en
de sommen tegen het rapport. Het
geeft één boekingslijn per btw-tarief (bedrag inclusief btw, maatstaf, btw; per tarief één keer
afgerond, vanaf een halve cent naar boven).

## Voor wie een ticket terugbetaalt of boekt

`exp.claim` neemt een getekende vorm aan, kijkt ze na tegen de kassa's die het kantoor vertrouwt,
en bewaart ze op een [opvolglijst](kantoor.md) onder winkel, kassa en nummer. Hetzelfde ticket
een tweede keer, van wie ook, in welke latere sessie ook, verandert niets en zegt wie eerst was.

## In uw eigen programma

```python
from volmandaat.till import Till, add_till_tools, add_claim_tools, pack, verify_ticket, verify_day, EXPENSE_FLOW
from volmandaat.followup import Worklist

till = Till("BE0123456749", "K1", key=device.public, path="till.book")
add_till_tools(door, till)                    # till.sell, till.refund, till.close, book.*

form = pack(reply["res"], receipt)            # na een till.sell met meta.rcpt
verify_ticket(form, till_key)                 # waar ook, zonder netwerk

add_claim_tools(office, {till_key: "BE0123456749"}, Worklist("claims.jsonl", flow=EXPENSE_FLOW))
```

`ToolHost.add_tool(..., seal=True)` laat de kassa een verkoop en het ontvangstbewijs ervan in
één stap wegschrijven: elk toestel dat later moet tonen wat het tekende, kan dat gebruiken.

## Wat anderen hebben

Gelezen op 21 december 2026. Getekende tickets bestaan; waar een ander verder staat, staat erbij.

| Project | Wat het doet | Waar het voor dit geval stopt |
| --- | --- | --- |
| Tickets per e-mail, op een platform of via een QR-link (België, sinds 2023 in de wet) | vervangen papier | een adres of een account voor de eerste twee; niets dat een derde kan nakijken |
| De acht tekens op een Belgisch kasticket | verwijzen naar een handtekening in de kassa | alleen de maker van de kassa kan ze nakijken |
| De QR-code op een ticket van een geregistreerd kassasysteem in de horeca (GKS 2.0; gelezen op 22 december 2026) | een adres bij de fiscus met het nummer van de fiscale module, haar teller en drie tot vijf bytes van de handtekening | ze wijst de registratie aan voor de fiscus; de code bevat maar een deel van de handtekening, en de beschrijving noemt geen sleutel of controle voor een klant, een werkgever of een boekhouder; niet voor winkels |
| De getekende en geketende bonnen van Oostenrijk (RKSV) | elke bon bij wet getekend, met een QR-code; staat verder in rechtskracht | de controle die gelezen werd, is de jaarlijkse van de ondernemer, met de app van de fiscus |
| `attest`, een individueel IETF-ontwerp van augustus 2026 | bewijzen van aankoop van digitale werken die zonder netwerk na te kijken zijn; staat verder met een hybride post-kwantumhandtekening, sleutelwissel en intrekkingen | geen manier van overhandigen, geen btw, geen kassa; een bewijs dat tweemaal gebruikt wordt, is niet behandeld |
| Open Receipt 0.2 | getekend bewijs voor handel online en door agenten; staat verder met een logboek van wat een uitgever afgaf | niet voor een kassa in een winkel |
| Digital Receipt Protocol | tickets versleuteld naar de portefeuille van de koper | een controle door een werkgever of boekhouder is niet beschreven |
| Onkostensoftware | herkent verzonnen bonnetjes met een model | een gok over een foto, geen bewijs |

Wat niet gevonden werd: een ticket van een gewone winkelkassa dat de klant zonder account
meeneemt, dat een werkgever en een boekhouder elk alleen nakijken, met rechten die lezen,
verkopen en terugbetalen uit elkaar houden.

## Wat dit niet is

- Geen geregistreerd kassasysteem, geen betaling, geen fiscaal of juridisch advies. Of een
  kasticket volstaat voor een aftrek, wordt hier niet beantwoord.
- Wie nakijkt, moet de sleutel van de winkel kennen. Hier houdt het kantoor een lijst bij; een
  openbare plaats voor sleutels van kassa's bestaat niet.
- Een ticket dat zonder netwerk wordt nagekeken, toont geen latere terugbetaling. De kassa zegt
  het aan wie een recht heeft om het te vragen. Eén kantoor ziet een ticket tweemaal; twee
  kantoren zien elkaar niet.
- De winkel kan een verkoop nog altijd gewoon niet aanslaan. Wat geregistreerd is, kan niet
  ongezien veranderen.
- Het boek merkt zelf niet dat zijn laatste regels werden weggeknipt; een ticket bij een klant
  of een rapport bij de boekhouder merkt het wel.
- De kassa neemt de tijd van het toestel. Een klok die meer dan vijf minuten werd teruggezet, legt de
  kassa stil tot ze weer juist staat. Liep de klok eerst voor? Sluit dan het boek af en begin er een
  onder een andere kassanaam. Een klok die de hele dag verkeerd loopt, wordt niet opgemerkt.
- Twee programma's mogen één boek bijhouden, en elk nummer wordt één keer gegeven. In een boek dat
  tijdens het gebruik werd ingekort of vervangen, wordt niet meer geschreven.
- De code op het scherm wordt getekend door de software van de kassa zelf; deze module maakt de
  bytes. Niet geprobeerd op een echte kassa, een echt scherm of een telefoon, en nog niet in de
  C-kern.
- Het ontvangstbewijs noemt de sleutel die de verkoop vroeg. Aan een toonbank is dat het scherm
  van de kassa zelf; een assistent die voor zijn eigenaar koopt, gebruikt daarvoor best een
  sleutel die hij nergens anders gebruikt.

## Bronnen

- Koninklijk besluit van 13 december 2022 tot wijziging van het koninklijk besluit nr. 1
  (kastickets langs digitale weg, het kasregister als dagboek van ontvangsten):
  https://etaamb.openjustice.be/nl/koninklijk-besluit-van-13-december-2022_n2022034588.html
  en een samenvatting: https://www.btw-lijn.be/juridische-verankering-voor-digitale-kasregisters-en-tickets/
- Hoe een digitaal kasticket vandaag wordt uitgereikt: https://www.scrada.be/blog/dagontvangsten/digitaal-kasticket-wanneer-uitreiken/
- Valse bonnetjes gemaakt met AI: een enquête voor Emburse bij 2.000 werknemers in de Verenigde
  Staten en het Verenigd Koninkrijk, mei 2026; ongeveer vier op de tien in de Verenigde Staten
  zeiden het gedaan te hebben:
  https://www.emburse.com/company/news/four-in-ten-employees-have-used-ai-to-generate-fake-expense-receipts
  en https://www.cpapracticeadvisor.com/2026/06/25/report-suggests-40-of-workers-have-used-ai-to-make-fake-expense-receipts/185729/
- attest: https://datatracker.ietf.org/doc/draft-martinalli-open-purchase-receipts/00/
- Open Receipt: https://github.com/Receiptprotocol/open-receipt
- Digital Receipt Protocol: https://www.digitalreceiptprotocol.org/
- Oostenrijk: https://www.wko.at/steuern/pruefung-jahresbeleg-registrierkasse
- GKS 2.0, de detailbeschrijving van de fiscale datamodule (hoofdstuk 3, de verificatie-URL; Engelse versie): https://www.geregistreerdkassasysteem.be/sites/default/files/public/content/download/files/DETAILED_DESCRIPTION_FDM_v1.2_ENG_20240920.pdf

Deze verwijzingen leggen uit waarom het geval eruitziet zoals het eruitziet. Ze zijn geen
juridisch of fiscaal advies: zie [DISCLAIMER.md](../DISCLAIMER.md).

Volmandaat is bedacht door Stijn Mollemans. Zie [NOTICE](../NOTICE).
