# Een prikklok die werknemer en werkgever allebei kunnen bewijzen

English: [clock.md](clock.md). Français : [pointeuse.md](pointeuse.md). Specificatie:
[SPEC §5.10 en §5.12](../SPEC.md) (handtekening van een persoon, ontvangstbewijzen). Waarom en hoe het
gebouwd is: [intents/0015-time-clock](intents/0015-time-clock/intent.md) (in het Engels). Volmandaat is
experimenteel en de audits zijn intern en door AI ondersteund. Gebruik op eigen risico:
[DISCLAIMER.md](../DISCLAIMER.md).

An klokt in om 08:55. Haar telefoon tekent dat, de klok tekent wat ze opschreef, en allebei houden ze het
bij. Is er een jaar later discussie over de uren, dan hebben An en haar werkgever dezelfde getekende
registraties. Iedereen die de publieke sleutel van de klok heeft, kan ze nakijken.

| Wie | Met deze klok |
| --- | --- |
| De werknemer | bewaart elke prikking in minder dan 700 bytes, met beide handtekeningen, en kan het maandblad narekenen |
| De werkgever | kan tonen dat de werknemer elke prikking en elke verbetering tekende, en welke verantwoordelijke akkoord ging |
| Het loonkantoor | krijgt getekende minuten per persoon per dag en ziet geen uren van de dag |
| Een inspecteur | kijkt de uren van één persoon na zonder die van de anderen te zien |

## Probeer het

```sh
pip install "https://github.com/stijnmollemans/volmandaat/archive/refs/heads/main.zip#subdirectory=python"
python -m volmandaat clock demo --lang nl
```

```
De telefoon van An tekent elke prikking, de klok tekent wat ze opschreef, en An houdt beide bij:
  2026-12-21 08:55  ingeklokt
  2026-12-21 12:30  pauze
  2026-12-21 13:00  terug
  2026-12-21 17:05  uitgeklokt
  685 bytes per prikking, na te kijken met de publieke sleutel van de klok en verder niets

De werkgever, die de sleutel van de klok heeft, verschuift haar begin met een kwartier: geweigerd
  (wat An tekende hoort bij een ander moment)

Dinsdag vergat ze uit te klokken. Woensdag tekent ze de uren zoals ze waren, en de verantwoordelijke gaat akkoord:
  2026-12-22 08:58  ingeklokt
  2026-12-23 08:50  vraagt voor 2026-12-22: 08:58-12:30, 13:00-17:00 ("vergeten uit te klokken")
  2026-12-23 08:50  aanvraag 6 aanvaard

Het loonkantoor krijgt minuten per dag, en geen enkel uur van de dag:
UREN 2026-12  BE0123456749 C1  (2027-01-04 09:00)
  17               totaal 15:12   21: 7:40  22: 7:32
```

Alles in de demo draait op uw eigen computer. Een registratie of een blad dat u kreeg, kijkt u na met
`python -m volmandaat clock check <getekende vorm> --key <sleutel van de klok> --lang nl`.

## Hoe het werkt

1. **Twee handtekeningen op elke prikking.** De sleutel van de werknemer tekent de prikking en de
   registratie ervoor. De klok kijkt dat na en tekent haar antwoord. De klok en haar sleutel zijn van de
   werkgever, maar die kan niet tekenen voor de werknemer.
2. **Er verdwijnt niets uit het midden.** Elke registratie noemt de vorige, en de werknemer heeft die naam
   mee getekend. Wie een dinsdag weglaat en de rest hernummert, valt bij de controle door de mand.
3. **Een vergeten prikking vraagt twee mensen.** De werknemer tekent de uren zoals ze waren, met een reden.
   Een verantwoordelijke tekent ja of neen. De prikkingen blijven in het boek staan, en ook een aanvraag
   waar niemand op antwoordde. Niemand beslist over de eigen uren. Een assistent mag de aanvraag schrijven,
   en de werknemer tekent ze dan [op het eigen scherm](persoon.md).
4. **Het blad voor het loonkantoor** geeft de voorbije dagen met de minuten van elke dag. Het zegt welke
   dagen niet volledig zijn en welke op een antwoord wachten. `sheet_changes` vergelijkt twee bladen van
   een maand en toont wat er veranderde nadat de lonen betaald waren.
5. **Wat iemand moet bekijken.** De klok wijst op minder dan 11 uur tussen twee dagen, op meer dan 6 uur
   zonder pauze van een kwartier en op een dienst zonder einde. Een mens oordeelt, want de wet heeft
   uitzonderingen.

Uren horen bij de dag waarop de dienst begon, in Belgische tijd, ook in de nachten waarin het uur
verandert. Pauzes tellen niet mee. Een dienst die langer dan 14 uur loopt, geldt als vergeten en blijft
open tot iemand hem rechtzet.

## Wie wat mag

Elke groep opdrachten is een apart recht (SPEC §5.2), getekend door de eigenaar en nagekeken door de klok.

| Opdrachten | Voor | Wat ze doen |
| --- | --- | --- |
| `clock.punch`, `clock.ask`, `clock.mine`, `clock.sheet` | de werknemer | prikken, een verbetering vragen, de eigen registraties en de eigen maand ophalen |
| alleen `clock.punch` | een toestel aan de deur | geeft prikkingen door die de werknemers tekenden |
| `staff.now`, `staff.asked`, `staff.decide` | de verantwoordelijke | zien wie aan het werk is, de aanvragen lezen, beslissen met een handtekening |
| `pay.sheet` | het loonkantoor | de minuten per dag van een maand ophalen |
| `view.staff`, `view.book`, `view.flags` | een inspecteur, zolang het recht loopt | registraties lezen, één persoon per keer |

In de geteste week prikken twaalf mensen 287 keer op één toestel. Het loonkantoor haalt de week op in één
bericht, 1.418 bytes heen en terug.

## In uw eigen programma

```python
from volmandaat.clock import Clock, Mine, add_clock_tools, signed, verify_series, verify_sheet

clock = Clock("BE0123456749", "C1-2027", key=device.public, staff={"17": ann.public},
              managers=[boss.public], path="clock.book")
add_clock_tools(host, clock)

mine = Mine(ann, clock_key, path="my-hours")          # op de telefoon van An
args = mine.punch("in")                               # versturen met clock.punch en meta.rcpt
mine.take(reply["res"], reply["meta"]["rcpt"])        # kijkt het antwoord na en bewaart het

args = signed(boss, "staff.decide", {"id": "17", "nr": 6, "yes": True}, clock_key)

verify_series(forms, clock_key)                       # uren per dag, verbeteringen, wie besliste, wat opvalt
verify_sheet(sheet, clock_key, forms)                 # klopt het blad met deze registraties?
```

## De regels in België

Gelezen op 22 december 2026. Kijk de stand van zaken na voor u erop steunt.

- **Deeltijds werk, van kracht.** Afwijkingen van het rooster komen in een document, of in een systeem van
  tijdsopvolging dat per werknemer en per dag het begin en einde van het werk en van de pauzes bijhoudt.
  Het wordt vijf jaar bewaard, en de werknemer en de inspectie kunnen het raadplegen.
- **Iedereen, nog niet van kracht.** Een voorontwerp van wet vraagt een objectieve en betrouwbare
  registratie van de arbeidstijd, gepland voor 1 januari 2027 met een overgang tot 31 maart 2027. De
  Nationale Arbeidsraad was op 30 september 2026 verdeeld (advies nr. 2.499), en op 9 december was er nog
  geen wetsontwerp ingediend in de Kamer. Een sociaal secretariaat schreef op 26 november dat de datum
  wellicht niet haalbaar is.
- **Rust.** Elf uur na elkaar tussen twee werkdagen, en een pauze na zes uur (Arbeidswet van 16 maart 1971,
  artikelen 38ter en 38quater). Op beide bestaan uitzonderingen.

Geen jurist of inspectiedienst heeft deze module aan die regels getoetst.

## Wat anderen hebben

Gelezen op 22 december 2026, op openbare pagina's.

| Product | Wat het doet | Wat de pagina's niet beschrijven |
| --- | --- | --- |
| Beebole, Protime, Odoo, Shiftbase, TimeChimp, Kelio, Clockify (één vergelijking voor België) | planning, verlof, rapporten, koppeling met de lonen, goedkeuring, soms een logboek van wijzigingen. Verder als afgewerkt product | een handtekening of een bewijs dat de werknemer bewaart |
| Clockify, ClockIt en Timeero voor AI-assistenten (MCP) | een assistent leest de uren, en kan ze bij sommige wijzigen of goedkeuren. Verder in bereik | een handtekening van de werknemer of de verantwoordelijke op één wijziging |
| HashTime | zet een hash van iemands eigen uren op een blockchain. Verder in openbaar bewijs van tijd | een bevestiging door de werkgever |
| VeriDoc timesheets | zet een hash van het urenblad op een blockchain, met een QR-code | de handtekening van de werknemer op een verbetering |
| OpenClockWork | een getekende keten van registraties, voor een controle door HR. Komt het dichtst in de buurt, en is verder met een werkende app | een bewijs voor de werknemer, een koppeling met de lonen |

We vonden geen klok waarbij werknemer en werkgever allebei elke prikking tekenen, allebei een verbetering
tekenen, en het loonkantoor alleen minuten ziet.

## Grenzen

- Een sleutel is geen persoon. Wie de telefoon van An heeft, kan ermee prikken. Er zit met opzet geen
  plaats, foto of vingerafdruk in de registratie.
- De werkgever kan nog altijd weigeren om een prikking op te schrijven, het einde van een reeks afknippen,
  of een beslissing weglaten die de telefoon nog niet ophaalde. De eigen kopie van de werknemer toont
  welke laatste registraties ontbreken.
- Een handtekening laat enkele minuten toe: wie de sleutel van de klok heeft, kan een prikking tien
  minuten vroeger of vijf minuten later zetten. De kopie van de werknemer toont dan twee registraties
  onder één nummer.
- Een telefoon moet de vorige registratie kennen voor hij de volgende kan tekenen. Ging een antwoord
  verloren, dan vraagt hij het eerst op met `clock.mine`.
- Of de sleutel onder een beslissing van een verantwoordelijke is, moet de lezer weten: `verify_series`
  geeft hem terug.
- Hoogstens 150 personeelsnummers op één klok, wie vertrok en tweede telefoons meegerekend. Begin elk jaar
  een nieuw boek onder een nieuwe naam. Een oud boek kan dan weg zodra de termijn voorbij is.
- Het werkt met Python op een computer. Het is niet geprobeerd op een echt toestel of een telefoon, en het
  zit niet in de C-kern. Een jaar van tien mensen (ongeveer 8.800 registraties) inlezen duurt enkele
  seconden bij het opstarten.
- Het is geen loonprogramma en geeft geen juridisch advies. Of pauzes betaald worden en wat overuren
  kosten, staat in het arbeidsreglement en weet het loonkantoor.

## Bronnen

- Deeltijds werk en tijdsopvolging, FOD Werkgelegenheid:
  https://werk.belgie.be/nl/themas/arbeidsreglementering/deeltijdse-arbeid/toezicht-op-de-prestaties-van-de-deeltijdse
- Rusttijden, zelfde dienst: https://werk.belgie.be/nl/themas/arbeidsreglementering/arbeidsduur-en-rusttijden/rusttijden
- Het plan voor 2027: https://checkingoapp.com/be/nl/tijdsregistratie-verplicht-2027 en
  https://pointon.be/nl/blog/verplichte-tijdregistratie-belgie-2027
- Vergelijking van zeven producten: https://beebole.com/blog/verplichte-tijdsregistratie-belgie
- Voor AI-assistenten: https://clockify.me/help/integrations-and-add-ons/use-clockify-mcp-server-to-connect-to-ai-agent,
  https://get.clockit.io/features/mcp-server en https://timeero.com/post/timeero-mcp-server
- HashTime: https://apps.apple.com/us/app/hashtime/id6756709105
- VeriDoc: https://veridocglobal.com/use-cases/timesheets/
- OpenClockWork: https://github.com/patrickschiller/openclockwork

Volmandaat is bedacht door Stijn Mollemans. Zie [NOTICE](../NOTICE).
