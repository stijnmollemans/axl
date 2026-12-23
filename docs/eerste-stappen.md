# Eerste stappen met Volmandaat, voor wie een AI-assistent gebruikt

Deze gids is voor u als u een assistent zoals Claude laat meewerken op kantoor, in de winkel of
thuis, en u wilt weten wat Volmandaat voor u doet. U hoeft niet te kunnen programmeren om hem te lezen.
Wie bouwt, leest beter de [snelstart voor ontwikkelaars](quickstart.md).
[English](first-steps.md) · [Français](premiers-pas.md)

## Wat Volmandaat is, in drie zinnen

Een assistent die echt iets voor u doet, zoals een factuur boeken, de verwarming lager zetten of
een betaling klaarzetten, moet daarvoor praten met een programma of een toestel. Volmandaat is de taal
voor dat gesprek. Ze is altijd versleuteld, en het toestel of programma controleert zelf of de
assistent mag wat hij vraagt.

## Wat u ervan merkt

| U wilt | Zo gaat het met Volmandaat |
| --- | --- |
| Dat de assistent niet meer kan dan u toestaat | U geeft hem een recht met grenzen, bijvoorbeeld "facturen boeken tot 5.000 euro, tot vanavond". Wat erbuiten valt, weigert het toestel of programma zelf, ook als de assistent zich vergist of misleid wordt. |
| Eerst zien wat er gaat gebeuren | U krijgt de opdracht als een gewone zin te lezen, bijvoorbeeld "Roep ledger.book aan met nr = 2026-0412, amount = 1210.0, vat_rate = 21 (hooguit één keer)". Die zin wordt gemaakt uit het bericht zelf, dus wat u goedkeurt is wat er vertrekt. Een proefrun controleert alles zonder iets uit te voeren. |
| Dat niets twee keer gebeurt | Valt de verbinding weg en probeert de assistent opnieuw, dan wordt de boeking of betaling toch maar één keer uitgevoerd. |
| Een tweede paar ogen bij grote bedragen | Boven een grens die u kiest, moet een tweede persoon precies die ene opdracht ondertekenen. |
| Een plafond over de hele dag | Een budget telt over alle opdrachten samen, bijvoorbeeld hooguit 5.000 euro per dag of 200 ml per nacht. |
| Een bewijs achteraf | Het toestel ondertekent een ontvangstbewijs. Iedereen kan dat later nakijken, zonder het toestel te moeten vertrouwen of bereiken. |
| Een recht meteen stoppen | Laptop gestolen of medewerker weg: één ondertekend bericht trekt het recht in, samen met alles wat ervan werd doorgegeven. |
| Dat niemand meeleest | Elk gesprek is versleuteld en beide kanten bewijzen wie ze zijn. Voor gegevens die jaren geheim moeten blijven kiest u de hybride of post-quantum beveiliging. |

## Is dit vandaag iets voor u?

Eerlijk: Volmandaat is experimenteel. Het is een open taal met een werkende referentie, geen kant-en-klaar
product.

- Er is een [app](../app/README.md) die Volmandaat toont en het u laat proberen. Een assistent met een echt
  toestel verbinden is iets anders: dat moet iemand met wat technische kennis opzetten.
- Toestellen worden vandaag niet met Volmandaat geleverd. In de praktijk loopt het via een brug: uw
  assistent praat met de brug zoals met elke andere koppeling, en de brug praat Volmandaat met het
  toestel of programma. Voor oude toestellen en wagens bestaat er een adapter.
- De geteste praktijkgevallen draaien tegen nagebootste systemen (bank, boekhouding, lamp,
  pomp). De berichten, de rechten, de versleuteling en de logboeken zijn echt.
- De controles op de veiligheid zijn intern gebeurd, met hulp van AI. Er is nog geen onafhankelijke
  externe audit. Gebruik Volmandaat dus niet waar een fout mensen in gevaar brengt, en lees de
  [disclaimer](../DISCLAIMER.md): u gebruikt het op eigen risico.

Volmandaat is gratis en open source. Er is geen abonnement en geen bedrijf dat uw gegevens ziet: alles
draait op uw eigen toestellen.

## Bekijk het zelf, in vijf minuten

De eenvoudigste weg is de app: [download ze](https://stijnmollemans.github.io/volmandaat/?lang=nl#download) voor Windows, macOS of Linux,
installeer ze zoals elk ander programma en kies een van de 13 klussen uit de praktijk.
De bestanden zijn niet
ondertekend met een betaald certificaat, dus Windows en macOS waarschuwen bij de eerste start; op de
downloadpagina staat wat u dan kiest.

Of gebruik Python (versie 3.10 of nieuwer, gratis op [python.org](https://www.python.org/downloads/)):
open een opdrachtvenster (Windows: "Terminal" of "PowerShell"; Mac: "Terminal") en typ deze twee
regels:

```
pip install "https://github.com/stijnmollemans/volmandaat/archive/refs/heads/main.zip#subdirectory=python"
python -m volmandaat demo --lang nl
```

U ziet dan een kort verhaal dat echt op uw computer gebeurt: u geeft een assistent het recht om
een lamp te bedienen tot 60 %, de lamp voert 40 % uit en weigert 90 %, er volgt een proefrun, de
lamp ondertekent een bewijs, een vreemde met een gekopieerd recht wordt geweigerd, en nadat u het
recht intrekt, gebeurt er niets meer. De lamp is nagebootst; de sleutels, de versleuteling en de
controles zijn echt.

Wilt u het weer weg: verwijder Volmandaat zoals elk ander programma, of `pip uninstall volmandaat`.

## Zo zet u het in bij uw eigen assistent

Dit zijn de vier stappen. De technische uitwerking, met de exacte commando's, staat in de gids van
de [MCP-brug](mcp-bridge.md); geef die aan wie het voor u opzet.

1. **Sleutels maken.** U als eigenaar, de assistent en elk toestel of programma krijgen elk een
   eigen sleutel. Uw eigenaarssleutel bewaart u zoals een bankkaart: wie hem heeft, kan rechten
   uitdelen.
2. **Goedkeuren wat de assistent te zien krijgt.** U overloopt de lijst met acties (bijvoorbeeld
   "factuur maken", "saldo lezen") en keurt ze één voor één goed. Verandert de beschrijving van een
   actie later, dan wordt ze geblokkeerd tot u opnieuw goedkeurt.
3. **Een recht geven.** U bepaalt wat, tot welke grens, op welk toestel en hoe lang. Begin klein
   en kort: een recht van acht uur dat alleen leest, is een goed begin.
4. **De assistent verbinden.** In Claude Desktop is dat één blokje instellingen dat naar de brug
   wijst. Daarna vraagt u gewoon in uw eigen woorden wat u wilt.

## Als de assistent zegt dat iets niet lukt

| De assistent meldt | Wat het betekent | Wat u doet |
| --- | --- | --- |
| geweigerd (`denied`) | De opdracht valt buiten het recht: een te hoog bedrag, een ander toestel, of het recht is verlopen. | Niets, als dat de bedoeling was. Anders geeft u een ruimer of nieuw recht. |
| goedkeuring nodig (`approval_required`) | Een tweede persoon moet precies deze opdracht ondertekenen. | Lees de zin na en laat de aangeduide persoon tekenen. |
| budget op (`over_budget`) | Het plafond van aantal of bedrag is bereikt. | Wachten op de volgende dag of maand als het recht een budget per periode heeft, of een nieuw recht geven. |
| ingetrokken (`revoked`) | Het recht is stopgezet. | Een nieuw recht geven als de assistent mag verderwerken. |
| gewijzigd (`changed`) | Een actie ziet er anders uit dan toen u ze goedkeurde. | Bekijk wat er veranderd is en keur opnieuw goed, of niet. |
| niet beschikbaar (`unavailable`) | Het toestel antwoordde niet of kon zijn telling niet bewaren. De afloop is onbekend. | Laat de assistent opnieuw proberen: dankzij de sleutel "hooguit één keer" gebeurt er niets dubbel. |

## Woorden die u tegenkomt

| Woord | Betekenis |
| --- | --- |
| Agent | Een AI-assistent die zelf stappen uitvoert, niet alleen antwoordt. |
| Recht (capability, token) | Een ondertekend briefje van de eigenaar: wie mag wat, tot welke grens, op welk toestel, tot wanneer. |
| Toestel | Alles aan de andere kant: een lamp, een robot, maar ook een boekhoudpakket of een website. |
| Brug (bridge, gateway) | Het programma dat tussen uw assistent en een toestel vertaalt. |
| Plan | Eén bericht met een hele reeks stappen, bijvoorbeeld vijftig facturen boeken. Sneller en goedkoper dan vijftig losse vragen. |
| Proefrun (dry run) | Alles controleren zonder iets uit te voeren. |
| Ontvangstbewijs (receipt) | Een door het toestel ondertekend bewijs van wat er gebeurd is. |
| Handshake | De eerste seconde van een verbinding, waarin beide kanten sleutels uitwisselen. |
| Hybride, post-quantum | Twee beveiligingsmodi die ook bestand zijn tegen de kwantumcomputers van later. Uitleg: [beveiligingsmodi](beveiligingsmodi.md). |
| Logboek (audit log) | De lijst van alles wat gevraagd, uitgevoerd en geweigerd werd. Achteraf knoeien valt op. |

## Verder lezen

- [Waarom Volmandaat](waarom-volmandaat.md): toepassingen in boekhouding, winkel, robotica en recht, met metingen
- [Zekerheid rond één handeling](zekerheid.md): budget, tweede handtekening, intrekken, ontvangstbewijs
- [De geteste praktijkgevallen](scenarios.md) (Engels)
- [De website](https://stijnmollemans.github.io/volmandaat/?lang=nl)
