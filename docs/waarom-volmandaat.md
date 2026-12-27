# Waarom Volmandaat: voorbeelden en metingen

English: [why-volmandaat.md](why-volmandaat.md). Français : [pourquoi-volmandaat.md](pourquoi-volmandaat.md).
De cijfers komen uit [`bench/`](../bench/README.md). U kunt ze daar zelf opnieuw laten berekenen.

## Eén bericht, drie vormen

Een mens, een AI en een machine lezen een bericht elk op hun eigen manier. Volmandaat heeft voor elk een vorm:

| Voor | Vorm | Voorbeeld |
| --- | --- | --- |
| een mens | zin | `Roep ledger.book aan met nr = 2026-0412, amount = 1210.0, vat_rate = 21 (hooguit één keer, sleutel 2026-0412) (#7).` |
| een AI | JSON-tekst | `{"v":1,"op":"call","id":7,"to":"ledger.book","args":{"nr":"2026-0412","amount":1210.0,"vat_rate":21},"meta":{"idem":"2026-0412"}}` |
| een machine | 72 bytes binair, daarna versleuteld | `a6 00 01 01 03 02 07 03 6b 6c 65 64 67 65 72 2e 62 6f 6f 6b …` |

Van binair naar JSON en terug gaat er niets verloren. De zin is er zodat u kunt nalezen wat u goedkeurt. Een
model leert de JSON-vorm uit de [primer](../PRIMER.md), zo'n 1.300 tokens. Het ene model doet dat een stuk
beter dan het andere, zie [wat we gemeten hebben](models.md). Een chip van 40 kB gebruikt de binaire vorm.

## Wat we gemeten hebben

| Meting | MCP-stijl | Volmandaat | Verschil |
| --- | --- | --- | --- |
| Tokens die de AI leest om 50 facturen te boeken (gunstigste geval voor MCP) | 28.420 | 2.069 | −93 % |
| Hetzelfde met één aanroep per beurt | 902.022 | 2.069 | −99,8 % |
| Tijd voor die taak (schatting) | 85 s (358 s) | 6 s | ~15× (~60×) sneller |
| Tokens om 20 boekhoudfuncties te tonen | 1.430 | 649 (178 met een beperkt recht) | −55 % (−88 %) |
| Bytes voor één boeking, versleuteld | 1.116 | 180 | −84 % |
| Bytes om een beveiligd kanaal te openen | 4.268, 2 rondes | 444, 1 ronde | −90 % |
| Eén sensorvraag via geluid | 5,4 s | 2,4 s | −56 % |

De meeste winst komt van plannen. De assistent stuurt de hele routine in één bericht, de server kijkt elke
stap na en alleen de samenvatting komt terug. Het model hoeft dus niet alles te lezen wat ertussen gebeurt.
De binaire vorm maakt berichten kleiner op het netwerk, maar het model heeft daar niets aan, want dat ziet nooit
binair. Meer daarover in de [herevaluatie](re-evaluation-2026-12-19.md) (Engels). De grafieken staan in de
[Engelse versie](why-volmandaat.md) en op [de website](https://stijnmollemans.github.io/axl/?lang=nl).

## Waar u het kunt gebruiken

In al deze voorbeelden zijn de bank, de boekhouding en de toestellen nagebootst. In de [scenario's](scenarios.md)
(Engels) leest u wat we getest hebben.

### 1. De maandafsluiting voor winkels

Een boekhoudkantoor krijgt de aankoopfacturen van zijn klanten via Peppol. Sinds 1 januari 2026 zijn e-facturen
tussen Belgische btw-plichtige ondernemingen verplicht, en vanaf 2028 is e-rapportering gepland. Een assistent
lijst de facturen op, kijkt het btw-tarief (0, 6, 12 of 21 %) en de gestructureerde mededeling na, boekt ze en
zet de betalingen klaar.

| | Zonder Volmandaat | Met Volmandaat |
| --- | --- | --- |
| Werk voor het model bij 50 facturen | 101 aanroepen, 28.000 tot 900.000 tokens, 4 tot 102 beurten | één plan, ongeveer 2.100 tokens, 2 beurten |
| Tijd (schatting) | 1,5 tot 6 minuten | ongeveer 6 seconden |
| De verbinding valt weg en de assistent probeert opnieuw | een factuur kan twee keer geboekt worden | de boekhouding herkent de sleutel (`meta.idem`) en boekt één keer |
| Grenzen voor bedragen | in de prompt van de assistent | in het getekende recht (`amount: [0, 5000]`), en de boekhouding kijkt ze na |
| Nakijken voor de afsluiting | niets | een proefrun (`meta.dry`) kijkt de rechten en de argumenten van het hele plan na |
| Bewijs voor de revisor | de logs van het AI-programma | een logboek van elke stap dat u als zinnen kunt lezen, en waarin latere wijzigingen opvallen |

### 2. Koelingen en rekken in de winkel

De koelingen van een supermarkt geven hun temperatuur door voor het logboek voedselveiligheid, en de rekken hun
voorraad. Een chip van enkele euro's kan dat met het Nano-profiel (we maten 40 kB flash en ongeveer 6 kB RAM).
Elke melding is versleuteld en heeft een teller, dus een herhaalde of vervalste meting wordt geweigerd. De
assistent krijgt een recht om het logboek te lezen en kan er niets in wijzigen.

### 3. Robots in het magazijn

Een assistent stuurt opdrachten naar een robotarm die goederen oppakt en neerzet. Het recht begrenst de zone en
de snelheid (`speed: [0, 0.5]`), en de arm weigert alles daarbuiten. De hele reeks gaat in één plan, en u kunt
eerst een proefrun doen. Het blijft werken als er wifi-pakketten verloren gaan of in de verkeerde volgorde
aankomen. Een commando is 150 bytes via UDP. Als JSON via HTTPS is dat ongeveer 1 kB.

### 4. Contracten

Een assistent verzamelt clausules uit contracten en klasseert ze. De tekst van een contract wordt gemerkt als
tekst van buiten, en de assistent weet dat hij opdrachten daarin niet mag volgen. Krijgt een functie plots een
andere beschrijving, dan is ze geblokkeerd tot iemand ze opnieuw goedkeurt. Probeert de assistent het klasseren
opnieuw, dan komt er geen tweede exemplaar bij.

### 5. Twee assistenten aan de telefoon

Twee assistenten die elkaar aan de telefoon krijgen, schakelen over van spraak naar versleutelde gegevens via
geluid. Een sensorvraag duurt dan 2,4 seconden in plaats van 5,4, en beide bewijzen wie ze zijn. We testten dit
met geluid in het geheugen. Assistenten die MCP of A2A spreken, bereiken Volmandaat-toestellen via de bruggen.

### 6. Thuis, op het veld, in de zorg en in de fabriek

- **Thuis (Home Assistant).** De avondroutine gaat in één bericht. U tekent hoe hoog de verwarming mag. Aan de
  sloten kan de assistent niet, en hij ziet ze zelfs niet.
- **Op het veld.** Een versleutelde bodemmeting is 51 bytes en past in het kleinste LoRaWAN-frame. De kraan
  weigert meer minuten water dan u getekend hebt.
- **In de zorg.** Een nachtronde langs 24 kamers geeft alleen de meldingen terug. Een medicatielade gaat één keer
  open, met een recht dat de verpleegkundige voor vijf minuten doorgeeft.
- **In de fabriek.** Een onderhoudsfirma krijgt een recht voor één machine tijdens één onderhoudsbeurt. Wie dat
  recht doorgeeft, kan het alleen kleiner maken.
- **Pakjes.** Een vak van een pakketautomaat gaat één keer open, voor één koerier, tien minuten lang.
- **IT.** Een assistent ziet en gebruikt alleen staging. Een plan dat aan productie raakt, mislukt in de proefrun.

### 7. Gegevens die jaren geheim moeten blijven

Jaarrekeningen, contracten en zorgdossiers moeten jaren geheim blijven. Wie het verkeer vandaag opneemt, kan het
later misschien ontcijferen met een kwantumcomputer. Daarom kiest u per verbinding:

| Modus | Sleuteluitwisseling | Een kanaal openen |
| --- | --- | --- |
| klassiek | X25519 | 468 bytes |
| hybride | X25519 en ML-KEM-768 samen | 2.756 bytes |
| post-quantum | ML-KEM-1024, met ML-DSA-87 voor de identiteiten | 24.264 bytes |

Daarna zijn de berichten in elke modus even groot, en dezelfde twee partijen openen het kanaal later opnieuw met
128 bytes. De C-kern voor chips kan klassiek en hybride. Kleine en oude toestellen blijven op klassiek, als het
nodig is met een gedeelde sleutel of achter een gateway met een aparte ingang. Hoe u kiest, leest u in
[beveiligingsmodi](beveiligingsmodi.md).

![Bytes om een kanaal te openen per beveiligingsmodus](img/bytes-security.svg)

### 8. Budget, tweede handtekening, intrekken en ontvangstbewijs

We hebben de andere protocollen [vergeleken](landschap-2026-12-20.md), en bijna geen enkel doet deze vier dingen
op het toestel zelf. Volmandaat doet ze in Python en op kleine chips. Daar kosten ze ongeveer 13 kB
programmageheugen.

- **Een budget.** Bijvoorbeeld hooguit 500 euro per dag, of hooguit 200 ml voor deze opdracht. Het toestel telt
  zelf, ook na een herstart, en assistenten die elkaar helpen delen hetzelfde budget.
- **Een tweede handtekening.** Boven uw grens tekent een tweede persoon één opdracht. Die handtekening is 247
  bytes, werkt één keer en past niet op een andere opdracht.
- **Een recht intrekken.** Eén getekend bericht van 147 bytes stopt een gestolen laptop, en alles wat van zijn
  recht is doorgegeven.
- **Een ontvangstbewijs.** Het toestel tekent wat het gedaan heeft, het antwoord en het tijdstip, in 284 bytes.
  Een klant of een revisor kan dat later nakijken met de publieke sleutel van het toestel.

Hoe u ze gebruikt en wat ze niet doen: [zekerheid.md](zekerheid.md).

## Wat Volmandaat niet doet

- Het vervangt MCP en A2A niet. Het werkt ermee samen via bruggen.
- Modellen kunnen er geen ruwe "gedachten" mee uitwisselen. De berichten blijven leesbaar.
- Een onafhankelijke audit is er nog niet geweest. We hebben het zelf nagekeken, met hulp van AI
  ([rapporten](audits/)). Het is experimenteel, dus gebruik het niet waar een fout mensen in gevaar kan brengen.
