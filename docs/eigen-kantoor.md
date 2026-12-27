# Mijn kantoor: werken met uw eigen klantdossiers

[English](own-office.md) · [Français](mon-bureau.md)

In de [app](../app/README.md) staat links "Mijn kantoor". Daar maakt u een dossier per klant en sleept u er
e-facturen en rekeningafschriften in. Uw assistent kijkt ze na en stelt boekingen en betalingen voor. U keurt
die voorstellen goed, en daarna staat er een bestand klaar voor uw boekhouding of uw bank.

Volmandaat is nog experimenteel. Begin met één dossier en kijk de resultaten na. Wat nog niet kan, staat
onderaan.

## Zo begint u

1. Open de app en kies "Mijn kantoor".
2. Vul de naam, het btw-nummer en de rekening van uw klant in.
3. Lees uw leveranciers in met een CSV-bestand uit uw boekhouding. Er moet een kolom zijn met het btw-nummer
   en een met de IBAN. Elke rekening in dat bestand telt als door u nagekeken, dus kijk de lijst eerst na.
4. Sleep e-facturen (`.xml`) en afschriften in CODA (`.cod`) in het venster.

Hebt u geen lijst, dan houdt de app de eerste factuur van elke leverancier tegen. U zoekt de rekening op in een
contract of een oudere factuur en typt de laatste vier cijfers.

## Wat er wordt tegengehouden

| Op de factuur | Wat u ziet |
| --- | --- |
| Het btw-nummer van een andere klant | De factuur is aan een ander bedrijf gericht |
| Een leverancier die niet op uw lijst staat | Deze leverancier staat nog niet op uw lijst |
| Een nieuwe rekening van een bekende leverancier | Deze rekening staat niet op uw lijst. Bel de leverancier op een nummer dat u al had |
| Een fout in een bedrag, de btw of een controlegetal | De berekening, met het juiste bedrag erbij |

Hebt u zo'n factuur zelf nagekeken, dan kunt u ze toch laten boeken. Betalen kan pas als de rekening op de
lijst staat.

## Goedkeuren

Een voorstel is een lijst van hooguit 100 facturen. U vinkt uit wat u niet wilt en keurt de rest in één keer
goed. De app kijkt elke lijn dan opnieuw na. Is er sinds het voorstel iets veranderd, dan gebeurt er niets en
ziet u bij welke factuur.

- Na een boeking staat er een CSV-bestand klaar, met één lijn per btw-tarief. U leest het in uw boekhouding in.
- Na een betaling staat er een SEPA-bestand klaar (`pain.001.001.09`). U laadt het op bij uw bank en
  ondertekent het daar. Volmandaat betaalt zelf niets.
- Een factuur staat pas op betaald als de betaling op een rekeningafschrift staat.

Stuurde u een betaalbestand toch niet naar de bank, kies dan "intrekken". Daarna kunt u die facturen opnieuw
laten betalen. Een factuur die al in een betaalbestand zit, kan niet in een tweede.

## Goedkeuren op uw telefoon

U kunt één telefoon koppelen, een iPhone of een Android.

1. Kies "Telefoon koppelen" op uw computer en richt de camera van de telefoon op de code.
2. Druk op "Koppelen" op de pagina die opengaat. De telefoon maakt een toegangssleutel en toont zes cijfers.
3. Typ die cijfers op uw computer.

Een nieuw voorstel staat daarna ook op die pagina, met elke lijn erbij. U vinkt uit wat u niet wilt en keurt de
rest goed met uw vingerafdruk, uw gezicht of de code van de telefoon. Uw computer kijkt elke lijn opnieuw na,
net als bij de knop in het venster. Het bestand voor uw bank of boekhouding komt op de computer te staan.

- Het venster van Volmandaat moet openblijven. Is het dicht, dan wacht uw antwoord hooguit twaalf uur.
- Wilt u een melding op uw telefoon, installeer dan de gratis app ntfy. Op de pagina staat hoe dat gaat. In die
  melding staan geen namen of bedragen.
- De voorstellen gaan versleuteld langs de openbare dienst [ntfy.sh](https://ntfy.sh). Die ziet uw internetadres,
  wanneer er iets verstuurd wordt en hoeveel, maar niet wat erin staat. Koppelt u geen telefoon, dan wordt er
  niets verstuurd.
- Telefoon kwijt? Kies "Deze telefoon verwijderen" in het venster. Hij kan dan niets meer goedkeuren.
- Een telefoon kan zijn toegangssleutels kopiëren naar uw andere toestellen, bijvoorbeeld via iCloud. Die kunnen
  dan ook goedkeuren.

## Uitproberen bij uw bank

Wij hebben geen rekening bij uw bank, dus dit deel doet u zelf. Het kost u hooguit één cent.

**Het betaalbestand**

1. Kies "Proefbestand maken" en vul een andere rekening van dezelfde klant in. Het bestand heet
   `trial-<datum>-<uur>.xml` en bevat één betaling van 0,01 euro.
2. Laad het op in uw internetbankieren, op de plaats voor betaalbestanden (SEPA, `pain.001`). Kijk of u één betaling ziet,
   met de juiste naam, rekening en dag.
3. Klopt dat, dan aanvaardt uw bank onze bestanden. U kunt de betaling ondertekenen of wissen.
4. Weigert de bank het bestand, kopieer dan de tekst van de fout en
   [geef ze door](https://github.com/stijnmollemans/axl/issues). Vraag uw bank welke versie van `pain.001` ze
   aanvaardt. De onze is `pain.001.001.09`.

**Het rekeningafschrift**

1. Vraag uw bank of uw boekhoudpakket een afschrift in CODA (`.cod`) en sleep het in het klantdossier.
2. Onder "Ingelezen rekeningafschriften" ziet u het beginsaldo, het eindsaldo en het aantal bewegingen. Leg de pdf
   van hetzelfde afschrift ernaast.
3. Is alles gelijk, dan is het bestand goed gelezen. Is er een verschil, geef dan de reden door die er staat. Stuur ons
   nooit het bestand zelf, want er staan echte namen en rekeningen in.

## Claude koppelen

Kies "Claude op deze computer koppelen" en start de Claude-app opnieuw. Vraag bijvoorbeeld: "Kijk de nieuwe
facturen van klant 1 na en stel de boekingen voor." De app past het instellingenbestand van Claude aan en
bewaart het oude ernaast.

Claude kan facturen lezen, nakijken, en boekingen en betalingen voorstellen. Hij kan geen voorstel goedkeuren,
geen klant toevoegen en niets aan de leverancierslijst veranderen. Daar bestaat geen opdracht voor. U kunt
een dossier ook helemaal voor hem sluiten.

Wat Claude leest, gaat naar Anthropic. Kijk na of uw beroepsgeheim, de GDPR en uw afspraken met de klant dat
toelaten. Boeken en betalen voorbereiden kan ook zonder assistent: u vult dan zelf de grootboekrekening in.

Voor een ander programma dat MCP kent, toont `volmandaat office config` de instellingen.

## Waar alles staat

De dossiers staan in de map van de app, op Windows in `%LOCALAPPDATA%\Volmandaat\office`. Neem die map mee in
uw back-up. Een melding van een nieuw voorstel krijgt u zolang het venster openstaat.

## Wat nog niet kan

- Er is nog geen rechtstreekse koppeling met een boekhoudpakket. De CSV is een algemeen bestand en u stelt de
  kolommen in uw pakket in.
- Goedkeuren op de telefoon hebben we geprobeerd in een browser die een telefoon nabootst, met een kopie van de dienst ntfy
  op onze eigen computer. Op een echte telefoon is het nog niet geprobeerd. U kunt één telefoon tegelijk koppelen.
- Wie onze website beheert, beheert ook de pagina op uw telefoon. Kijk het bedrag dus nog eens na als u bij de bank
  ondertekent.
- We hebben CODA en het betaalbestand nog niet bij een echte bank geprobeerd. Het betaalbestand klopt met het
  officiële schema van ISO 20022. Begin met het proefbestand hierboven.
- Het betaalbestand is voor betalingen in euro binnen de SEPA-zone.
- Een programma dat in de map van het kantoor mag schrijven, kan ook een goedkeuring schrijven of een telefoon koppelen. Geef uw
  assistent dus geen toegang tot die map. De handtekening bij uw bank blijft de laatste controle.
- Er is nog geen veiligheidsaudit door een onafhankelijke partij.

Voor ontwikkelaars: `python/volmandaat/office.py`, `suppliers.py`, `sepa.py` en `phone.py`, en de
plannen van [het kantoor](intents/0018-own-office/spec.md) en [de telefoon](intents/0019-approve-on-the-phone/spec.md) (Engels).
