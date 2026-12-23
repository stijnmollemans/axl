# Waarom Volmandaat: praktische toepassingen en wat ze opleveren

Bedacht door **Stijn Mollemans**. Cijfers uit [`bench/`](../bench/README.md), reproduceerbaar.
English version: [why-volmandaat.md](why-volmandaat.md). Version française : [pourquoi-volmandaat.md](pourquoi-volmandaat.md).
Kiezen tussen post-quantum en hybride: [beveiligingsmodi.md](beveiligingsmodi.md).

## Volmandaat is een tolk

Mensen, AI's en machines hebben elk een andere vorm van hetzelfde bericht nodig. Volmandaat geeft één
bericht drie exacte vormen:

| Voor | Vorm | Voorbeeld |
| --- | --- | --- |
| een mens | zin | `Roep ledger.book aan met nr = 2026-0412, amount = 1210.0, vat_rate = 21 (hooguit één keer, sleutel 2026-0412) (#7).` |
| een AI | JSON-tekst | `{"v":1,"op":"call","id":7,"to":"ledger.book","args":{"nr":"2026-0412","amount":1210.0,"vat_rate":21},"meta":{"idem":"2026-0412"}}` |
| een machine | 72 bytes binair, daarna versleuteld | `a6 00 01 01 03 02 07 03 6b 6c 65 64 67 65 72 2e 62 6f 6f 6b …` |

Binair en JSON zetten zich zonder verlies in elkaar om. De zin is om te lezen en goed te keuren.
Een model leert Volmandaat uit de [primer](../PRIMER.md) (zo'n 1.300 tokens), en hoe goed verschilt per
model ([gemeten](models.md)); een chip van 40 kB spreekt de binaire vorm; een mens leest de zin.

## Waar de winst vandaan komt

| Meting | MCP-stijl | Volmandaat | Winst |
| --- | --- | --- | --- |
| Tokens die de AI leest om 50 facturen te boeken (gunstigste geval voor MCP) | 28.420 | 2.069 | −93 % |
| … met één tool-aanroep per beurt | 902.022 | 2.069 | −99,8 % |
| Geschatte tijd | 85 s (358 s) | 6 s | ~15× (~60×) sneller |
| Tokens om 20 boekhoudtools te tonen | 1.430 | 649 (178 met beperkte bevoegdheid) | −55 % (−88 %) |
| Bytes voor één boeking, versleuteld | 1.116 | 180 | −84 % |
| Bytes om een beveiligd kanaal te openen | 4.268, 2 rondes | 444, 1 ronde | −90 % |
| Eén sensorvraag via geluid | 5,4 s | 2,4 s | −56 % |

De grafieken staan in [why-volmandaat.md](why-volmandaat.md) en op de website.

**Belangrijk inzicht uit de herevaluatie:** het binaire formaat maakt berichten veel kleiner op het
netwerk, maar een AI-model ziet nooit binair. De grote winst voor AI komt van *plannen*: één bericht
met de hele routine, waarbij de server elke stap controleert en alleen de samenvatting terugstuurt.
Tussenresultaten gaan dus niet meer door het model. Zie [de herevaluatie](re-evaluation-2026-12-19.md).

## Toepassingen

### 1. Maandafsluiting voor retailklanten (finance)

Een boekhoudkantoor ontvangt de aankoopfacturen van zijn retailklanten via Peppol (verplicht voor
Belgische B2B-facturen sinds 1 januari 2026; boetes van € 1.500, € 3.000 en € 5.000 bij herhaling;
bijna-realtime e-rapportering gepland vanaf 2028). Een agent moet de facturen oplijsten, het
btw-tarief (0, 6, 12 of 21 %) en de gestructureerde mededeling controleren, boeken en betalingen
voorbereiden.

| | Zonder Volmandaat | Met Volmandaat |
| --- | --- | --- |
| Werk voor het model bij 50 facturen | 101 aanroepen via het model: 28.000 tot 900.000 tokens, 4 tot 102 beurten | één plan: ~2.100 tokens, 2 beurten |
| Tijd (schatting) | 1,5 tot 6 minuten | ~6 seconden |
| Dubbele boeking na een time-out | mogelijk | onmogelijk: `meta.idem` per factuur of per run |
| Bedraglimieten | in de prompt van de agent | in de ondertekende bevoegdheid (`amount: [0, 5000]`), gecontroleerd door het boekhoudsysteem zelf |
| Controle vóór de afsluiting | geen | `meta.dry` controleert rechten en argumenten van het hele plan |
| Bewijs voor de revisor | logs van de AI-omgeving | audit-log met hash-keten van elke stap, leesbaar als zinnen |

### 2. Koelketen en voorraad in winkels (IoT, administratie)

Koelingen in een supermarkt melden temperaturen voor het voedselveiligheidslogboek; rekken melden
voorraad. Een chip van enkele euro's draait het Volmandaat Nano-profiel (gemeten 40 kB flash, ~6 kB RAM)
en stuurt eenrichtingsrapporten (Noise K) met een teller, zodat een herhaalde of vervalste meting
geweigerd wordt. Een agent leest het logboek met een bevoegdheid die alleen mag lezen.

### 3. Magazijnrobots (robotica)

Een planner-agent stuurt pick-and-place-opdrachten naar een robotarm. De bevoegdheid begrenst zone
en snelheid (`speed: [0, 0.5]`), dus zelfs een verwarde of gemanipuleerde agent kan de arm daar niet
buiten sturen. Een volledige reeks gaat als één plan, kan eerst als proefrun, en de datagrammodus
blijft werken als wifi-pakketten verloren gaan. 150 bytes per commando via UDP in plaats van zo'n
1 kB JSON via HTTPS.

### 4. Contractwerk (legal)

Een agent verzamelt clausules uit contracten en archiveert ze. Tekst uit documenten wordt als
onbetrouwbaar gemarkeerd, zodat verborgen instructies in een contract niet uitgevoerd worden.
Toolbeschrijvingen zijn gehasht en vastgepind: verandert een tool zijn beschrijving, dan wordt hij
geblokkeerd tot een mens opnieuw goedkeurt. Archiveren gebruikt een idempotentiesleutel.

### 5. Agent tot agent

Twee agents die elkaar via de telefoon treffen, schakelen van spraak naar versleutelde data via
geluid. Agents die al MCP of A2A spreken, bereiken Volmandaat-toestellen via de bridges.

### 6. Buiten het kantoor: woning, landbouw, zorg, fabriek, logistiek, IT

Dezelfde bouwstenen werken in andere sectoren. Elk van deze gevallen draait van begin tot eind in
de testsuite, met gesimuleerde achterliggende systemen ([scenarios.md](scenarios.md), Engels):

- **Woning (Home Assistant)**: de avondroutine in één bericht; limieten voor de verwarming in het
  ondertekende recht; de agent kan niet aan de sloten en ziet ze zelfs niet; een tool die verandert
  na een update is geblokkeerd tot de eigenaar ze goedkeurt.
- **Landbouw**: een versleutelde bodemmeting is 51 bytes en past in het kleinste LoRaWAN-frame;
  de kraan weigert meer minuten water dan de ondertekende limiet.
- **Zorg**: een nachtronde over 24 kamers geeft alleen de meldingen terug; een medicatielade gaat
  één keer open, met een recht dat de verpleegkundige voor vijf minuten doorgeeft.
- **Industrie**: het recht van een onderhoudsfirma is gebonden aan één machine en één
  onderhoudsvenster, en elk niveau van doorgeven kan het alleen beperken.
- **Logistiek**: een vak van een pakketautomaat gaat precies één keer open, voor één koerier,
  gedurende tien minuten.
- **IT-beheer**: een agent ziet en gebruikt alleen staging; een plan dat productie raakt, faalt in
  de proefrun; een gestarte hulpagent krijgt minder dan zijn ouder.

### 7. Gegevens die lang geheim moeten blijven

Jaarrekeningen, contracten of zorgdossiers moeten jarenlang geheim blijven. Wie het verkeer
vandaag opneemt, kan het ontcijferen op de dag dat er een kwantumcomputer bestaat. Met Volmandaat kiest
u per verbinding: klassiek, hybride (X25519 en ML-KEM-768 samen) of post-quantum (ML-KEM-1024 en
ML-DSA-87). Een kanaal openen kost 468 bytes in klassiek, 2.756 in hybride en 24.264 in
post-quantum; daarna zijn de berichten even groot, en hetzelfde paar heropent zijn kanaal later in
128 bytes in elke modus. Kleine en oudere toestellen blijven op klassiek, zo nodig met een vooraf
gedeelde sleutel of achter een gateway met een aparte klassieke deur; de C-kern voor chips spreekt
ook hybride. Hoe u kiest: [beveiligingsmodi.md](beveiligingsmodi.md).

![Bytes om een kanaal te openen per beveiligingsmodus](img/bytes-security.svg)

### 8. Zekerheid rond één handeling

Vier gevallen komen in elk kantoor en elke werkplaats terug, en een vergelijking met de andere
protocollen ([landschap-2026-12-20.md](landschap-2026-12-20.md)) toonde dat bijna geen enkel ze op
het toestel zelf oplost. Volmandaat doet dat, in de Python-referentie sinds 0.7 en op kleine chips (de
C-kern) sinds 0.8, waar het ongeveer 13 kB programmageheugen kost:

- **Een budget over veel aanroepen**: hooguit 500 euro per dag in een recht voor een jaar, hooguit 200 ml op deze opdracht.
  Het toestel telt zelf, ook na een herstart, en hulpagents delen hetzelfde budget.
- **Een tweede handtekening**: boven een drempel tekent een tweede persoon voor één exacte
  handeling. De handtekening (247 bytes) past op niets anders en werkt één keer.
- **Een recht intrekken**: een gestolen laptop wordt gestopt met één getekend bericht van
  147 bytes, samen met alles wat van zijn recht is doorgegeven.
- **Een ontvangstbewijs**: de dienst tekent wat er gedaan is, het antwoord en het tijdstip
  (284 bytes). Een klant of een revisor kijkt het later na met alleen de publieke sleutel van de
  dienst.

Hoe u ze gebruikt, en wat ze niet doen: [zekerheid.md](zekerheid.md).

## Wat Volmandaat niet is

- Geen vervanging van MCP of A2A: Volmandaat overbrugt ze en voegt een veilige, compacte laag toe.
- Geen manier om ruwe "gedachten" tussen modellen uit te wisselen: Volmandaat blijft leesbaar.
- Niet door een derde geaudit: er zijn interne, AI-ondersteunde audits gebeurd
  ([rapporten](audits/)), geen onafhankelijke externe audit. Experimenteel, niet voor
  veiligheidskritische toepassingen.
