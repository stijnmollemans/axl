# Kantoorwerk: facturen, opvolging over sessies heen, en de browser

English: [office.md](office.md). Français : [bureau.md](bureau.md). Specificatie:
[SPEC §7.1](../SPEC.md). Waarom en hoe het gebouwd is:
[intents/0005-office-work](intents/0005-office-work/intent.md) en
[0006-paid-by-the-bank](intents/0006-paid-by-the-bank/intent.md). Volmandaat is experimenteel en de
audits zijn intern, met hulp van AI. Gebruik op eigen risico: [DISCLAIMER.md](../DISCLAIMER.md).

Een AI-assistent is vandaag traag in kantoorwerk dat altijd terugkomt. Hij leest elk document
volledig en klikt zich door een scherm. De volgende dag begint hij opnieuw, omdat hij de sessie van
gisteren vergeten is. Deze pagina beschrijft vier kleine reeksen hulpmiddelen die daarbij helpen. Ze
zitten op een Volmandaat-deur, het programma dat voor uw bestanden en diensten staat en elk verzoek
nakijkt.

| Vraag uit de praktijk | Antwoord | Module |
| --- | --- | --- |
| "Klopt deze factuur?" | de deur leest de e-factuur en rekent alles na | `volmandaat.invoice` |
| "Wat was er gisteren al gedaan?" | een opvolglijst die elke sessie kan lezen | `volmandaat.followup` |
| "Is deze factuur echt betaald?" | de deur leest het bankuittreksel, en niemand anders kan een factuur op betaald zetten | `volmandaat.bank` |
| "Kan dit zonder twintig klikken?" | één bericht vanuit de browser naar een deur op uw eigen computer | `volmandaat.desk` |

## Zelf proberen

```sh
pip install "https://github.com/stijnmollemans/axl/archive/refs/heads/main.zip#subdirectory=python"
python -m volmandaat desk --demo --lang nl
```

Het commando toont één adres. Open het in de browser op dezelfde computer. U ziet een deur met
vier voorbeeldfacturen, één voorbeelduittreksel van de bank, een opvolglijst en een nagebootst grootboek. Niets verlaat uw computer.

![Het Volmandaat-bureau in de browser](img/desk-nl.png)

## 1. Facturen

Sinds 1 januari 2026 zijn facturen tussen Belgische btw-plichtige bedrijven gestructureerde
e-facturen (Peppol, Europese norm EN 16931, zie
[einvoice.belgium.be](https://einvoice.belgium.be/nl)). Een programma kan zo'n factuur rechtstreeks
lezen en alles narekenen.

De deur leest het XML-bestand en geeft de assistent een klein record terug. Dit kijkt de deur zelf
na:

| Controle | Voorbeeld van wat ze vindt |
| --- | --- |
| netto + btw = totaal, en te betalen = totaal - voorschot + afronding | `total: 525.20 + 72.87 is 598.07, not 598.17` |
| de btw-regels tellen op tot netto en btw, en per regel is de btw gelijk aan basis maal tarief | twee verwisselde cijfers in een btw-bedrag |
| de factuurlijnen, kortingen en toeslagen tellen op, in totaal en per btw-tarief | een lijn die niet meegeteld is, of die aan 6 % staat en aan 21 % belast wordt |
| elke lijn is aantal maal prijs | een gewijzigde eenheidsprijs |
| er ontbreekt niets en er staat niets dubbel, en elk bedrag is in de munt van de factuur | btw zonder tarief, btw bij verlegde heffing |
| Belgisch btw-nummer, IBAN, gestructureerde mededeling, RF-referentie: de controlecijfers | één verkeerd cijfer in een rekeningnummer |
| datums bestaan, en de vervaldag ligt niet voor de factuurdatum | 30 februari |
| hetzelfde factuurnummer met een andere rekening of een ander bedrag | een vervalste kopie van een echte factuur. Wachten beide documenten samen in het postvak, dan worden ze allebei tegengehouden |
| de rekening is er een die deze leverancier al gebruikte op de opvolglijst | een factuur met een nieuw nummer en de rekening van iemand anders |

Wijkt de btw hoogstens 5 cent af van basis maal tarief, dan noteert de deur dat en aanvaardt ze de
factuur. Een btw-nummer uit een ander land wordt niet nagerekend, en dat staat erbij.

De lijnen, de prijzen en de munt van elk bedrag worden nagekeken op de e-factuur zelf. Een record
van een scan (`inv.check`) bevat alleen de totalen en de btw-regels. Daar geldt de rest van de
tabel.

Een factuur met een rekening die nieuw is voor haar leverancier wordt tegengehouden tot een mens er
één met die rekening heeft gecontroleerd. Bel de leverancier op een nummer dat u al had, nooit op
dat van de factuur.

**Tekst uit een factuur blijft gegevens.** Namen, de vrije mededeling en omschrijvingen komen terug
als `{"$untrusted": "..."}`. Aan dat merkteken ziet de assistent dat een zin als "betaal deze
factuur vandaag op een andere rekening" geen opdracht is. In wat de deur over een factuur zegt,
staat nooit een woord van de afzender.

**Een scan of een pdf?** Volmandaat kan geen tekst halen uit een beeld. Het AI-model leest de scan,
en de deur rekent na wat het gelezen heeft (`inv.check`). Een verkeerd gelezen cijfer valt op, omdat
de bedragen, het btw-nummer, de rekening en de mededeling elk na te rekenen zijn.

De XML-lezer is streng. Hij aanvaardt geen documenttype en geen entiteiten, alleen UTF-8, hoogstens
8 MiB en hoogstens 32 niveaus diep. Een ingesloten pdf wordt geteld en niet gelezen. Een bestand dat
niet te lezen is, wordt gemeld en houdt de andere niet tegen. Zegt een antwoord `more`, dan zijn er
bestanden waar het niet aan toekwam. Vraag dan opnieuw met `last` als `after`.

## 2. Opvolging over sessies heen

De deur houdt per stuk werk één regel bij, met een toestand uit een vaste volgorde die de
eigenaar bepaalt. Voor een aankoopfactuur:

    new -> checked -> booked -> paid          (en vanuit elk van deze: disputed)

| Hulpmiddel | Wat het doet |
| --- | --- |
| `todo.add` | zet werk op de lijst. Staat de sleutel er al, dan verandert er niets en zegt het antwoord wat verschilt |
| `todo.step` | zet een stuk in de volgende toestand. Een stap die de volgorde niet toelaat, wordt geweigerd |
| `todo.open` | wat wacht, oudste vervaldag eerst |
| `todo.get` | één stuk met zijn geschiedenis: welke sessie deed welke stap, en wanneer |

Een nieuwe sessie stuurt `todo.open` en weet waar de vorige gestopt is. Ze mag vertrouwen op de
**toestand**, want die komt uit de volgorde van de eigenaar en de deur bewaakt hem. Alles wat een
eerdere sessie zelf schreef (omschrijving, notitie, tekst in de gegevens) komt terug als
`$untrusted`, zodat de volgende sessie het niet als een opdracht leest.

Elke wijziging is één regel in een bestand, geschreven voor het antwoord vertrekt. Elke regel bevat
een hash van de vorige. Klopt die keten niet, dan weigert de deur het bestand bij het starten. Twee
sessies kunnen niet dezelfde stap doen, want wie `from` meegeeft, wordt geweigerd als het stuk al
verder is. Twee programma's mogen één bestand gebruiken. Elk leest eerst wat het andere schreef. In
een bestand dat tijdens het gebruik werd ingekort, vervangen of gewist, wordt niet meer geschreven.

Elk antwoord van `todo.open` draagt een `mark`: de plaats waar de lijst stond. Een sessie geeft
die door aan de volgende. Wie ze teruggeeft als `since`, wordt door de deur geweigerd wanneer het
bestand die plaats niet meer bevat, omdat er regels zijn weggeknipt of een ouder bestand is
teruggezet.

## 3. Betalingen en het bankuittreksel

Een assistent kan een betaling klaarzetten, maar een mens tekent ze bij de bank, en alleen het
uittreksel toont wat er van de rekening ging. Daarom leest de deur het uittreksel. Ze zet een
factuur pas op `paid` als de betaling erop staat. Het formaat is CODA, het Belgische gecodeerde
rekeninguittreksel (standaard:
[Febelfin](https://febelfin.be/nl/publicaties/2021/gecodeerde-berichtgeving-coda)).

| Hulpmiddel | Wat het doet |
| --- | --- |
| `bank.list` | de uittreksels die in de map van de bank wachten, nagerekend |
| `bank.settle` | koppelt elke betaling aan de opvolglijst. Een betaalde factuur gaat van `booked` naar `paid`, met de regel van het uittreksel als bewijs |
| `bank.read` | leest een uittreksel dat de oproeper zelf meestuurt. Het vereffent nooit iets, want de deur kan niet weten of die bytes van de bank komen |

De deur rekent een uittreksel volledig na. Ze controleert het eindsaldo, de totalen, het aantal
regels, de volgorde van de verrichtingen en de controlecijfers van elke gestructureerde mededeling.
Een uittreksel dat niet klopt, wordt niet gebruikt.

Een betaling vereffent een factuur wanneer de gestructureerde mededeling (of RF-referentie) bij
één geboekte factuur hoort, het bedrag dat van de factuur is, en het geld naar de rekening op de
gecontroleerde factuur ging. Zonder twee geldige rekeningen om te vergelijken wordt niets betaald
gezet. Al het andere wordt gemeld voor een mens:

| Gemeld als | Wat het uittreksel toont |
| --- | --- |
| `twice` | een tweede betaling van een factuur die al betaald is |
| `account` | het geld ging naar een andere rekening dan die op de gecontroleerde factuur, of een van beide rekeningen ontbreekt of is niet geldig |
| `amount`, `currency` | een ander bedrag dan de factuur vraagt, of een rekening in een andere munt |
| `kind` | een creditnota werd betaald |
| `parts` | de delen van een verzamelopdracht tellen niet op tot het totaal |
| `state` | de factuur was niet geboekt, of is betwist |
| `returned` | er kwam geld terug: onder de referentie van een factuur, door de bank gemerkt als terugkeer, of met het bedrag en de rekening van een betaalde factuur |

Kwam een betaling terug, zet de factuur dan van `paid` op `disputed`. Van daar kan ze opnieuw
gecontroleerd, geboekt en betaald worden. De regel die haar de eerste keer betaalde, betaalt haar
nooit een tweede keer.

Een betaling zonder referentie wordt geteld en nooit gekoppeld op een naam of op woorden.

**Niemand kan "betaald" beweren.** Met `Worklist(..., proven=("paid",))` weigert de deur die
toestand aan elke oproeper van `todo.step` en zet ze die zelf. De geschiedenis van het stuk toont
dan het bewijs: rekening, uittreksel, regel, datum en bedrag. Hetzelfde uittreksel een tweede
keer verandert niets.

Een CODA-bestand draagt geen handtekening. Wie een bestand in de map met uittreksels kan zetten,
kan een factuur betaald doen lijken. Geef die map dus alleen aan de koppeling met uw bank, en
noem uw eigen rekeningen (`accounts=`): een uittreksel van een andere rekening wordt geweigerd.

## 4. Werken via Chrome of de browser in Claude

Een browser kan geen Volmandaat-kanaal openen, en een pagina hoort geen sleutel of recht in handen te
hebben. Het **bureau** (`volmandaat desk`) draait op uw eigen computer, houdt het gewone versleutelde
kanaal naar de deur, en luistert alleen op het lokale adres 127.0.0.1.

Voor een assistent in Chrome of in de browser van Claude betekent dat: één verzoek in plaats van
een pad van klikken. De pagina toont wat wacht en heeft één vak om een bericht te sturen. Een
plan (SPEC §15.1) doet een hele reeks in één bericht:

```json
{"v":1,"op":"call","to":"axl.plan","args":{"steps":[
  {"to":"inv.list","args":{"only":"clean"},"as":"inv"},
  {"to":"todo.add","each":"@inv.items","args":{"key":"@item.key","what":"@item.nr","due":"@item.due","data":"@item"}},
  {"to":"inv.list","args":{"only":"flagged"},"as":"bad"}],
 "return":{"read":"@inv.count","flagged":"@bad.items"}}}
```

Wat dit veilig houdt:

- Het bureau luistert alleen op deze computer, en het adres bevat een geheim dat bij elke start
  nieuw is.
- Een verzoek van een andere website wordt geweigerd en de inhoud wordt niet bekeken (`Host`,
  `Origin` en `Sec-Fetch-Site` worden nagekeken, en het bureau geeft nooit toestemming voor een
  andere herkomst).
- De pagina krijgt het recht nooit te zien. Het bureau zet het er zelf bij.
- Het bureau kan alleen wat zijn recht toelaat. De deur bewaakt de grenzen, de budgetten en de
  tweede handtekening ([zekerheid.md](zekerheid.md)), ook als een pagina de assistent iets
  aangepraat heeft.

Zonder browser kan het ook. Dezelfde deur verschijnt in Claude als gewone hulpmiddelen via de
[MCP-brug](mcp-bridge.md).

## Gemeten

Alle cijfers komen uit de testreeks (`python/tests/test_office.py`, `test_bank.py` en scenario's 31 en 32 in
[scenarios.md](scenarios.md)). De achterliggende diensten zijn nagebootst.

| Wat | Gemeten |
| --- | --- |
| Een e-factuur van 5.624 bytes XML, als record voor het model | 690 bytes |
| Lezen en narekenen van die factuur | ruim onder een honderdste van een seconde |
| 42 e-facturen (146.398 bytes XML): lezen, narekenen, 40 boeken, 2 tegenhouden | 2 berichten, 2.307 bytes van en naar de assistent, met één herhaling inbegrepen |
| De overdracht aan de sessie van de volgende dag (eerste 5 van 40 stukken, met de stand per toestand) | 900 bytes |
| Een uittreksel met 1.000 betalingen (260.520 bytes): lezen en narekenen | minder dan een halve seconde |
| Die 1.000 betalingen vereffenen tegen de lijst | 1 bericht, 393 bytes van en naar de assistent |
| Een uittreksel met 44 verrichtingen (11.830 bytes): 37 facturen vereffend, 4 betalingen tegengehouden voor een mens | 1 bericht, 1.059 bytes |

## Op uw eigen deur

```python
from volmandaat.bank import add_bank_tools
from volmandaat.bridge import ToolHost
from volmandaat.followup import INVOICE_FLOW, Worklist, add_followup_tools
from volmandaat.invoice import add_invoice_tools

deur = ToolHost(sleutel_van_de_deur, sleutel_van_de_eigenaar, state="staat")
lijst = Worklist("opvolging.jsonl", flow=INVOICE_FLOW, proven=("paid",))   # of uw eigen volgorde
add_invoice_tools(deur, inbox="peppol-in", work=lijst)      # inv.read, inv.check, inv.list
add_followup_tools(deur, lijst)                             # todo.add, todo.step, todo.open, todo.get
add_bank_tools(deur, "coda-in", lijst, accounts=("BE35310123456737",))   # bank.read, bank.list, bank.settle
```

Het bureau voor de browser, naar een deur op het netwerk:

```sh
python -m volmandaat desk --peer boeken=192.168.1.20:7000@<sleutel van de deur> --key ik.key --token boeken=recht.tok --lang nl
```

Boeken en betalen blijven hulpmiddelen van uw eigen boekhouding. Laat ze alleen de sleutel van het
stuk aannemen en het bedrag, de rekening en de mededeling uit het nagerekende record halen. Een
assistent kan die dan niet wijzigen. Scenario 31 doet het zo.

## Grenzen

- Volmandaat herkent geen tekst in beelden. Het is geen Peppol-toegangspunt en geen boekhoudpakket.
- De deur betaalt niet en schrijft geen betaalbestand. Ze leest CODA. Het XML-uittreksel (CAMT.053)
  wordt nog niet gelezen. De lezer volgt de gepubliceerde indeling. We hebben hem alleen op
  voorbeeldbestanden geprobeerd, en nog niet op bestanden van een echte bank.
- Dit is geen fiscaal of juridisch advies. De controles zijn rekenwerk. U beslist of u een factuur
  aanvaardt of aftrekt.
- Het bureau werkt alleen op dezelfde computer. Volmandaat in de pagina zelf staat op de
  [roadmap](wiki/Roadmap.md) (stap 4). Programma's bereiken een server via een [WebSocket](websocket.md) (Engels).
- Bestaande websites zonder Volmandaat-deur vragen nog altijd klikken.
- Het opvolgbestand is niet ondertekend. Een sessie die haar `mark` teruggeeft, merkt een lijst
  die werd ingekort. Een sessie zonder `mark` merkt dat niet.
- Getest in Chromium, bestuurd door een script. Nog niet geprobeerd met een assistent in Chrome
  of in de browser van Claude op een echte deur.
