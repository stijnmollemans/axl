# Klassiek, hybride of post-quantum: welke kies ik?

*Ook in het [English](security-modes.md) en [français](modes-de-securite.md). Specificatie:
[SPEC §5.5 en §5.6](../SPEC.md#55-security-modes-classic-hybrid-post-quantum).*

Volmandaat versleutelt elke verbinding. Sinds versie 0.5 kiest u zelf **hoe**, uit drie modi. Sinds versie
0.6 kan de klassieke modus een vooraf gedeelde sleutel krijgen, draait de hybride modus ook in de
C-kern voor chips, en wordt een kanaal dat één keer geopend is in elke modus heropend in 128 bytes. Volmandaat kiest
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
| Kost om het later te heropenen (met een ticket, zie verder) | 128 bytes | 128 bytes | 128 bytes |
| Rekentijd van de handshake (beide kanten, laptop) | 0,5 ms | 0,8 ms | 1,2 ms |
| Eén recht (capability-token) | 195 bytes | 195 bytes | 7.466 bytes |
| Berichten na de handshake | zelfde grootte en snelheid | zelfde | zelfde |
| Draait op de kleinste chips (Nano, 40 kB) | Ja | Nee | Nee |
| In de C-kern voor chips | Ja | Ja, op chips met ongeveer 20 kB vrij geheugen | Nog niet |
| Extra vooraf gedeelde sleutel voor chips die niet meer kunnen | Ja | Niet nodig | Niet nodig |
| Werkt over LoRa, geluid, losse UDP-pakketten | Ja | Alleen na een handshake over een stream-verbinding | Alleen na een handshake over een stream-verbinding |

De cijfers zijn gemeten met de Python-referentie (`bench/results.json`, sleutel `security`). U kan
ze op uw eigen machine meten: `python -m volmandaat.security --lang nl`.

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
toestel gegevens die jaren geheim moeten blijven, geef het dan een vooraf gedeelde sleutel of zet er
een gateway voor en gebruik vanaf de gateway hybride of post-quantum. Het deel hieronder toont hoe.

Er is ook een tussenweg: **hybride met ML-DSA-87 ingeschakeld** (`require_pq=True`). Dan moeten voor
de sleuteluitwisseling zowel X25519 als ML-KEM falen, en voor identiteiten en rechten zowel Ed25519
als ML-DSA. Alleen de toestelsleutels in de handshake blijven klassiek.

## Kleine, oudere of andere toestellen: klassiek blijft

Niet elk toestel kan meer aan. Een sensorchip met 8 kB geheugen, een sturing uit 2010, een toestel
waarvan u de software niet kan aanpassen, een radioverbinding die 50 bytes per keer draagt: ze
blijven werken in klassiek. Dat verandert niet. Klassiek is de standaard, de C-kern bouwt zonder de
grotere handshakes (`make HYBRID=0`) en geen enkele andere modus schakelt het uit.

Drie manieren om zo'n toestel meer bescherming te geven zonder er meer van te vragen dan het kan:

1. **Een vooraf gedeelde sleutel.** Beide kanten bewaren een geheime sleutel van 32 bytes, één keer
   geplaatst bij het koppelen, en mengen die in de klassieke handshake. Wie het verkeer opneemt en
   later X25519 breekt met een kwantumcomputer, mist die sleutel nog altijd. Het kost geen extra
   bytes (16 in twee van de zes vormen), ongeveer 0,6 kB programma en geen extra geheugen. De prijs
   zit in het beheer: de sleutel moet willekeurig zijn, veilig geplaatst worden en bewaard worden
   als een privésleutel. In twee van de vormen beschermt hij de inhoud, maar niet de namen van wie
   er praat (SPEC §5.5.3 zegt wat gedekt is).
2. **Hybride op de chip zelf**, als er plaats is. De C-kern spreekt nu ook hybride: ongeveer 9 kB
   meer programma en ongeveer 20 kB vrij geheugen tijdens de handshake (gemeten voor een
   Cortex-M4). Een ESP32 of een Raspberry Pi Pico heeft dat; een chip met 8 kB geheugen niet.
3. **Een gateway met twee deuren.** De gateway spreekt hybride of post-quantum met agenten en
   servers en heeft een aparte klassieke deur voor de toestellen die niet meer kunnen. U noemt de
   functies die langs de klassieke deur bereikbaar zijn; zolang u dat niet doet, is er niets
   bereikbaar. Een aanvaller kan een hybride klant niet langs de klassieke deur duwen: elke kant is
   op zijn modus ingesteld en de twee handshakes passen niet op elkaar.

## De grote handshake één keer betalen: een kanaal heropenen

Het eerste contact in hybride of post-quantum is groot omdat de sleutels en handtekeningen groot
zijn. Hun grootte ligt vast in de standaarden, dus dat kan niet krimpen. Wat wel kan: na één
volledige handshake bewaren beide kanten een **ticket**, en de volgende verbinding wordt daarmee
heropend in 128 bytes, in elke modus.

| | Klassiek | Hybride | Post-quantum |
| --- | --- | --- | --- |
| Eerste contact | 468 bytes | 2.756 bytes | 24.264 bytes |
| Elk later contact zolang het ticket geldt | 128 bytes | 128 bytes | 128 bytes |
| Besparing daarop | 73% | 95% | 99,5% |

Wat u moet weten voor u het inschakelt:

- Een ticket werkt één keer; elk heropend kanaal geeft het volgende. Het staat alleen in het
  geheugen en vervalt 12 uur na de volledige handshake (instelbaar, tot 7 dagen). Daarna loopt de
  volledige handshake opnieuw.
- Een heropend kanaal krijgt verse sleutels, maar geen verse ML-KEM-uitwisseling. De bescherming
  tegen een kwantumcomputer komt van het ticket, dat afstamt van de eerste handshake. Dat is de
  ruil: veel minder bytes, in ruil voor vertrouwen in het geheugen van beide kanten zolang het
  ticket geldt.
- Klopt er iets niet aan een ticket (onbekend, gebruikt, vervallen, andere instellingen), dan loopt
  de volledige handshake. Heropenen maakt een verbinding goedkoper, nooit zwakker.
- Rechten worden bij elke oproep gecontroleerd, precies zoals voordien.
- Het staat uit tot u het inschakelt, aan beide kanten.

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
from volmandaat.link import connect, serve
from volmandaat.noise import KeyPair, KemKeyPair
from volmandaat.token import Signer, PQSigner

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
python -m volmandaat.bridge keygen gateway.json            # maakt ook de post-quantumsleutels; toont pq_id
python -m volmandaat.bridge expose-mcp --key gateway.json --owner-pub <sleutel> --security hybrid -- <mcp-server>
python -m volmandaat.bridge expose-mcp --key gateway.json --owner-pub <sleutel> --owner-pq <pq_id> --security pq -- <mcp-server>
python -m volmandaat.bridge issue --owner owner.json --holder <sleutel> --holder-pq <pq_id> --target "ledger.*"
python -m volmandaat.bridge serve-mcp --key agent.json --security pq --peer boeken=host:7400@<sleutel>+<pq_id>
```

Een kanaal heropenen (beide kanten):

```python
from volmandaat.link import Tickets
serve("0.0.0.0", 7400, signer, KeyPair(), handler, security="hybrid", tickets=Tickets())
store, device = Tickets(), KeyPair()   # bewaar beide zolang het programma loopt
conn = connect(host, 7400, signer, device, security="hybrid", expect_peer=server_key, tickets=store)
conn.resumed                           # eerst False, daarna True
```

```sh
python -m volmandaat.bridge expose-mcp --key gateway.json --owner-pub <key> --security hybrid --resume -- <mcp server>
python -m volmandaat.bridge serve-mcp --key agent.json --security hybrid --resume --peer books=host:7400@<key>
```

Een vooraf gedeelde sleutel voor een toestel dat klassiek blijft:

```sh
python -m volmandaat.bridge keygen-psk shared.key          # hetzelfde bestand aan beide kanten, geheim te houden
python -m volmandaat.bridge expose-mcp --key device.json --owner-pub <key> --psk shared.key -- <mcp server>
python -m volmandaat.bridge serve-mcp --key agent.json --psk shared.key --peer meter=host:7400@<key>
```

Een klassieke deur naast post-quantum (of hybride), voor de toestellen die niet meer kunnen:

```sh
python -m volmandaat.bridge expose-mcp --key gateway.json --owner-pub <key> --owner-pq <pq_id> --security pq \
    --classic-listen 0.0.0.0:7401 --classic-allow "meter.*" --classic-psk shared.key -- <mcp server>
```

In C: `axl_hs_set_psk` (of `axl_hs_set_psk_fn` om de sleutel per oproeper te kiezen), de patronen
`AXL_NOISE_*HFS` voor hybride, en `axl_hs_ticket` met `AXL_NOISE_NNPSK2` om te heropenen
([c/README.md](../c/README.md)).

Vraag advies voor uw geval (het is advies; er wordt niets gewijzigd):

```sh
python -m volmandaat.security --lang nl --keep-years 10 --rules eu   # -> hybride
python -m volmandaat.security --lang nl --rules pure                 # -> post-quantum
python -m volmandaat.security --lang nl --nano                       # -> klassiek, met een gateway
```

U hebt `cryptography` 48 of nieuwer nodig (`pip install "volmandaat[pq]"`).

## Wat is getest

- De vier post-quantumpatronen (`pqNN`, `pqXX`, `pqIK`, `pqKK`) worden byte per byte gecontroleerd
  tegen een onafhankelijke implementatie, de Rust-bibliotheek `clatter`, in beide rollen, bij elke
  wijziging.
- 73 tests dekken de drie modi: modi mengen geeft nooit een kanaal, beschadigde of afgekapte
  handshakeberichten falen, een recht dat alleen met een gestolen Ed25519-sleutel is vervalst wordt
  geweigerd, een weggehaalde post-quantumhandtekening wordt geweigerd.
- Scenario 13 in [scenarios.md](scenarios.md) archiveert hetzelfde document in de drie modi.
- De vormen met een vooraf gedeelde sleutel en de handshake voor het heropenen komen overeen met
  een onafhankelijke bibliotheek (`noiseprotocol`), vanuit Python en vanuit C. De hybride handshake
  in C geeft dezelfde bytes als de Python-referentie, en zijn ML-KEM is vergeleken met OpenSSL en
  met `kyber-py`.
- 68 tests dekken de vooraf gedeelde sleutel, het heropenen en de twee deuren: een ticket werkt
  één keer, een vreemde die de naam van een ticket van de lijn las kan het niet gebruiken en niet
  vernietigen, een vervallen of vreemd ticket leidt naar de volledige handshake, de klassieke deur
  bereikt alleen wat u toeliet.
- De C-kern slaagt voor zijn 16.512 controles met en zonder hybride, ook op een Cortex-M4 en een
  Cortex-M0 onder emulatie.
- Twee interne, AI-ondersteunde audits van deze code:
  [audits/2026-12-19-post-quantum-audit.md](audits/2026-12-19-post-quantum-audit.md) (de modi) en
  [audits/2026-12-19-compaction-audit.md](audits/2026-12-19-compaction-audit.md) (hybride in C,
  vooraf gedeelde sleutel, heropenen, klassieke deur: 23 bevindingen, geen kritieke of hoge, alle
  opgelost of beschreven). Dat zijn geen onafhankelijke externe audits.

## Wat er nog niet is

- De post-quantummodus zit nog niet in de C-kern (klassiek en hybride wel). Daarvoor is voorlopig
  de Python-referentie nodig.
- Tickets staan in het geheugen: na een herstart is de eerste verbinding weer een volledige
  handshake.
- Hybride in C is getest onder emulatie, nog niet op een echte ESP32 of Pico.
- Eenrichtingsberichten (sensormetingen) hebben geen post-quantumvorm.
- Niemand buiten het project heeft dit ontwerp nagekeken. De algoritmen zijn NIST-standaarden
  (FIPS 203 en 204) en de handshake volgt gepubliceerd werk (Noise HFS, PQNoise), maar het gebruik
  ervan in Volmandaat is nieuw. Gebruik op eigen risico; zie de [disclaimer](../DISCLAIMER.md).

Bronnen: zie de [Engelse versie](security-modes.md#sources).

---
Volmandaat is bedacht door Stijn Mollemans. CC BY 4.0.
