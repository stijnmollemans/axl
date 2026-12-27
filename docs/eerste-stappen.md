# Eerste stappen met Volmandaat

Deze gids is voor wie een assistent zoals Claude laat meewerken op kantoor, in de winkel of thuis. U hoeft
niet te kunnen programmeren. Bent u ontwikkelaar, lees dan de [snelstart](quickstart.md) (Engels).
[English](first-steps.md) · [Français](premiers-pas.md)

## Wat is Volmandaat?

Stel dat een assistent voor u een factuur boekt, de verwarming lager zet of een betaling klaarzet. Dan moet
hij met een programma of een toestel praten. Volmandaat is de taal waarin ze dat doen. Alles wat ze sturen
is versleuteld, en het programma of toestel kijkt zelf na of de assistent mag doen wat hij vraagt.

## Wat merkt u ervan?

| U wilt | Zo gaat het |
| --- | --- |
| De assistent mag niet meer doen dan u toelaat | U geeft hem een recht met grenzen, bijvoorbeeld "facturen boeken tot 5.000 euro, tot vanavond". Vraagt hij meer, dan weigert het programma of toestel dat. Dat geldt ook als hij zich vergist of als iemand hem om de tuin leidt. |
| Eerst zien wat er gaat gebeuren | U leest de opdracht als een gewone zin, bijvoorbeeld "Roep ledger.book aan met nr = 2026-0412, amount = 1210.0, vat_rate = 21 (hooguit één keer)". Die zin wordt uit het bericht zelf gemaakt. U kunt ook een proefrun vragen. Dan wordt alles nagekeken en niets uitgevoerd. |
| Niets mag twee keer gebeuren | Valt de verbinding weg en probeert de assistent het opnieuw, dan wordt de factuur toch maar één keer geboekt of betaald. |
| Iemand anders moet meekijken bij grote bedragen | U kiest een grens. Daarboven moet een tweede persoon die ene opdracht tekenen. |
| Een maximum voor de hele dag | U geeft een budget voor alle opdrachten samen, bijvoorbeeld 5.000 euro per dag of 200 ml per nacht. |
| Achteraf kunnen bewijzen wat er gebeurd is | Het toestel tekent een ontvangstbewijs. Iedereen kan dat later nakijken, ook zonder verbinding met het toestel. |
| Een recht meteen stoppen | Is er een laptop gestolen of gaat er iemand weg, dan trekt u het recht in met één getekend bericht. Alles wat van dat recht is doorgegeven, stopt mee. |
| Niemand mag meelezen | Elk gesprek is versleuteld en beide kanten bewijzen wie ze zijn. Moeten gegevens jaren geheim blijven, dan kiest u de hybride of de post-quantumbeveiliging. |

## Kunt u er vandaag al iets mee?

U kunt het proberen. Volmandaat is nog experimenteel, en er is nog geen afgewerkt product.

- In de [app](../app/README.md) kunt u het uitproberen met voorbeelden. In [Mijn kantoor](eigen-kantoor.md)
  werkt u met uw eigen klantdossiers. Om uw assistent met een ander programma of toestel te verbinden, hebt u iemand met wat technische kennis nodig.
- U kunt nog geen toestellen kopen waar Volmandaat in zit. Uw assistent praat met een brug, zoals met elke
  andere koppeling, en die brug praat met het programma of toestel. Voor oude toestellen en wagens is er
  een adapter.
- We testen met een nagebootste bank, boekhouding, lamp en pomp. De berichten, de rechten, de
  versleuteling en de logboeken zijn echt.
- We hebben de veiligheid zelf nagekeken, met hulp van AI. Een onafhankelijke audit is er nog niet. Gebruik
  Volmandaat dus niet waar een fout mensen in gevaar kan brengen. U gebruikt het op eigen risico, lees
  daarvoor de [disclaimer](../DISCLAIMER.md).

Volmandaat is gratis en open source. Er is geen abonnement. Het draait op uw eigen toestellen, dus uw
gegevens komen niet langs ons.

## Probeer het in vijf minuten

Met de app gaat het het makkelijkst. [Download ze](https://stijnmollemans.github.io/axl/?lang=nl#download)
voor Windows, macOS of Linux, installeer ze zoals elk ander programma en kies een van de 13 klussen. We
hebben geen betaald certificaat voor de bestanden, dus Windows en macOS geven bij de eerste start een
waarschuwing. Op de downloadpagina staat wat u dan kiest.

Het kan ook met Python 3.10 of nieuwer, gratis op [python.org](https://www.python.org/downloads/). Open een
opdrachtvenster (op Windows heet dat "Terminal" of "PowerShell", op een Mac "Terminal") en typ deze twee
regels:

```
pip install "https://github.com/stijnmollemans/axl/archive/refs/heads/main.zip#subdirectory=python"
python -m volmandaat demo --lang nl
```

U geeft een assistent het recht om een lamp tot 60 % te zetten. De lamp doet 40 % en weigert 90 %. Daarna
volgt een proefrun en tekent de lamp een ontvangstbewijs. Iemand die het recht gekopieerd heeft, wordt
geweigerd. Trekt u het recht in, dan doet de lamp niets meer. De lamp is nagebootst. De sleutels, de
versleuteling en de controles zijn echt.

Wilt u Volmandaat weer weg? Verwijder de app zoals elk ander programma, of typ `pip uninstall volmandaat`.

## Zo gebruikt u het met uw eigen assistent

Dit gebeurt in vier stappen. De commando's staan in de gids van de [MCP-brug](mcp-bridge.md) (Engels).
Geef die aan wie het voor u opzet.

1. **Sleutels maken.** U, de assistent en elk programma of toestel krijgen een eigen sleutel. Bewaar uw
   eigen sleutel zoals een bankkaart, want wie hem heeft, kan rechten uitdelen.
2. **Kiezen wat de assistent te zien krijgt.** U krijgt een lijst met acties, zoals "factuur maken" of
   "saldo lezen", en keurt ze één voor één goed. Verandert de beschrijving van een actie later, dan is ze
   geblokkeerd tot u ze opnieuw goedkeurt.
3. **Een recht geven.** U beslist wat hij mag, tot welke grens, op welk toestel en hoelang. Begin klein,
   bijvoorbeeld met een recht dat acht uur geldt en alleen mag lezen.
4. **De assistent verbinden.** In Claude Desktop voegt u één blokje toe aan de instellingen. Daarna vraagt u
   gewoon wat u nodig hebt.

## Als de assistent zegt dat iets niet lukt

| De assistent meldt | Wat er gebeurd is | Wat u doet |
| --- | --- | --- |
| geweigerd (`denied`) | De opdracht valt buiten het recht. Het bedrag is te hoog, het is een ander toestel, of het recht is verlopen. | Was dat de bedoeling, dan hoeft u niets te doen. Anders geeft u een ruimer of een nieuw recht. |
| goedkeuring nodig (`approval_required`) | Een tweede persoon moet deze opdracht tekenen. | Lees de zin na en laat die persoon tekenen. |
| budget op (`over_budget`) | Het maximum aantal of bedrag is bereikt. | Heeft het recht een budget per dag of maand, dan wacht u tot de volgende. Anders geeft u een nieuw recht. |
| ingetrokken (`revoked`) | Het recht is stopgezet. | Mag de assistent verder werken, geef hem dan een nieuw recht. |
| gewijzigd (`changed`) | Een actie ziet er anders uit dan toen u ze goedkeurde. | Kijk wat er veranderd is. Is het in orde, keur ze dan opnieuw goed. |
| niet beschikbaar (`unavailable`) | Het toestel antwoordde niet of kon zijn telling niet bewaren. We weten niet of de opdracht is uitgevoerd. | Laat de assistent het opnieuw proberen. Hij stuurt dezelfde sleutel mee, dus er gebeurt niets dubbel. |

## Woorden die u tegenkomt

| Woord | Betekenis |
| --- | --- |
| Agent | Een AI-assistent die zelf stappen uitvoert. |
| Recht (capability, token) | Een briefje dat de eigenaar tekent: wie mag wat, tot welke grens, op welk toestel en tot wanneer. |
| Toestel | Alles aan de andere kant. Dat kan een lamp of een robot zijn, maar ook een boekhoudpakket of een website. |
| Brug (bridge, gateway) | Het programma dat vertaalt tussen uw assistent en een toestel. |
| Plan | Eén bericht met een hele reeks stappen, bijvoorbeeld vijftig facturen boeken. |
| Proefrun (dry run) | Alles nakijken zonder iets uit te voeren. |
| Ontvangstbewijs (receipt) | Een bewijs van wat er gebeurd is, getekend door het toestel. |
| Handshake | Het begin van een verbinding, waarin beide kanten sleutels uitwisselen. |
| Hybride, post-quantum | Twee manieren van beveiligen die ook tegen toekomstige kwantumcomputers gemaakt zijn. Zie [beveiligingsmodi](beveiligingsmodi.md). |
| Logboek (audit log) | De lijst van alles wat gevraagd, uitgevoerd en geweigerd is. Verandert iemand er later iets aan, dan valt dat op. |

## Verder lezen

- [Waarom Volmandaat](waarom-volmandaat.md): voorbeelden uit de boekhouding, de winkel, het magazijn en het recht, met metingen
- [Budget, tweede handtekening, intrekken en ontvangstbewijs](zekerheid.md)
- [Alle geteste praktijkgevallen](scenarios.md) (Engels)
- [De website](https://stijnmollemans.github.io/axl/?lang=nl)
