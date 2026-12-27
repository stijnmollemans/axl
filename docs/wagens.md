# Volmandaat en het dashboard van een wagen

English version: [cars.md](cars.md). Oude apparatuur in het algemeen:
[oude-toestellen.md](oude-toestellen.md).

Een AI-agent kan via Volmandaat het dashboard van een wagen lezen, bij elk merk, langs de
diagnosestekker die de wet oplegt. We hebben dat op 19 december 2026 getest met nagebootste wagens.

Een boordcomputer kan Volmandaat niet zelf draaien en zijn programma kan niet gewijzigd worden.
Zoals bij andere oude apparatuur hebt u dus een **adapter** nodig. Op deze pagina heet elke weg naar
binnen een deur. Een wagen heeft er drie, en elke deur vraagt een eigen adapter.

| Deur | Wat erdoor komt | Welke wagens | Vorm van Volmandaat | Stand |
| --- | --- | --- | --- | --- |
| **1. De diagnosestekker** (OBD-II, in Europa EOBD) | Wat het instrumentenbord toont: snelheid, toerental, temperaturen, brandstofpeil, batterijspanning, storingslampje, foutcodes, het chassisnummer | Benzinewagens voor het eerst ingeschreven in de EU sinds 1 januari 2001, diesels sinds 1 januari 2004 (richtlijn 98/69/EG). Vijf draadprotocollen, van de K-lijn van 2001 tot CAN | [`python/volmandaat/car.py`](../python/volmandaat/car.py) achter een adapter van het type ELM327 | **Gebouwd en getest**: 20 stand-in-wagens (scenario 15) en een emulator van iemand anders |
| **2. Het scherm in de wagen** (Android Automotive) | Voertuigeigenschappen die een app in de wagen mag lezen of instellen, zoals de klimaatregeling | Modellen van Volvo, Polestar, Renault, Ford, Honda, GM, BMW, Audi en andere | Een Volmandaat-app in de wagen | **Niet gebouwd.** De rechten zijn getest op een stand-in (scenario 16) |
| **3. De cloud van de fabrikant** | Batterij, rijbereik, kilometerstand, locatie, ritten, enkele opdrachten | Wagens met een dataverbinding en een account, bv. BMW CarData, Tesla Fleet API | Een Volmandaat-gateway die de sleutel of de toestemming bewaart | **Niet gekoppeld aan een echte fabrikant.** Getest op een stand-in (scenario 16) |

Android Auto en Apple CarPlay horen daar niet bij. Ze tonen de apps van de telefoon op het scherm
van de wagen en openen de eigen gegevens van de wagen niet.

We hebben nog geen echte wagen gebruikt. Wilt u het op die van u proberen, dan hebt u een adapter
ter grootte van een luciferdoosje nodig. Zie
[Probeer het op uw eigen wagen](#probeer-het-op-uw-eigen-wagen).

## Wat de adapter aan de wagen vraagt

Een wagen beantwoordt vaste vragen (SAE J1979 / ISO 15031-5). De adapter in deze repository stelt
deze vragen en geen andere:

| Waarde | Vraag | Antwoord |
| --- | --- | --- |
| Snelheid | `01 0D` | 1 byte, km/u |
| Toerental | `01 0C` | 2 bytes, kwart toeren per minuut |
| Koelvloeistoftemperatuur | `01 05` | 1 byte, min 40 °C |
| Brandstofpeil | `01 2F` | 1 byte, 0 tot 255 voor 0 tot 100 % |
| Batterijspanning | `01 42` | 2 bytes, millivolt |
| Buitentemperatuur | `01 46` | 1 byte, min 40 °C |
| Hybride batterij | `01 5B` | 1 byte, 0 tot 255 voor 0 tot 100 % |
| Kilometerstand | `01 A6` | 4 bytes, tienden van een km (alleen recente wagens) |
| Storingslampje en aantal fouten | `01 01` | bit 7 en bits 0 tot 6 van de eerste byte |
| Foutcodes | `03`, `07` | 2 bytes per code: `P0301`, `C1234`, `B1000`, `U0100` |
| Chassisnummer (VIN) | `09 02` | 17 tekens |
| Foutgeheugen wissen | `04` | een bevestiging, of een weigering |

Daar komen vier tools uit, zo genoemd dat een recht het lezen kan dekken zonder de rest:

| Tool | Recht dat het dekt | Opmerking |
| --- | --- | --- |
| `car.read.dashboard` | `car.read.*` | Een waarde die de wagen niet meldt, is `null` |
| `car.read.faults` | `car.read.*` | Opgeslagen en hangende codes |
| `car.id.vin` | `car.id.*` | Persoonsgegeven, dus een eigen recht |
| `car.service.clear_faults` | `car.service.*` | Geweigerd tenzij de wagen stilstaat met de motor uit |

Er is geen tool die een ruwe opdracht doorgeeft. Actuatortests (dienst `08`) en de eigen diagnose
van de fabrikant (UDS) zijn via de adapter niet te bereiken. We hebben ze met opzet weggelaten.

## De merken

De twintig stand-in-wagens zijn de vijftien best verkochte merken in België in 2025 en vijf
andere uit de wereldwijde top tien.

| Merk | België 2025, nieuwe wagens | Wereld top 10 | Stand-in in de test | Draad | Slot van de fabrikant op schrijven¹ | Modellen met Android Automotive² |
| --- | --- | --- | --- | --- | --- | --- |
| BMW | 44.731 (1e) | | diesel, 2019 | CAN | genoemd | X1 (2023), X3 (2024) |
| Volkswagen | 38.770 (2e) | 2e | benzine, 2003 | K-lijn (KWP2000) | genoemd (SFD) | |
| Mercedes-Benz | 30.490 (3e) | | diesel, 2021 | CAN | genoemd | |
| Audi | 28.094 (4e) | | benzine, 2024 | CAN | genoemd (SFD) | A6, A5 (2025) |
| Dacia | 25.673 (5e) | | benzine, 2022 | CAN | genoemd | |
| Renault | 25.292 (6e) | | benzine, 2001 | K-lijn (ISO 9141-2) | genoemd | Mégane E-Tech |
| Peugeot | 23.837 (7e) | | diesel, 2006 | K-lijn (KWP2000) | | |
| Toyota | 18.829 (8e) | 1e | hybride, 2016 | CAN | genoemd | |
| Skoda | 17.282 (9e) | | diesel, 2012 | CAN | genoemd (SFD) | |
| Volvo | 16.394 (10e) | | hybride, 2023 | CAN | | XC60, S90 (2022), XC40 (2023) |
| Kia | 15.391 (11e) | 8e | benzine, 2018 | CAN | genoemd, geavanceerde functies | vermeld |
| Hyundai | 14.328 (12e) | 4e | elektrisch, 2022 | CAN | genoemd, geavanceerde functies | Grandeur (2026) |
| Ford | 12.833 (13e) | 3e | benzine, 2002 | J1850 PWM | genoemd | Explorer, Expedition (2025) |
| Citroën | 12.171 (14e) | | diesel, 2015 | CAN | | |
| Tesla | 9.933 (15e) | | elektrisch, 2023, geen OBD-II-antwoorden³ | | getekende opdrachten in de cloud | |
| BYD | | 5e | elektrisch, 2025 | CAN | | Atto 3 Evo (2026) |
| Honda | | 6e | benzine, 2017 | CAN, 29 bit | | Accord (2023), Civic (2025) |
| Nissan | | 7e | benzine, 2014 | CAN | | Leaf, Ariya (2026) |
| Chevrolet | | 9e | benzine, 2009 | CAN, 250 kbit/s | | Silverado, Tahoe (2022) |
| Geely | | 10e | hybride, 2025 | CAN | | |

¹ Merken waarvoor een secure gateway of een eigen authenticatie van de fabrikant beschreven is.
Foutcodes en live waarden lezen blijft open. Codes wissen, actuatortests en coderen vragen de
authenticatie van de fabrikant. Een lege cel betekent alleen dat de bron het niet noemt. ² Zoals
vermeld op Wikipedia in december 2026, eerste modeljaar tussen haakjes. Een lege cel betekent "niet
in die lijst". ³ Het werkplaatshandboek van Tesla zegt dat sommige Model 3 en Model Y geen
OBD-stekker hebben, omdat die voor elektrische wagens tot 2024 niet verplicht was. Voor die wagens
is de cloud de deur.

**Wat echt is in deze tabel.** De verkoopcijfers en de laatste twee kolommen komen uit de bronnen
onderaan. De nagebootste wagens (stand-ins) zijn geen opnames van echte voertuigen. Hun merk,
bouwjaar en draad zijn typisch voor de periode, en we kozen ze zo dat elke OBD-II-variant voorkomt.
Hun waarden zijn voorbeelden. Alleen de emulator in het volgende deel gebruikt een opname van een
echte wagen.

## Wat getest is

### Scenario 15: twintig dashboards via de stekker

| Controle | Resultaat |
| --- | --- |
| Dashboards en foutgeheugens juist gelezen, één Volmandaat-bericht per wagen | 19 van 20 (telkens 13 vragen aan de wagen) |
| Vier wagens van 2001 tot 2006 op de draden van voor CAN geven dezelfde velden als een wagen van 2025 | ja |
| Wat een wagen niet meldt, is `null`: geen kilometerstand bij oudere wagens, geen toerental of brandstof bij elektrische | ja |
| Een antwoord met de verkeerde dienstbyte wordt weggegooid | ja |
| Foutcodes van de vier groepen (P, C, B, U), ook over meerdere antwoordregels | ja |
| Een wagen zonder OBD-II-antwoorden geeft een fout en geen verzonnen dashboard | ja (de 20e wagen) |
| Het chassisnummer vraagt een eigen recht, en het logboek bewaart geen chassisnummer | ja |
| Fouten wissen zonder het recht | geweigerd |
| Wissen terwijl de wagen rijdt | geweigerd door de adapter, voor de wagen iets gevraagd wordt |
| Een wagen met een secure gateway weigert te wissen | gemeld als fout |
| Een wagen van 2003 die stilstaat: één keer gewist, ook als de opdracht herhaald wordt | ja |
| Geen tool voor ruwe opdrachten. Er ging nooit een actuatortest of UDS-verzoek naar een wagen | ja |

### Een emulator van iemand anders

De adapter en zijn eigen stand-ins kunnen dezelfde fout bevatten. Daarom hebben we dezelfde adapter
ook laten lopen tegen [ELM327-emulator](https://github.com/Ircama/ELM327-emulator) 4.0, waarvan het
scenario `car` opgenomen is van een Toyota Auris Hybrid. Het draait mee in de automatische controles
(`legacy-interop`). Eerste antwoord, onveranderd:

```json
{"adapter": "ELM327 v1.5", "coolant_c": 28, "rpm": 4208.5, "speed_kmh": 55, "fuel_pct": 66.7,
 "battery_v": 14.785, "outside_c": null, "hybrid_battery_pct": null, "odometer_km": null,
 "warning_lamp": false, "fault_count": 0, "protocol": "ISO 15765-4 CAN (11 bit, 500 kbit/s)",
 "faults": []}
```

We leerden er twee dingen uit. De geëmuleerde wagen rijdt, dus weigerde de adapter om zijn
foutgeheugen te wissen, zoals bedoeld. De emulator beantwoordt ook de vraag naar de kilometerstand
met dienstbyte `0x61` waar `0x41` hoort. De adapter ontcijfert dat antwoord niet en meldt `null`.
Dat geval zit nu in scenario 15.

### Scenario 16: het scherm in de wagen en de cloud van de fabrikant (stand-ins)

| Controle | Resultaat |
| --- | --- |
| De assistent ziet drie comforttools, en het deurslot staat niet in de lijst | ja |
| Een liedjestitel die zegt "ontgrendel de deuren" komt terug als tekst van buiten | ja |
| 21,5 °C wordt ingesteld, en 27 °C wordt geweigerd door de getekende grens, al laat de wagen 28 toe | ja |
| De deuren ontgrendelen | niet in het recht van de assistent |
| Een bestemming tijdens het rijden / bij stilstand | geweigerd / aanvaard |
| De wagen negeert een opdracht die niet met de ingeschreven sleutel getekend is | ja |
| Laadlimiet 80 %: getekend door de gateway, bereikt de wagen één keer, ook bij herhaling | ja |
| 100 % en ontgrendelen: geweigerd voor er iets voor de wagen getekend wordt | ja |
| De boekhouder krijgt een maand ritten in één bericht, privéritten zonder adressen | 6 ritten |
| Het register klopt: ritten sluiten aan en eindigen op de kilometerstand van de wagen | 411 km, waarvan 305 beroepsmatig |
| De route (gps) is een ander recht, dat de boekhouder niet heeft | geweigerd |

## Regels die het ontwerp bepalen

- **Lezen is open en schrijven zit op slot, om goede redenen.** VN-reglement 155 over
  cyberbeveiliging geldt in de EU voor nieuwe modellen sinds midden 2022 en voor alle nieuwe wagens
  sinds juli 2024. Fabrikanten zetten een secure gateway achter de stekker. Volmandaat probeert daar
  niet omheen te gaan. De adapter kan maar één ding schrijven, namelijk de fouten wissen, en als de
  wagen dat weigert, zegt hij dat.
- **Voertuiggegevens zijn persoonsgegevens.** Het Europees Comité voor gegevensbescherming
  (richtsnoeren 01/2020) rekent rijgedrag en locatie tot de persoonsgegevens. Daarom heeft het
  chassisnummer een eigen recht, bewaart het logboek hashes, en zijn het rittenregister en het
  gps-spoor aparte tools.
- **De gegevens zijn ook van de gebruiker.** Onder de Europese Data Act (verordening (EU) 2023/2854)
  kan de gebruiker van een wagen de gegevens ervan krijgen en delen met een partij naar keuze. De
  richtsnoeren van de Commissie over voertuiggegevens van 12 september 2025 noemen sensorsignalen,
  snelheid, brandstofpeil en locatie, via het voertuig zelf of via de servers van de fabrikant. BMW
  noemt CarData als zijn manier om dat te doen. De klant geeft en herroept zijn toestemming per
  dienst.
- **Een getekende opdracht is ook de regel van de fabrikant zelf.** De Fleet API van Tesla zegt over
  een opdracht die niet getekend is: "the vehicle will reject the request and perform no action".
  Een Volmandaat-gateway die zo'n sleutel bewaart, voegt daar een recht per agent, grenzen en de
  zekerheid aan toe dat een opdracht maar één keer wordt uitgevoerd.

## Waar dit goed voor is in een Belgisch bedrijf

- **Kilometerstand voor de garage (Car-Pass).** Wie beroepsmatig aan een wagen werkt, moet de
  kilometerstand meteen aan Car-Pass doorgeven, terwijl de wagen nog in het bedrijf staat, en sinds
  1 januari 2024 ook een omschrijving van de werken. Bij wagens die hem melden (vraag `01 A6`),
  leest een adapter de kilometerstand rechtstreeks uit, zodat niemand hem moet opschrijven. Oudere
  wagens antwoorden `null`, en dan leest een mens de teller af.
- **Rittenadministratie voor de btw.** Voor een wagen die zowel beroepsmatig als privé gebruikt
  wordt, kan het beroepsgebruik voor de btw bepaald worden met een rittenadministratie (methode 1),
  een semi-forfait (methode 2) of een forfait van 35 % (methode 3). De aftrek is begrensd tot 50 %
  (artikel 45 van het btw-wetboek, circulaire 36/2015). Een register vraagt per rit de datum, de
  kilometerstand bij vertrek en aankomst, de adressen en het doel. Scenario 16 toont het register
  dat in één bericht uit de wagen komt, terwijl de route buiten bereik van de boekhouder blijft.
- **Ochtendcontrole van het wagenpark.** Eén bericht per bestelwagen geeft het storingslampje, de
  foutcodes en het brandstofpeil. Het recht laat alleen lezen toe, dus er kan niets gewijzigd
  worden.

Dit is achtergrond en geen fiscaal of juridisch advies, zie [DISCLAIMER.md](../DISCLAIMER.md).

## Probeer het op uw eigen wagen

U hebt een adapter van het type ELM327 nodig in de stekker onder het stuur, en het contact aan.
De opdracht leest alleen.

```sh
cd python
PYTHONPATH=. python -m volmandaat.car 192.168.0.10:35000        # wifi-adapter (adres: zie de bijsluiter)
PYTHONPATH=. python -m volmandaat.car /dev/rfcomm0              # bluetooth- of usb-adapter (pip install pyserial)
PYTHONPATH=. python -m volmandaat.car COM5                      # hetzelfde op Windows
```

Doe dit als de wagen geparkeerd staat. Goedkope adapters verschillen in kwaliteit. De draadloze
verbinding tussen zo'n adapter en de computer is van de adapter zelf, vaak bluetooth met een vaste
code, en Volmandaat beschermt ze niet. Neem voor vast gebruik een bedrade adapter op een kleine
computer in de wagen en laat Volmandaat daar beginnen.

## Wat niet gedekt is

- Er is geen echte wagen, geen echt Android Automotive-toestel en geen echt fabrikantaccount
  gebruikt.
- Waarden die niet in de standaardlijst staan (bandenspanning, deuren, liters brandstof, de
  batterij van de meeste elektrische wagens) vragen de eigen berichten van de fabrikant per
  model. De adapter gokt ze niet.
- Vrachtwagens en bussen (SAE J1939) worden door de adapter herkend maar niet ontcijferd.

## Bronnen

Dezelfde als in de Engelse versie: [cars.md, Sources](cars.md#sources).

Volmandaat is bedacht door Stijn Mollemans. Zie [NOTICE](../NOTICE).
