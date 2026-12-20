# Wat er al bestaat, wat daar ontbreekt, en wat AXL daarom gebouwd heeft

20 december 2026. Bedacht door **Stijn Mollemans**. Geschreven door Claude (Fable 5.2) op vraag
van Stijn: opnieuw zoeken naar projecten zoals AXL, hun functies vergelijken, nagaan wat anders
is en wat ze missen, en werken aan de praktische toepassingen die ze missen.

English: [landscape-2026-12-20.md](landscape-2026-12-20.md). De eerste vergelijking staat in
[re-evaluation-2026-12-19.md](re-evaluation-2026-12-19.md); dit document voegt toe wat sindsdien
gevonden is. Alles hieronder is online gelezen op 19 en 20 december 2026; de links staan
onderaan. Verschillende van deze projecten zijn ontwerpen die om de paar weken veranderen.
Controleer dus de bron voor u op een cel van een tabel steunt.

## 1. Bestaat er al iets zoals AXL?

Gedeeltelijk, in stukken. Niets van wat gevonden is, combineert ze. Het veld is in 2026 snel
gegroeid:

| Project | Wat het is | Draait op een chip | Versleuteling | Wie controleert de rechten | Status |
| --- | --- | --- | --- | --- | --- |
| [MCP](https://modelcontextprotocol.io) | Tools en gegevens voor één AI-host | nee | TLS per schakel | de server, met OAuth | feitelijke standaard; revisie 2026-07-28 is stateless |
| [A2A](https://a2a-protocol.org) | Taken tussen agents | nee | TLS per schakel | de server, met OAuth of API-sleutels | v1.0; ACP is er in 2025 in opgegaan |
| **Device Context Protocol (DCP)** | Een taalmodel bestuurt microcontrollers: kop van 6 bytes + CBOR, over UART / MQTT / BLE | ja: 27,6 kB flash op een ESP32 | geen; optionele HMAC van 16 bytes tegen wijzigen | de **brug**; toestellen controleren in v0.x zelf geen tokens | paper van mei 2026, MIT-code |
| µACP | Agentberichten voor IoT, 4 werkwoorden, TLV | ja (ongeveer 25 kB) | OSCORE / EDHOC | geen bevoegdheden | individueel IETF-ontwerp |
| **Lab Agent Protocol (LAP)** | Agent naar laboratoriumtoestel, met veiligheidsklassen, reserveringen en ondertekende resultaten | nee (JSON-RPC over HTTPS) | mTLS of OAuth per schakel | de agent van het toestel; goedkeuringen gebonden aan een hash van de parameters | ontwerppaper van juni 2026, "nog niet geïmplementeerd" |
| SLIM (AGNTCY, Cisco) | Berichtenlaag onder A2A en MCP: gRPC, groepen | nee | MLS van eind tot eind, optioneel | de toepassing | individueel IETF-ontwerp, nov. 2026 |
| IronMesh | Lokaal netwerk van agents over LAN en LoRa (Reticulum), wachtrij zonder verbinding | klasse Raspberry Pi | X25519 + XSalsa20; tussenstations lezen de inhoud tenzij een strikte optie aan staat | bevoegdheden *ontdekken*, geen ondertekende rechten | alfa, één beheerder, v0.9.5 |
| Pilot Protocol | Tunnels van punt tot punt en NAT-doorgang voor agents | nee | X25519 + AES-GCM | niet beschreven | AGPL |
| Agent Handshake Protocol (AHP) | Een website verklaart wat agents er mogen doen | nee | gewone HTTP | bearer-token; "requesting_agent is zelf opgegeven" | ontwerp 0.1 |
| Idempotente postbus over LoRa | Ondertekende ontvangstbewijzen, zodat een verloren antwoord nooit een tweede pompdosis geeft | gateway | handtekeningen, geen versleuteling | ondertekende verzoeken | individueel IETF-ontwerp, dec. 2026 |
| TRAIL (Cisco) | Ondertekende, met een Merkle-boom geketende registraties van wat agents doen, met getuigen | nee | n.v.t. | een rand buiten de agent | individueel IETF-ontwerp, nov. 2026 |
| CoAP-agentontwerp (Ericsson) | Een taalmodel bestuurt CoAP-toestellen die het zelf ontdekt | toestellen: ja | zoals CoAP | ACE | ontwerp van een IETF-onderzoeksgroep, juli 2026 |

Twee dingen hebben het beeld veranderd sinds de eerste vergelijking:

1. **De IETF heeft een werkgroep opgericht, `agentproto`**, met een goedgekeurd charter. Die
   gaat standaardiseren hoe een *dialoog* tussen agents een naam krijgt, in leven blijft en
   hervat wordt over HTTP, QUIC en gelijkaardige transporten. Het document met vereisten
   (9 december 2026) is de beste openbare lijst van wat de praktijk vraagt. Het zegt niets over
   kleine toestellen en laat auditgegevens buiten beschouwing.
2. **DCP is het eerste gepubliceerde protocol met hetzelfde vertrekpunt als AXL**: MCP raakt niet
   tot bij een microcontroller, dus geef het toestel een compacte binaire taal met bevoegdheden,
   eenheden en een bit voor een proefrun. Het is getest met vijf taalmodellen tegen zes soorten
   aanvallen. Zijn eigen lijst van beperkingen is waar AXL verschilt: geen versleuteling, het
   toestel vertrouwt zijn brug, tokens zijn "grof, zonder begrenzing van het tempo of binding
   aan parameters", geen transacties over meerdere toestellen.

## 2. Wat anders is aan AXL

| | AXL | De andere |
| --- | --- | --- |
| Eén taal van server tot 8-bit-chip | profielen Full, Core, Nano (40 kB) en Pico, dezelfde berichten | MCP, A2A, LAP en SLIM stoppen bij een server of telefoon; DCP en µACP beginnen bij de chip en hebben een brug nodig om een agent te bereiken |
| Altijd versleuteld van eind tot eind | Noise, ook over een gateway, LoRa en geluid; hybride en post-kwantum | per schakel (TLS), optioneel (SLIM) of afwezig (DCP, AHP) |
| Het toestel controleert het recht zelf, zonder verbinding | ondertekende keten, gecontroleerd op de chip | een autorisatieserver die online moet zijn, of een brug voor het toestel |
| Een kanaal openen | 444 bytes, 1 heen-en-weer, identiteit en versleuteling inbegrepen; 128 bytes om te heropenen | elders gemeten zonder versleuteling of aanmelding: MCP 2 keer heen-en-weer en ongeveer 2,3 kB, A2A 1 keer en ongeveer 0,7 kB (zie "The Cost of Saying Hello"; niet dezelfde meting, enkel voor de orde van grootte) |
| Minder tokens voor het model | plannen: 50 facturen in 2 beurten | Anthropics "code execution with MCP" haalt hetzelfde door gegenereerde code uit te voeren |
| Spreekt met oude toestellen | adapters voor Modbus, seriële lijnen, OBD-II | DCP en het CoAP-ontwerp gaan uit van nieuwe firmware |

## 3. Wat de andere missen, als gevallen uit de praktijk

Wie de vereisten van de IETF-groep naast de beperkingen legt die de projecten zelf opgeven,
komt uit bij vier gevallen die in elk kantoor, elke werkplaats en elke afdeling voorkomen, en
die bijna niemand op het toestel zelf oplost:

| Geval uit de praktijk | Gevraagd door | Stand elders | AXL tot vandaag |
| --- | --- | --- | --- |
| **"Deze laptop is gestolen, stop zijn rechten nu."** Een recht intrekken, met alles wat ervan doorgegeven is | IETF CMN-8, CMN-9, CMN-10 | MCP en A2A: vraag het aan de OAuth-server, online, per schakel. DCP, µACP, IronMesh: niets | niet mogelijk; een token bleef geldig tot het verliep |
| **"Boven 500 euro tekent een tweede persoon."** Goedkeuring van één exacte handeling, één keer bruikbaar | IETF B2-1 tot B2-4; het ontwerp van Rosenberg en Jennings wil dit "met cryptografische zekerheid" | LAP beschrijft het (niet gebouwd). A2A dekt het niet. In MCP is het aan de host-toepassing | enkel goedkeuring van een *tool* voor het eerste gebruik |
| **"Hooguit 2.000 euro vandaag, hooguit 200 ml op dit voorschrift."** Een budget over veel aanroepen | het reserveringsbudget van LAP; DCP noemt het ontbreken een beperking | niet in MCP, A2A, DCP, µACP | enkel een grens per aanroep |
| **"Bewijs dat je het ingediend hebt, en wanneer."** Een ontvangstbewijs dat een derde kan controleren | het LoRa-postbusontwerp, TRAIL, de ondertekende resultaten van LAP | TRAIL is het meest volledige ontwerp, voor servers. Niets voor kleine toestellen | een geketend logboek op het toestel, niets om mee te nemen |

## 4. Wat gebouwd is: AXL 0.7

Alle vier zitten in de Python-referentie, in de specificatie (§5.9 tot §5.12), in 55 nieuwe
tests en in vier nieuwe geteste scenario's ([scenarios.md](scenarios.md), nummers 18 tot 21).
Uitleg voor gebruikers: [zekerheid.md](zekerheid.md).

Update, AXL 0.8 (dezelfde dag): de C-kern voor kleine chips doet nu alle vier op de chip zelf,
voor ongeveer 10 kB programmageheugen ([c/README.md](../c/README.md), nagekeken in
[audits/2026-12-20-c-guard-audit.md](audits/2026-12-20-c-guard-audit.md)).

- **Intrekken** (§5.11): één ondertekend bericht van 147 bytes. Iedereen mag het afleveren, dus
  het bereikt ook een toestel waar de ondertekenaar zelf niet bij kan. Alles wat van het
  ingetrokken recht doorgegeven was, stopt mee, ook een bewaard antwoord en een onthouden
  keten. Blijft gelden na een herstart.
- **Goedkeuring** (§5.10): de eigenaar schrijft in het recht zelf wie moet meetekenen en vanaf
  welk bedrag. De goedkeuring noemt één exacte aanroep, één agent, één toestel, en werkt één keer.
- **Budget** (§5.9): staat in het recht, wordt geteld door het toestel. Het recht doorgeven
  vermenigvuldigt het budget niet.
- **Ontvangstbewijs** (§5.12): ondertekend door het toestel, 284 bytes, zonder verbinding te
  controleren met enkel de openbare sleutel van het toestel. Een herhaling na een verloren
  antwoord levert hetzelfde bewijs op.

Een onafhankelijke controlerun heeft de nieuwe code voor publicatie nagekeken en 11 bevindingen
bevestigd, waarvan twee hoog (elke houder van een recht kon de tabellen van het toestel
vullen). Alle zijn opgelost, elk met een test:
[audits/2026-12-20-certainty-audit.md](audits/2026-12-20-certainty-audit.md). Dit is een interne,
door AI ondersteunde controle, geen externe audit.

## 5. Waar de andere voor liggen, eerlijk

| Zij hebben | AXL vandaag |
| --- | --- |
| Een ecosysteem: duizenden MCP-servers, A2A in producten, een IETF-werkgroep | bruggen naar MCP en A2A, geen eigen verspreiding |
| Eén dialoog-id en één annulering door alle schakels (IETF B3-3, B3-4, B5-3) | een trace-id in `meta`, dat de bruggen niet doorgeven |
| Audio en video in real time, grote bestanden (IETF A1-4, A1-8) | hooguit 65 kB per bericht; streaming is beschreven, niet gebouwd |
| Eenheden in het type van een waarde (DCP, LAP) | grenzen zonder eenheden |
| Transparantielogboeken met getuigen (TRAIL) | een geketend logboek per toestel; een ontvangstbewijs legt één regel vast |
| Routering in een mesh en NAT-doorgang (IronMesh, Pilot) | punt tot punt, via gateways |
| Getest tegen meerdere taalmodellen onder aanval (DCP: 675 aanroepen, 5 modellen) | geteste scenario's, geen aanvalsstudie met een model in de lus |
| Budgetten, goedkeuringen en intrekkingen op de chip | gebouwd in de C-kern sinds 0.8, gemeten in een emulator; nog niet op een echte chip gedraaid |
| Externe controle | enkel interne, door AI ondersteunde audits |

Deze punten staan bij de open vragen van de specificatie (§16) en in de
[roadmap](wiki/Roadmap.md).

## Bronnen

Gelezen op 19 en 20 december 2026. De lijst met links staat in de Engelse versie:
[landscape-2026-12-20.md](landscape-2026-12-20.md#sources).
