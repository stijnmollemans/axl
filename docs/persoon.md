# Antwoorden op wat een assistent vraagt

English: [person.md](person.md). Français : [personne.md](personne.md). Specificatie:
[SPEC §7.2](../SPEC.md). Waarom: [intent 0008](intents/0008-the-person-decides/intent.md).
Experimenteel in 1.0: dit kan nog veranderen. De audits zijn intern en met AI gemaakt. Gebruik op eigen risico:
[DISCLAIMER.md](../DISCLAIMER.md).

Een assistent mag veel zelf doen. Voor de rest moet hij het u vragen, en het toestel wacht op uw
handtekening. De vraag komt binnen op een pagina op uw eigen computer.

```sh
pip install "https://github.com/stijnmollemans/axl/archive/refs/heads/main.zip#subdirectory=python"
python -m volmandaat person demo --lang nl
```

Open het adres dat verschijnt. Een assistent wil een korting zetten en een betaling doen. De bank en
het winkelrek zijn nagebootst. De sleutels, het kanaal en uw handtekening zijn echt.

![Een vraag op het beslisscherm](img/person-nl.png)

## Wat u kunt antwoorden

| U zegt | Wat er gebeurt |
| --- | --- |
| **Ja** | U ondertekent precies deze actie, tien minuten geldig en voor één keer |
| **Ja, met mijn wijziging** | U typt 25 in plaats van 40. Het toestel doet 25 en de assistent krijgt dat te horen |
| **Nee**, met een reden als u wilt | Er gebeurt niets. Ook de nee is ondertekend |
| Niets | Er gebeurt niets. De vraag vervalt |

## Wat het scherm voor u doet

- **U ziet de actie zelf**, met elke waarde. De reden van de assistent staat apart, met de
  vermelding dat ze niet gecontroleerd is.
- **Wat nieuw is, valt op**: een naam die u nooit goedkeurde, een bedrag dat hoger is dan ooit, tekst
  met verborgen tekens of met letters uit een ander alfabet.
- **Een nieuw rekeningnummer vergelijkt u zelf.** De laatste vier tekens zijn verborgen. U typt ze
  over uit uw eigen dossier of contract, en nooit uit het bericht. In het scenario valt de vervalste
  factuur daar door de mand.
- **U bepaalt het aantal vragen.** Na bijvoorbeeld 40 vragen stopt het recht om te vragen. Een
  assistent kan het niet doorgeven aan een andere.
- **Stop** weigert elke vraag van een assistent, houdt een ja tegen dat hij nog niet had opgehaald,
  en trekt de rechten in die u hem gaf, op de toestellen zelf.
- **Eén klik beantwoordt één vraag.** Sluit een vraag en schuift de volgende op, dan wachten haar
  knoppen een seconde.
- **Een overzicht van de dag**: wat er gevraagd werd, wat u antwoordde en hoe snel uw ja kwam.

## Uw eigen scherm

1. Maak een sleutel: `python -m volmandaat.bridge keygen ik.key`. De `ed25519_pub` daarvan is de beslisser.
2. Geef de assistent een recht waarvoor u moet tekenen:
   `python -m volmandaat.bridge issue --owner ik.key --holder <assistent> --rsc <toestel> --target bank.pay --approver <u> --free eur=0:500`.
   Een collega die mag tekenen als u er niet bent: `--deputy <sleutel>`, hoogstens drie. Moeten er twee
   tekenen: `--signatures 2`. De software van de assistent vraagt het dan om de beurt en stopt bij de eerste nee.
3. Schrijf `person.json`:

```json
{"key": "ik.key", "listen": "127.0.0.1:7420", "lang": "nl",
 "assistants": {"Claude": "<sleutel>"},
 "devices": {"Bank": {"key": "<sleutel>", "address": "bank.local:7400"}},
 "rights": [{"assistant": "Claude", "device": "Bank", "token": "bank.tok"}],
 "phrases": {"bank.pay": "Betaal {eur} euro aan {to_name}, rekening {iban}"}}
```

4. Laat hem vragen: `python -m volmandaat person allow --config person.json --assistant Claude --questions 40 --days 7`
   geeft twee rechten, één om te vragen en één om de antwoorden op te halen.
5. Start: `python -m volmandaat person run --config person.json`.

**Met Claude of een ander MCP-programma** stelt de brug de vraag. Voeg uw scherm toe en noem het:
`python -m volmandaat.bridge serve-mcp ... --peer ik=127.0.0.1:7420@<u> --token ik=vraag.tok --token ik=antwoord.tok --person ik`.
Claude doet één gewone oproep. Hij hoort de uitkomst en krijgt nooit een handtekening in handen.
Hebt u langer dan 50 seconden nodig, dan hoort hij dat de vraag wacht. Doet hij dezelfde oproep
later opnieuw, dan gaat die gewoon verder.

In Python doet `volmandaat.person.signed_call` hetzelfde voor uw eigen agent.

## Wat het niet doet

- **Het beschermt geen computer die iemand anders in handen heeft.** Wie `ik.key` kan lezen, kan
  tekenen. Zet het scherm op een computer of een account waar de assistent niet bij kan.
- Het ziet niet waar u het nummer opzocht. Neemt u het over uit dezelfde valse mail, dan klopt het.
  Een assistent kan ook een hint zetten in een waarde die u wel ziet ("eindigt op 67, dan 69").
- Een nee van u bindt uw plaatsvervanger niet. Beide antwoorden staan in de logboeken.
- Eén vraag is één actie. Er is nog geen app voor de telefoon en geen melding buiten de pagina.
- Het logboek op uw computer bevat wat u goedkeurde, met namen en bedragen. Bewaar het even
  zorgvuldig als uw andere papieren.
- Het is met scripts getest, nog niet met mensen op het werk.
