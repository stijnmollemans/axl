# Meer toepassingen die de anderen niet hebben

20 december 2026. Bedacht door **Stijn Mollemans**. Geschreven door Claude (Fable 5.2) op vraag
van Stijn: zoek verder en breder naar toepassingen die andere agent-protocollen niet hebben.

English: [more-use-cases-2026-12-20.md](more-use-cases-2026-12-20.md). Dit volgt op
[landschap-2026-12-20.md](landschap-2026-12-20.md), dat de protocollen zelf vergeleek. Alles
hieronder is online gelezen op 20 december 2026; de links staan onderaan. Veel ervan is
ontwerpwerk dat om de paar weken verandert, en sommige pagina's waren maar voor een deel te
lezen. Waar dat telt, staat het erbij.

## 1. Wat er gezocht is, en wat er bovenkwam

- Een openbaar register van agent-protocollen met **769** vermeldingen.
- De toepassingsdocumenten van de IETF: diep zoeken, een klein model dat zwaar werk doorgeeft
  aan een groot, storingen opsporen in telecomnetwerken, assistenten in het netwerk, spraak.
  Ze gaan allemaal over servers.
- Sector per sector: liften en robots, hotels, laboratoria, het elektriciteitsnet, water,
  voedseltransport, bedrijfswagens, audits.

Projecten die niet in de eerste vergelijking stonden:

| Project | Wat het doet | Waar het ophoudt |
| --- | --- | --- |
| **Model Hardware Standard** (Anthropic, onderzoekspreview, augustus 2026) | Eén manier waarop agents labo- en fabriekstoestellen vinden en bedienen; bereikbaar via MCP | Een driver op de computer naast het toestel geeft de grenzen op. Twee analyses van 27 augustus en 4 september 2026 vonden geen gepubliceerde regels voor aanmelden, rechten of audit, en nog geen specificatie |
| **Attenuating Authorization Tokens** (IETF-ontwerp, juni 2026) | Getekende tokens die een houder kan vernauwen zonder iemand iets te vragen, met grenzen op argumenten en een bezitsbewijs bij elke oproep | Alleen handtekeningen, geen versleuteling. In het deel van de tekst dat te lezen was: geen telling over meerdere oproepen. JSON; een compacte vorm staat in een bijlage |
| **Agent Identity Protocol** (paper, maart 2026) | Ketens van getekende blokken over MCP en A2A, lokaal nagekeken door de ontvangende server | Een budget is een plafond per overdracht; niemand telt op wat er is uitgegeven. Geen intrekking in versie 1. Het verslag van wat er gedaan is, schrijft de agent die het deed zelf. Niet bedoeld voor kleine toestellen |
| **Agent Transport Protocol** (IETF-ontwerp, augustus 2026) | Post die bewaard en doorgestuurd wordt en een hele agent van het ene datacenter naar het andere verhuist | Berichten tot 50 MB; geen manier om een toestel te bereiken |
| MeshClaw, MESH-API, Raven, Agent Relay Protocol | Agents die over LoRa-mesh of Bluetooth praten als het internet weg is | Experimenteel. Ze dragen berichten over; het toestel aan het eind kijkt geen recht na |
| Otis Integrated Dispatch | Een cloudkoppeling waarmee robots een lift roepen | Werkt met de liften van die fabrikant |
| MCP in hotels (Apaleo en anderen) | Agents wijzigen boekingen, tarieven en rapporten in het boekingssysteem van het hotel | "Vooral werk voor het personeel"; niets in de kamer van de gast |
| Veel registervermeldingen voor ontvangstbewijzen, uitgavenlimieten, goedkeuring door een persoon, intrekken | Elk lost één van de vier op | Ze draaien op servers of op een blockchain. Geen enkele die te lezen was, is bedoeld voor het toestel zelf |

De losse mogelijkheden bestaan dus elders, en dat mag gewoon gezegd worden. Wat nergens
gevonden is, is de combinatie: het **toestel zelf** kijkt een getekend recht na, met een
budget, een tweede handtekening en een intrekking, geeft een getekend ontvangstbewijs, en doet
dat alles zonder netwerk, in een paar honderd bytes, op oude of heel kleine apparatuur.

## 2. Zes dingen die alleen werken als het toestel zelf nakijkt

1. **Geen netwerk bij het toestel.** Een pompstation in een veld, een oplegger aan een laadkade,
   een liftschacht. Protocollen die een autorisatieserver bevragen, hebben op dat moment een
   lijn ernaartoe nodig.
2. **Geen account.** Een hotelgast, een leerling, een koerier, een uitzendkracht. Met OAuth wordt
   elk van hen eerst ergens geregistreerd. Een getekend recht geef je af zoals een sleutel, en
   het stopt vanzelf.
3. **Bewijs voor een derde.** Het loonkantoor, de netbeheerder, een verzekeraar, een revisor of
   een leerkracht kijkt een cijfer na met alleen de publieke sleutel van het toestel. Geen
   portaal van een leverancier ertussen.
4. **Eén budget voor iedereen aan wie het recht is doorgegeven.** Doorgeven vermenigvuldigt het
   recht niet: het toestel telt.
5. **Oude sturing, nieuwe regels.** De lift of de koelcel uit de jaren negentig wordt niet
   aangepast; de getekende grens wordt nagekeken voor er iets op de oude draad komt.
6. **Een toestel dat slaapt.** Een meter op batterij die een paar seconden per dag luistert, kan
   zich niet elke keer een volledige handdruk veroorloven.

## 3. Negen nieuwe gevallen, gebouwd en getest

Alle negen draaien in de testreeks ([scenarios.md](scenarios.md), nummers 22 tot 30; code in
[python/examples/scenarios.py](../python/examples/scenarios.py)). De toestellen zijn
nagebootst in het geheugen; de berichten, rechten, handtekeningen, versleuteling en logs zijn
de echte. Hiermee telt de reeks 30 scenario's en 250 controles.

| # | Geval | Wie wint wat | Waarom de anderen het niet kunnen | Gemeten |
| --- | --- | --- | --- | --- |
| 22 | **Thuisladen van een bedrijfswagen** | Het loonkantoor krijgt de kWh van de bedrijfswagen, getekend door de laadpaal, en verder niets van het huis. De werknemer houdt de controle en beëindigt het recht bij vertrek | Sommige laadpalen tekenen meterstanden voor het systeem van hun uitbater, en elke fabrikant heeft een eigen portaal. Een agent-protocol waarin de laadpaal een derde antwoordt met een bewijs dat die derde alleen kan nakijken, is niet gevonden | 1 bericht per maand, ontvangstbewijs 284 bytes |
| 23 | **Een pompstation zonder netwerk** | De opdracht van de controlekamer reist mee als een recht in de telefoon van een technicus. Het station kijkt alleen drie handtekeningen na, draait één keer, tekent een ontvangstbewijs en neemt onderweg een intrekking aan | MCP en A2A bevragen een autorisatieserver. DCP vertrouwt zijn brug. De tokens van AAT en AIP zijn offline na te kijken, op een server | opdracht en antwoord 976 bytes op de lokale verbinding, waarvan het ontvangstbewijs 284; intrekking 147 |
| 24 | **Een watermeter op batterij die slaapt** | De meter wordt uitgelezen in de seconden dat hij luistert. Het debiet begrenzen vraagt een tweede handtekening en kan nooit onder de ondergrens in het recht | MCP en A2A gaan uit van een server die altijd aan staat. Bij de protocollen voor kleine toestellen heeft DCP geen versleuteling en µACP geen rechten. TLS kan een sessie ook hervatten; hier kijkt de meter daarbij nog altijd het recht en de tweede handtekening na | 136 bytes om te heropenen in plaats van 490 |
| 25 | **Een robot neemt de lift** | Robots van twee fabrikanten gebruiken één lift uit de jaren negentig. Het ziekenhuis tekent de verdiepingen en een gedeeld budget; geen cloud van een fabrikant | Elke liftfabrikant heeft een eigen cloudkoppeling, voor zijn eigen liften | 1 bericht per rit, 6 frames op de oude draad |
| 26 | **Eén tafel per groep in een schoollabo** | Een groep werkt aan haar eigen tafel tot de bel; de leerkracht tekent gevaarlijke waarden; de tafel tekent de metingen, zodat een labverslag na te kijken is | Het Lab Agent Protocol beschrijft dit voor onderzoekslabo's en is niet gebouwd. MHS is een preview zonder gepubliceerde rechten. Geen van beide is voor een tafel van een paar euro | 10 meetpunten in 1 bericht, ontvangstbewijs 246 bytes |
| 27 | **Een thuisbatterij helpt het net** | De grenzen van de eigenaar staan in het recht, niet alleen in een contract. De omvormer telt de maand en tekent elke levering; de factuur is lijn per lijn na te kijken | Flexibiliteitssignalen hebben hun eigen standaarden. Grenzen die de eigenaar tekende en die de omvormer nakijkt, met een ontvangstbewijs, zijn niet gevonden | 3 ontvangstbewijzen, 5 kWh afgerekend van 5,5 gevraagd |
| 28 | **De koudeketen aan de laadkade** | De winkel weigert een levering op cijfers die de logger tekende. Vervoerder, winkel en verzekeraar hoeven nergens over te twisten | Loggergegevens zitten in de cloud van elke fabrikant. Een samenvatting die een derde aan de kade kan nakijken, zonder netwerk, is niet gevonden | 96 metingen als één samenvatting, 2 berichten |
| 29 | **De revisor bekijkt één boekjaar** | De revisor krijgt één jaar, alleen om te lezen, en bewijs van waar een cijfer vandaan kwam. Het bedrijf krijgt een log van wat er is geopend en sluit de deur met één bericht | Met OAuth is een recht meestal een scope die een beheerder instelt in de systemen van de klant. Eén jaar, een reeks rekeningen en een overdracht aan een junior die alleen nauwer kan, horen daar niet bij | 5 rekeningen in 1 bericht |
| 30 | **Een hotelkamer voor de eigen assistent van de gast** | De eigen assistent van de gast bedient de kamer van check-in tot check-out, met een budget voor roomservice. Geen app, geen account | Hotels gebruiken agents voor personeelswerk op het boekingssysteem; de assistent van een gast zou eerst een account in de systemen van het hotel nodig hebben | 4 rechten bij check-in, 1 bericht voor de avond |

Voor een boekhoudkantoor zijn 22, 27, 28 en 29 de eerste om naar te kijken: elk vervangt een
cijfer dat iemand overtypte, of een portaal waar iemand op inlogde, door een getal dat getekend
is waar het gemeten werd.

## 4. Gevonden, en AXL kan het nog niet

Even eerlijk als de rest:

| Geval | Waarom vandaag niet | Wat ervoor nodig is |
| --- | --- | --- |
| **Een verzegelde opdracht zonder enig kanaal**: door een datadiode, bij een satellietpassage, op een USB-stick | Een bericht in één richting kan opgenomen en opnieuw verstuurd worden, dus de specificatie laat daar niets door dat iets verandert (§5.1). Scenario 23 heeft daarom een kort live kanaal aan de kast nodig | Een recht met een budget van één oproep maakt een opgenomen opdracht onschadelijk, want het toestel telt. Dat is een wijziging van §5.1 en vraagt een eigen nazicht |
| **Een toestel overdragen aan een nieuwe eigenaar**: een huis, een wagen of een machine wordt verkocht | De sleutel van de eigenaar wordt gezet bij de installatie | Een getekende overdracht die elk recht van de oude eigenaar in één keer beëindigt |
| **Elk van meerdere personen moet vrijgeven** (vergrendelen en labelen bij onderhoud) | Een goedkeuringsregel noemt één goedkeurder | k van n goedkeuringen (staat al als open vraag in §16) |
| **Een budget per maand** zonder elke maand een nieuw recht | Een budget loopt zolang het recht geldt | Budgetten per periode (§16) |
| **Noodtoegang met nazicht achteraf** | Zo'n regel bestaat niet | Een recht dat één keer werkt, altijd een ontvangstbewijs achterlaat en de eigenaar verwittigt |
| **Bewijs dat de agent naast het toestel staat** | Geluid en NFC sluiten doorsturen niet uit | Tijdsgrenzen; moeilijk om goed te doen |
| **Eenheden in waarden** (DCP, LAP en MHS hebben ze) | Grenzen zijn kale getallen | Een eenheidsveld in de schemanotatie |
| **Dit alles op de chip** | Gebouwd sinds deze lijst gemaakt is: budgetten, goedkeuringen, intrekkingen en ontvangstbewijzen zitten sinds v0.8.0 in de C-kern (ongeveer 10 kB programmageheugen) | Een test op een echte chip |

## 5. Bronnen

Gelezen op 20 december 2026.

- Register van agent-protocollen: https://agencyprotocol.dev/ (de lijst was voor een deel te lezen)
- Toepassingen bij de IETF: https://www.ietf.org/archive/id/draft-scrm-aiproto-usecases-02.html
- Model Hardware Standard: https://www.ibm.com/think/news/who-controls-machine-anthropic-extends-mcp-physical-world en https://kingy.ai/blog/anthropic-model-hardware-standard-mhs/ (analyses van derden; de preview zelf was niet te lezen)
- Attenuating Authorization Tokens: https://www.ietf.org/archive/id/draft-niyikiza-oauth-attenuating-agent-tokens-01.html (het laatste zesde van de tekst is niet gelezen)
- Agent Identity Protocol: https://arxiv.org/abs/2603.24775
- Agent Transport Protocol: https://datatracker.ietf.org/doc/draft-sharif-agent-transport-protocol/
- Agents over radio en mesh: https://resilientcomms.org/ai-agent-comms
- Autorisatie in MCP: https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization
- Getekende meterstanden van laadpalen: https://openchargealliance.org/ocpp-info-whitepapers/signed-meter-values-eichrecht-paper/ (alleen de titel)
- Robots en liften: https://www.therobotreport.com/otis-shares-secrets-controlling-elevators-robots/
- Hotels: https://www.hospitalitynet.org/news/4135158.html
- Thuisladen: https://www.attentia.be/nl/nieuws/vergoeding-laadkosten-thuis-derde-kwartaal-2026 , https://www.fleet.be/bedrijfswagens-dit-zijn-de-creg-tarieven-voor-de-terugbetaling-van-thuisladen-in-q4-2026/ , https://www.creg.be/nl/consumenten/prijzen-en-tarieven/tarief-voor-terugbetaling-thuisladen-bedrijfswagens
- Water: Algemeen waterverkoopreglement, https://www.farys.be/en/file-download/download/public/3868906
- Flexibiliteit: https://www.vlaamsenutsregulator.be/elektriciteit-en-aardgas/netbeheer/flexibiliteit

Deze verwijzingen leggen uit waarom de gevallen eruitzien zoals ze eruitzien. Ze zijn geen
juridisch, fiscaal of veiligheidsadvies: zie [DISCLAIMER.md](../DISCLAIMER.md).

AXL is bedacht door Stijn Mollemans. Zie [NOTICE](../NOTICE).
