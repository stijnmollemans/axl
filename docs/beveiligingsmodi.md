# Klassiek, hybride of post-quantum: welke kies ik?

*Ook in het [English](security-modes.md) en [français](modes-de-securite.md). Specificatie:
[SPEC §5.5 en §5.6](../SPEC.md#55-security-modes-classic-hybrid-post-quantum).*

AXL versleutelt elke verbinding. Sinds versie 0.5 kiest u zelf **hoe**, uit drie modi. AXL kiest
niet in uw plaats, en twee toestellen spreken de modus nooit onderling af: u stelt hem aan beide
kanten in. Dat is bewust zo. Als toestellen de modus over de lijn konden afspreken, kon een
aanvaller die ertussen zit hen de zwakste aanpraten.

## De vraag in één minuut

De versleuteling van vandaag (X25519) is veilig tegen de computers van vandaag. Een grote
kwantumcomputer, als die er komt, kan ze breken. Niemand weet wanneer. Wat wel vaststaat: een
aanvaller kan **uw verkeer vandaag opnemen en later ontcijferen**. De vraag is dus niet "bestaat er
nu een kwantumcomputer?" maar "hoe lang moet wat ik verstuur geheim blijven?".

- Een commando voor een lamp is morgen niets meer waard. Klassiek volstaat.
- Facturen, lonen, contracten en medische of persoonsgegevens moeten vaak jaren vertrouwelijk
  blijven (in België bewaart u boekhoudstukken en btw-facturen 10 jaar). Kies hybride of
  post-quantum.

## De drie modi

| | Klassiek | Hybride | Post-quantum |
| --- | --- | --- | --- |
| In één zin | De beproefde versleuteling van vandaag. | De versleuteling van vandaag **en** de nieuwe, samen. | Alleen de nieuwe, kwantumbestendige algoritmen. |
| Sleuteluitwisseling | X25519 | X25519 + ML-KEM-768 | ML-KEM-1024 |
| Opgenomen verkeer blijft geheim als | X25519 standhoudt | X25519 **of** ML-KEM standhoudt | ML-KEM standhoudt |
| Veilig tegen "nu opnemen, later ontcijferen" | Nee | Ja | Ja |
| Toestelsleutels in de handshake | X25519 | X25519 | ML-KEM-1024 |
| Handtekeningen op identiteit en rechten | Ed25519 | Ed25519, ML-DSA-87 optioneel | Ed25519 + ML-DSA-87, beide verplicht |
| Identiteit en rechten bestand tegen een kwantumcomputer | Nee | Alleen als u ML-DSA-87 inschakelt | Ja |
| Kost om een kanaal te openen | 468 bytes | 2.756 bytes | 24.264 bytes |
| Rekentijd van de handshake (beide kanten, laptop) | 0,5 ms | 0,8 ms | 1,2 ms |
| Eén recht (capability-token) | 195 bytes | 195 bytes | 7.466 bytes |
| Berichten na de handshake | zelfde grootte en snelheid | zelfde | zelfde |
| Draait op de kleinste chips (Nano, 38 kB) | Ja | Nee | Nee |
| Werkt over LoRa, geluid, losse UDP-pakketten | Ja | Alleen na een handshake over een stream-verbinding | Alleen na een handshake over een stream-verbinding |

De cijfers zijn gemeten met de Python-referentie (`bench/results.json`, sleutel `security`). U kan
ze op uw eigen machine meten: `python -m axl.security --lang nl`.

## Hoe weegt u af

**Kies hybride als** uw gegevens jaren geheim moeten blijven en geen regel u iets anders oplegt.
Dit is de veilige middenweg. ML-KEM is in 2024 gestandaardiseerd en dus jong; X25519 heeft twintig
jaar aanvallen doorstaan maar bezwijkt voor een kwantumcomputer. Bij hybride moeten ze **allebei**
falen voor iemand uw verkeer kan lezen. Het is wat de Europese richtlijnen vragen (het Duitse BSI
en het Franse ANSSI raden de combinatie aan, en de afgesproken mechanismen van de EU zeggen dat
ML-KEM niet op zichzelf gebruikt hoort te worden: "should not be used in a standalone way"), en wat webbrowsers en Signal al doen. Het kost
ongeveer 2,3 kB en een kwart milliseconde, één keer per verbinding.

**Kies post-quantum als** één van deze punten geldt:

- Uw klant of toezichthouder vraagt post-quantumalgoritmen zonder klassiek deel. De Amerikaanse
  regels voor nationale veiligheidssystemen (CNSA 2.0) en het Australische overheidshandboek (ISM)
  vragen ML-KEM-1024 en ML-DSA-87 en willen geen hybride.
- U wil dat ook de toestelsleutels, de identiteiten en de rechten bestand zijn tegen een
  kwantumcomputer, niet alleen het opgenomen verkeer. In deze modus kan niets vervalst worden met
  alleen een elliptische-curvesleutel.
- U wil helemaal niet van elliptische curven afhangen.

Weet wat u opgeeft: de geheimhouding van het kanaal steunt dan op ML-KEM alleen. Wordt er een fout
in ML-KEM gevonden, dan is er geen tweede slot. U betaalt ook meer: ongeveer 24 kB om een kanaal te
openen en 7,5 kB per recht, omdat post-quantumsleutels en -handtekeningen groot zijn.

**Blijf klassiek als** het toestel een Nano-chip is, of als de verbinding alleen kleine pakketten
draagt (LoRa, geluid, één UDP-datagram). De grotere handshakes passen daar niet. Verwerkt zo'n
toestel gegevens die jaren geheim moeten blijven, zet er dan een gateway voor en gebruik vanaf de
gateway hybride of post-quantum.

Er is ook een tussenweg: **hybride met ML-DSA-87 ingeschakeld** (`require_pq=True`). Dan moeten voor
de sleuteluitwisseling zowel X25519 als ML-KEM falen, en voor identiteiten en rechten zowel Ed25519
als ML-DSA. Alleen de toestelsleutels in de handshake blijven klassiek.

## Wat de overheden zeggen (december 2026)

| Wie | Standpunt |
| --- | --- |
| EU, gecoördineerd stappenplan (juni 2025) | Lidstaten starten de overgang tegen eind 2026; toepassingen met hoog risico beschermd tegen eind 2030. Hybride is de aanvaarde weg daarheen. |
| Duitsland, BSI TR-02102-1 | Raadt hybride aan (ML-KEM samen met een klassiek algoritme). |
| Frankrijk, ANSSI | Hybride sterk aanbevolen. |
| Afgesproken cryptografische mechanismen van de EU (ECCG) | ML-KEM en ML-DSA niet op zichzelf gebruiken ("should not be used in a standalone way"). |
| Verenigd Koninkrijk, NCSC | Hybride als tussenstap naar alleen post-quantum. |
| Verenigde Staten, NSA CNSA 2.0 | Alleen post-quantum, ML-KEM-1024 en ML-DSA-87; hybride niet vereist. |
| Australië, ASD ISM | Verwacht alleen post-quantum; verkiest ML-KEM-1024. |
| België | Het CCB vraagt organisaties zich nu voor te bereiden (inventaris, crypto-wendbaarheid) en volgt de EU-mijlpalen; het BIPT legde een stappenplan vast voor telecomoperatoren (meest kritieke systemen tegen 2030). Geen van beide schrijft hybride of alleen post-quantum voor. |

Standpunten veranderen. Kijk na welke regels voor u gelden voor u beslist; deze tabel is een
samenvatting en geen juridisch advies.

## Hoe schakelt u het in

Beide kanten krijgen dezelfde instelling.

```python
from axl.link import connect, serve
from axl.noise import KeyPair, KemKeyPair
from axl.token import Signer, PQSigner

# hybride: dezelfde sleutels als voorheen, één woord erbij
serve("0.0.0.0", 7400, signer, KeyPair(), handler, security="hybrid")
conn = connect(host, 7400, signer, KeyPair(), security="hybrid", expect_peer=server_key)

# post-quantum: ML-KEM-toestelsleutel en ML-DSA-identiteit naast de Ed25519-identiteit
serve("0.0.0.0", 7400, signer, KemKeyPair(), handler, security="pq", pq_signer=PQSigner())
conn = connect(host, 7400, signer, KemKeyPair(), security="pq", pq_signer=PQSigner(),
               expect_peer_pq=server_pq_id)
```

Met de bridge:

```sh
python -m axl.bridge keygen gateway.json            # maakt ook de post-quantumsleutels; toont pq_id
python -m axl.bridge expose-mcp --key gateway.json --owner-pub <sleutel> --security hybrid -- <mcp-server>
python -m axl.bridge expose-mcp --key gateway.json --owner-pub <sleutel> --owner-pq <pq_id> --security pq -- <mcp-server>
python -m axl.bridge issue --owner owner.json --holder <sleutel> --holder-pq <pq_id> --target "ledger.*"
python -m axl.bridge serve-mcp --key agent.json --security pq --peer boeken=host:7400@<sleutel>+<pq_id>
```

Vraag advies voor uw geval (het is advies; er wordt niets gewijzigd):

```sh
python -m axl.security --lang nl --keep-years 10 --rules eu   # -> hybride
python -m axl.security --lang nl --rules pure                 # -> post-quantum
python -m axl.security --lang nl --nano                       # -> klassiek, met een gateway
```

U hebt `cryptography` 48 of nieuwer nodig (`pip install "axl-proto[pq]"`).

## Wat is getest

- De vier post-quantumpatronen (`pqNN`, `pqXX`, `pqIK`, `pqKK`) worden byte per byte gecontroleerd
  tegen een onafhankelijke implementatie, de Rust-bibliotheek `clatter`, in beide rollen, bij elke
  wijziging.
- 72 tests dekken de drie modi: modi mengen geeft nooit een kanaal, beschadigde of afgekapte
  handshakeberichten falen, een recht dat alleen met een gestolen Ed25519-sleutel is vervalst wordt
  geweigerd, een weggehaalde post-quantumhandtekening wordt geweigerd.
- Scenario 13 in [scenarios.md](scenarios.md) archiveert hetzelfde document in de drie modi.
- Een interne, AI-ondersteunde audit van deze code: [audits/2026-12-19-post-quantum-audit.md](audits/2026-12-19-post-quantum-audit.md).
  Dat is geen onafhankelijke externe audit.

## Wat er nog niet is

- De C-kern spreekt alleen klassiek; hybride en post-quantum vragen voorlopig de Python-referentie.
- Eenrichtingsberichten (sensormetingen) hebben geen post-quantumvorm.
- Niemand buiten het project heeft dit ontwerp nagekeken. De algoritmen zijn NIST-standaarden
  (FIPS 203 en 204) en de handshake volgt gepubliceerd werk (Noise HFS, PQNoise), maar het gebruik
  ervan in AXL is nieuw. Gebruik op eigen risico; zie de [disclaimer](../DISCLAIMER.md).

Bronnen: zie de [Engelse versie](security-modes.md#sources).

---
AXL is bedacht door Stijn Mollemans. CC BY 4.0.
