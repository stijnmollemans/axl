# Budgetten, tweede handtekeningen, intrekkingen en ontvangstbewijzen

English: [certainty.md](certainty.md). Specificatie: [SPEC §5.9 tot §5.12](../SPEC.md). Waarom we
deze vier kozen: [landschap-2026-12-20.md](landschap-2026-12-20.md). Nagekeken in
[audits/2026-12-20-certainty-audit.md](audits/2026-12-20-certainty-audit.md) en, voor chips, in
[audits/2026-12-20-c-guard-audit.md](audits/2026-12-20-c-guard-audit.md) (intern en met hulp van AI,
geen externe audits). Gebruik op eigen risico: [DISCLAIMER.md](../DISCLAIMER.md).

U geeft een agent een recht met uw handtekening, en met grenzen aan wat hij in één aanroep mag doen.
In het dagelijkse werk komen er nog vier vragen bij. Sinds Volmandaat 0.7 beantwoordt het toestel ze
zelf, ook als het met niets anders verbonden is.

| Vraag uit de praktijk | Antwoord | Waar het staat |
| --- | --- | --- |
| "Hoeveel in totaal?" | een **budget** | in het recht (`bud`), geteld door het toestel |
| "Wie moet hier nog mee akkoord gaan?" | een **goedkeuring** door een tweede persoon | regel in het recht (`apr`), handtekening bij de aanroep (`ext.apr`) |
| "De laptop is weg. Hoe stop ik hem?" | een **intrekking** | één ondertekend bericht, gestuurd naar `axl.revoke` |
| "Kunt u bewijzen dat u het gedaan hebt?" | een **ontvangstbewijs** | ondertekend door het toestel, gevraagd met `meta.rcpt` |

Dit alles zit in de Python-referentie (sinds 0.7) en in de C-kern voor kleine chips (sinds 0.8,
zie [Op een chip](#op-een-chip) hieronder).

## 1. Budget

```python
from volmandaat.token import issue

dag = issue(eigenaar, agent.public, "pay.send", ["call"], exp=vanavond, rsc=bank.public,
            lim={"amount": [0, 500]},                 # per betaling
            bud={"sum": {"amount": 5000}, "n": 40})   # alle betalingen samen, en hoeveel
```

- Het toestel telt, per recht, tot het recht verloopt. Bind het recht aan één toestel (`rsc`) als
  het budget overal moet gelden. Anders telt elk toestel voor zich.
- Het budget wordt niet groter als u het recht doorgeeft. Wat een helper met een doorgegeven recht
  uitgeeft, gaat van uw budget af. U kunt de helper een kleiner eigen budget geven.
- Een aanroep telt vanaf het moment dat de tool start, wat de afloop ook is. Een geweigerde
  aanroep, een proefrun en een herhaald antwoord (`meta.idem`) tellen niet.
- **Per dag, week of maand**: voeg `"per"` toe. `bud={"sum": {"amount": 500}, "per": 86400}` is 500 euro
  per dag in een recht dat een jaar kan lopen. `per` is een aantal seconden of `"month"` (een
  kalendermaand in UTC). Wat over is, gaat niet mee naar de volgende periode. De weigering zegt wanneer de
  aanroep weer past (`meta.again`). Een klok die teruggezet wordt, opent geen periode twee keer. Liep ze
  maanden voor, dan heeft het recht tot die datum nog één budget. Geef het toestel dus een klok die
  te vertrouwen is.
- Een dag begint bij `nbf`. Zet die op middernacht bij u. De opdrachtregel doet dat zelf. Zolang het
  zomeruur verschilt, begint die dag een uur vroeger of later.
- Gebruik gehele getallen waar het kan (centen, milliliter). Decimale bedragen worden exact
  opgeteld.
- Een aanroep die niet past, krijgt `over_budget`, en de tekst zegt wat er nog over is.

Opdrachtregel: `python -m volmandaat.bridge issue ... --max-calls 40 --max-sum amount=5000 --per day`.

## 2. Een tweede handtekening op één handeling (vier ogen)

```python
recht = issue(eigenaar, agent.public, "pay.send", ["call"], exp=vanavond, rsc=bank.public,
              apr={"k": verantwoordelijke.public, "free": {"amount": [0, 500]}})
```

Tot 500 betaalt de agent alleen. Daarboven antwoordt de bank `approval_required` en noemt ze de
ontbrekende handtekening en de hash van de aanroep. De app van de verantwoordelijke toont de aanroep
als een zin ([SPEC §15.6](../SPEC.md)), en de verantwoordelijke ondertekent die:

```python
from volmandaat.guard import approve

ok = approve(verantwoordelijke, "pay.send", args, aud=agent.public, rsc=bank.public, exp=nu + 300)
# de agent herhaalt dezelfde aanroep met  ext = {"apr": ["b64:" + b64e(ok)]}
```

- De handtekening geldt voor één exacte aanroep, met elk argument, van één agent op één toestel. Ze
  blijft enkele minuten geldig en werkt één keer. Met een ander rekeningnummer, een ander bedrag of
  een andere agent wordt ze geweigerd.
- De app van de goedkeurder moet de aanroep opbouwen uit wat ze de persoon getoond heeft. Ze
  mag nooit een hash ondertekenen die de agent aanlevert.
- Een proefrun (`meta.dry`) zegt vooraf welke handtekeningen een aanroep of een plan nodig heeft.
- Zonder `free` heeft elke aanroep de handtekening nodig. Meerdere rechten in een keten kunnen
  elk een goedkeurder noemen. Ze zijn dan allemaal nodig.
- Nog niet beschikbaar op een post-kwantumkanaal.

- Eén van meerdere mensen kan volstaan: `apr={"k": verantwoordelijke.public, "or": [collega.public]}`,
  hoogstens drie plaatsvervangers. Het logboek van het toestel noemt wie tekende. Wie het recht
  doorgeeft, kan er geen plaatsvervanger aan toevoegen.
- Of vraag er meer dan één: `apr={"k": anna.public, "or": [bram.public, chris.public], "n": 2}` is "twee
  van deze drie". Met `n` = 3 moet elk van hen vrijgeven, zoals bij sloten op een machine in onderhoud.
  Het toestel ziet sleutels, geen mensen: wie twee sleutels heeft, kan twee keer tekenen. De
  handtekeningen gaan samen mee in één aanroep, dus ze moeten op dat moment allemaal nog geldig zijn.

Een kant-en-klaar scherm voor wie moet tekenen, met ja, nee en "ja, maar anders":
[persoon.md](persoon.md).

Opdrachtregel: `issue ... --approver <sleutel> --deputy <sleutel> --signatures 2 --free amount=0:500`.

## 3. Een recht intrekken

```python
from volmandaat.guard import revoke, revoke_args

bericht = revoke(eigenaar, token)                   # 147 bytes, kan niet teruggedraaid worden
# om het even welke verbonden partij stuurt het:  call "axl.revoke" met revoke_args(bericht, [token])
```

- De intrekking kan getekend worden door wie het recht uitgaf, door wie een recht erboven uitgaf en
  door de houder zelf.
- Iedereen mag ze afleveren. Het toestel kan het bericht zelf nakijken, dus een gateway of de agent
  van een collega kan het naar een toestel brengen waar u zelf niet bij kunt.
- Elk recht dat van het ingetrokken recht is doorgegeven, stopt mee. Ook een bewaard antwoord en een
  recht dat bij zijn hash genoemd wordt. De houder krijgt het antwoord `revoked`.
- Om het recht opnieuw te geven, geeft u een nieuw uit. Maak na een diefstal ook een nieuwe sleutel.
- Een toestel dat niet verbonden is, kan een intrekking niet horen. Houd gevoelige rechten kort.
- Een klein toestel heeft plaats voor een beperkt aantal berichten onder één recht. Als die
  plaats op is, trekt het toestel in de plaats het recht erboven in en zegt het dat
  (`collapsed`). Niets wat ingetrokken was, komt opnieuw tot leven.

Opdrachtregel: `python -m volmandaat.bridge revoke --key eigenaar.key --token <token>` drukt het
bericht af.

## 4. Een ontvangstbewijs

Vraag het met `meta.rcpt = true`. Bij het resultaat zit dan `meta.rcpt`, 284 bytes die het toestel
ondertekend heeft. Daarin staat wie het vroeg, welke aanroep het was, wat het resultaat was en
wanneer.

```python
from volmandaat.guard import verify_receipt

verify_receipt(bewijs, openbare_sleutel_toestel, "return.file", args, resultaat)   # fout als het niet past
```

- Iedereen kan het controleren, zonder verbinding, met enkel de openbare sleutel van het toestel.
- Met `meta.idem` levert een herhaling na een verloren antwoord hetzelfde bewijs op, byte voor
  byte.
- Het noemt een regel van het logboek van het toestel. Een logboek dat later herschreven wordt,
  klopt er dus niet meer mee.
- Het dekt het hele resultaat. Vraag zonder `meta.pick` als u het resultaat zelf wilt bewijzen.
- Het is bewijsmateriaal, ondertekend met de sleutel van het toestel. Het is geen gekwalificeerde
  elektronische handtekening of tijdstempel volgens de eIDAS-verordening. De waarde ervan hangt af
  van het toepasselijke recht en van wie die sleutel beheert.

Opdrachtregel: `python -m volmandaat.bridge receipt-verify --device <sleutel> --receipt <bewijs>`.

## Een host draaien

```python
host = ToolHost(toestel, eigenaar.public, audit=AuditLog("audit.jsonl"), state="state/")
```

`state` is een map waarin het toestel ingetrokken rechten, verbruikte budgetten en gebruikte
goedkeuringen bewaart over herstarts heen (`expose-mcp --state MAP` op de opdrachtregel). Zonder die
map staan ze alleen in het geheugen en is het toestel ze na een herstart kwijt. Dat is goed genoeg
voor een test, en gevaarlijk bij geld, medicatie of machines. Gebruik één host per map. Een
wijziging die niet bewaard kan worden, wordt geweigerd, zodat het toestel nooit een aanroep uitvoert
die het niet kon tellen.

## Op een chip

Sinds Volmandaat 0.8 doet de C-kern hetzelfde op de chip zelf, zonder computer erachter
(`c/src/axl_guard.c`, voorbeeld `c/examples/nano_pump.c`, details in
[c/README.md](../c/README.md)). Een doseerpomp met enkele kilobytes geheugen telt zelf haar
milliliters, vraagt de tweede handtekening, volgt een intrekking en ondertekent haar eigen
ontvangstbewijs.

- **Kost.** Ongeveer 13 kB programmageheugen, 5 kB stack terwijl een aanroep wordt nagekeken,
  en 3,9 kB geheugen voor twee tabellen van 8 rijen en één ontvangstbewijs. Gemeten met de
  compiler en in een emulator, nog niet op een echte chip.
- **Uw programma bewaart de tabellen.** Het zijn gewone rijen die het naar flash schrijft. Is een
  tabel gewijzigd, schrijf ze dan weg voor u de motor start of antwoordt. Mislukt het schrijven,
  start dan niet en antwoord `unavailable`.
- **Een chip is strenger dan de Python-versie.** Hij aanvaardt ketens van hoogstens 4 rechten. Hij
  telt alleen gehele getallen, zoals milliliters of centen, en weigert een breuk. Hij telt hoogstens
  4 argumenten per recht op.
- **De klok mag niet teruglopen.** Bewaar de hoogste tijd die u gezien hebt. Liep een
  klok voor en ging daardoor een intrekking verloren, dan weigert het toestel rechten waarvan het
  niet zeker is tot die tijd voorbij is. Na een herstart weet het dat niet meer. Een budget per
  periode dat op dat moment gebruikt werd, blijft in die latere periode staan.
- **Er is weinig plaats.** Met 8 rijen trekt de vierde intrekking onder één recht dat recht
  zelf in, en het antwoord zegt dat. Geef rechten die snel eindigen, of maak de tabellen groter.
- In een bericht van 512 bytes past één recht met een budget. Een keten van twee past er niet in.

## Getest

Elke build van de C-kern doet 80 opgenomen stappen uit de Python-referentie over. Willekeurige
aanroepen gaan door beide en moeten hetzelfde antwoord krijgen. Een fuzzer stuurt ook willekeurige
invoer naar de code van de chip en houdt zelf een boekhouding bij om te vergelijken.

Zes scenario's draaien bij elke wijziging in de tests ([scenarios.md](scenarios.md), 18 tot 21, 37 en
38): betalingen met vier ogen en een dagbudget, een gestolen laptop, het bewijs van een indiening,
een doseerpomp die milliliters telt, een jaar bestellingen met een budget per dag, en twee van drie
vennoten die tekenen. De achterliggende systemen zijn nagebootst in het
geheugen. De rechten, handtekeningen, tellingen en logboeken zijn de echte.
