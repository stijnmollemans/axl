# Zekerheid rond één handeling: budget, tweede handtekening, intrekken, ontvangstbewijs

English: [certainty.md](certainty.md). Specificatie: [SPEC §5.9 tot §5.12](../SPEC.md).
Waarom deze vier: [landschap-2026-12-20.md](landschap-2026-12-20.md). Nagekeken in
[audits/2026-12-20-certainty-audit.md](audits/2026-12-20-certainty-audit.md) (intern, door AI
ondersteund, geen externe audit). Gebruik op eigen risico: [DISCLAIMER.md](../DISCLAIMER.md).

Een ondertekend recht met grenzen zegt wat een agent in één aanroep mag doen. De dagelijkse
praktijk stelt nog vier vragen. Sinds AXL 0.7 beantwoordt het toestel ze zelf, ook zonder
verbinding met iets anders.

| Vraag uit de praktijk | Antwoord | Waar het staat |
| --- | --- | --- |
| "Hoeveel in totaal?" | een **budget** | in het recht (`bud`), geteld door het toestel |
| "Wie moet hier nog mee akkoord gaan?" | een **goedkeuring** door een tweede persoon | regel in het recht (`apr`), handtekening bij de aanroep (`ext.apr`) |
| "De laptop is weg. Hoe stop ik hem?" | een **intrekking** | één ondertekend bericht, gestuurd naar `axl.revoke` |
| "Kun je bewijzen dat je het gedaan hebt?" | een **ontvangstbewijs** | ondertekend door het toestel, gevraagd met `meta.rcpt` |

Dit alles zit in de Python-referentie. De C-kern voor kleine chips heeft het nog niet: een chip
weigert een recht met een budget of een goedkeuringsregel, zodat er niets door glipt.

## 1. Budget

```python
from axl.token import issue

dag = issue(eigenaar, agent.public, "pay.send", ["call"], exp=vanavond, rsc=bank.public,
            lim={"amount": [0, 500]},                 # per betaling
            bud={"sum": {"amount": 5000}, "n": 40})   # alle betalingen samen, en hoeveel
```

- Het toestel telt, per recht, tot het recht verloopt. Bind het recht aan één toestel (`rsc`)
  als het budget overal moet gelden; anders telt elk toestel voor zich.
- Het recht doorgeven vermenigvuldigt het budget niet: wat een helper met een doorgegeven
  recht uitgeeft, telt mee op het uwe. U kunt de helper een kleiner eigen budget geven.
- Een aanroep telt vanaf het moment dat de tool start, wat de afloop ook is. Een geweigerde
  aanroep, een proefrun en een herhaald antwoord (`meta.idem`) tellen niet.
- Een budget per dag is een recht per dag. Geef elke ochtend een nieuw uit.
- Gebruik gehele getallen waar het kan (centen, milliliter). Decimale bedragen worden exact
  opgeteld.
- Een aanroep die niet past, krijgt `over_budget`, en de tekst zegt wat er nog over is.

Opdrachtregel: `python -m axl.bridge issue ... --max-calls 40 --max-sum amount=5000`.

## 2. Een tweede handtekening op één handeling (vier ogen)

```python
recht = issue(eigenaar, agent.public, "pay.send", ["call"], exp=vanavond, rsc=bank.public,
              apr={"k": verantwoordelijke.public, "free": {"amount": [0, 500]}})
```

Tot 500 betaalt de agent alleen. Daarboven antwoordt de bank `approval_required` en noemt ze de
ontbrekende handtekening en de hash van de aanroep. De app van de verantwoordelijke toont de
aanroep als een zin ([SPEC §15.6](../SPEC.md)) en ondertekent die:

```python
from axl.guard import approve

ok = approve(verantwoordelijke, "pay.send", args, aud=agent.public, rsc=bank.public, exp=nu + 300)
# de agent herhaalt dezelfde aanroep met  ext = {"apr": ["b64:" + b64e(ok)]}
```

- De handtekening geldt voor één exacte aanroep (de tool en elk argument), één agent, één
  toestel, enkele minuten, en ze werkt één keer. Een ander rekeningnummer, een ander bedrag,
  een andere agent: geweigerd.
- De app van de goedkeurder moet de aanroep opbouwen uit wat ze de persoon getoond heeft. Ze
  mag nooit een hash ondertekenen die de agent aanlevert.
- Een proefrun (`meta.dry`) zegt vooraf welke handtekeningen een aanroep of een plan nodig heeft.
- Zonder `free` heeft elke aanroep de handtekening nodig. Meerdere rechten in een keten kunnen
  elk een goedkeurder noemen; ze zijn dan allemaal nodig.
- Nog niet beschikbaar op een post-kwantumkanaal.

Opdrachtregel: `issue ... --approver <sleutel> --free amount=0:500`.

## 3. Een recht intrekken

```python
from axl.guard import revoke, revoke_args

bericht = revoke(eigenaar, token)                   # 147 bytes, kan niet teruggedraaid worden
# om het even welke verbonden partij stuurt het:  call "axl.revoke" met revoke_args(bericht, [token])
```

- Wie mag tekenen: wie het recht uitgaf, wie een recht erboven uitgaf, en de houder zelf.
- Wie mag afleveren: iedereen. Het bericht en de keten bewijzen zichzelf, dus een gateway of
  de agent van een collega kan het naar een toestel brengen waar u zelf niet bij kunt.
- Alles wat van het ingetrokken recht doorgegeven was, stopt mee. Ook een bewaard antwoord en
  een recht dat bij zijn hash genoemd wordt. De houder krijgt het antwoord `revoked`.
- Om het recht opnieuw te geven, geeft u een nieuw uit. Bij een gestolen toestel: nieuwe
  sleutel, nieuw recht.
- Een toestel dat niet verbonden is, kan een intrekking niet horen. Houd gevoelige rechten kort.
- Een klein toestel heeft plaats voor een beperkt aantal berichten onder één recht. Als die
  plaats op is, trekt het toestel in de plaats het recht erboven in en zegt het dat
  (`collapsed`). Niets wat ingetrokken was, komt opnieuw tot leven.

Opdrachtregel: `python -m axl.bridge revoke --key eigenaar.key --token <token>` drukt het
bericht af.

## 4. Een ontvangstbewijs

Vraag het met `meta.rcpt = true`. Het resultaat draagt `meta.rcpt`, 284 bytes ondertekend door
het toestel: wie het vroeg, welke aanroep, welk resultaat, wanneer.

```python
from axl.guard import verify_receipt

verify_receipt(bewijs, openbare_sleutel_toestel, "return.file", args, resultaat)   # fout als het niet past
```

- Iedereen kan het controleren, zonder verbinding, met enkel de openbare sleutel van het toestel.
- Met `meta.idem` levert een herhaling na een verloren antwoord hetzelfde bewijs op, byte voor
  byte.
- Het noemt een regel van het logboek van het toestel. Een logboek dat later herschreven wordt,
  klopt er dus niet meer mee.
- Het dekt het hele resultaat. Vraag zonder `meta.pick` als u het resultaat zelf wilt bewijzen.
- Het is bewijsmateriaal, ondertekend met de sleutel van het toestel. Het is geen
  gekwalificeerde elektronische handtekening of tijdstempel volgens de eIDAS-verordening; de
  waarde ervan hangt af van het toepasselijke recht en van wie die sleutel beheert.

Opdrachtregel: `python -m axl.bridge receipt-verify --device <sleutel> --receipt <bewijs>`.

## Een host draaien

```python
host = ToolHost(toestel, eigenaar.public, audit=AuditLog("audit.jsonl"), state="state/")
```

`state` is een map waarin het toestel ingetrokken rechten, verbruikte budgetten en gebruikte
goedkeuringen bewaart over herstarts heen (`expose-mcp --state MAP` op de opdrachtregel). Zonder
die map leven ze in het geheugen, wat goed is voor een test en fout voor geld, medicatie of
machines. Gebruik één host per map. Een wijziging die niet bewaard kan worden, wordt geweigerd:
het toestel voert nooit een aanroep uit die het niet kon tellen.

## Getest

Vier scenario's draaien bij elke wijziging in de tests ([scenarios.md](scenarios.md), 18 tot 21):
betalingen met vier ogen en een dagbudget, een gestolen laptop, het bewijs van een indiening,
en een doseerpomp die milliliters telt. De achterliggende systemen zijn nagebootst in het
geheugen; de rechten, handtekeningen, tellingen en logboeken zijn de echte.
