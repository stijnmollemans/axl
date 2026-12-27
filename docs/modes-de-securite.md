# Classique, hybride ou post-quantique : lequel choisir ?

*Aussi en [English](security-modes.md) et en [Nederlands](beveiligingsmodi.md). Spécification :
[SPEC §5.5 et §5.6](../SPEC.md#55-security-modes-classic-hybrid-post-quantum).*

Volmandaat chiffre chaque connexion, et vous choisissez dans lequel des trois modes. Vous réglez le
mode des deux côtés. Deux appareils n'en conviennent jamais entre eux, car un attaquant placé au
milieu pourrait alors leur imposer le plus faible.

Depuis la version 0.6, le mode classique peut recevoir une clé prépartagée et le mode hybride tourne
aussi dans le noyau C pour les puces. Un canal déjà ouvert une fois se rouvre avec 128 octets dans
chaque mode.

## Combien de temps cela doit-il rester secret ?

Le chiffrement d'aujourd'hui (X25519) résiste aux ordinateurs d'aujourd'hui. Un grand ordinateur
quantique pourrait le casser. Personne ne sait quand il existera, mais un attaquant peut
**enregistrer votre trafic aujourd'hui et le déchiffrer plus tard**. Demandez-vous donc combien de
temps ce que vous envoyez doit rester secret.

- Une commande pour une lampe ne vaut plus rien demain. Le mode classique suffit.
- Les factures, les salaires, les contrats et les données médicales ou personnelles doivent souvent
  rester confidentiels pendant des années (en Belgique, les pièces comptables et les factures TVA
  se conservent 10 ans). Choisissez l'hybride ou le post-quantique.

## Les trois modes

| | Classique | Hybride | Post-quantique |
| --- | --- | --- | --- |
| En une phrase | Le chiffrement éprouvé d'aujourd'hui. | Le chiffrement d'aujourd'hui **et** le nouveau, ensemble. | Uniquement les nouveaux algorithmes, résistants au quantique. |
| Échange de clés | X25519 | X25519 + ML-KEM-768 | ML-KEM-1024 |
| Le trafic enregistré reste secret si | X25519 tient | X25519 **ou** ML-KEM tient | ML-KEM tient |
| Protégé contre « enregistrer maintenant, déchiffrer plus tard » | Non | Oui | Oui |
| Clés des appareils dans la poignée de main | X25519 | X25519 | ML-KEM-1024 |
| Signatures sur l'identité et les droits | Ed25519 | Ed25519, ML-DSA-87 en option | Ed25519 + ML-DSA-87, les deux obligatoires |
| Identité et droits résistants à un ordinateur quantique | Non | Seulement si vous activez ML-DSA-87 | Oui |
| Coût pour ouvrir un canal | 468 octets | 2 756 octets | 24 264 octets |
| Coût pour le rouvrir plus tard (avec un ticket, voir plus bas) | 128 octets | 128 octets | 128 octets |
| Temps de calcul de la poignée de main (deux côtés, portable) | 0,5 ms | 0,8 ms | 1,2 ms |
| Un droit (jeton de capacité) | 195 octets | 195 octets | 7 466 octets |
| Messages après la poignée de main | même taille et même vitesse | idem | idem |
| Fonctionne sur les plus petites puces (Nano, 40 ko) | Oui | Non | Non |
| Dans le noyau C pour les puces | Oui | Oui, sur les puces qui ont environ 20 ko de mémoire libre | Pas encore |
| Clé prépartagée en plus, pour les puces qui ne peuvent pas faire plus | Oui | Inutile | Inutile |
| Fonctionne sur LoRa, par le son, en paquets UDP isolés | Oui | Seulement après une poignée de main sur une liaison en flux | Seulement après une poignée de main sur une liaison en flux |

Les chiffres sont mesurés avec la référence Python (`bench/results.json`, clé `security`). Vous
pouvez les mesurer sur votre propre machine : `python -m volmandaat.security --lang fr`.

## Quel mode choisir

**Choisissez l'hybride si** vos données doivent rester secrètes pendant des années et qu'aucune
règle ne vous impose autre chose. X25519 a résisté à vingt ans d'attaques, mais un ordinateur
quantique peut le casser. ML-KEM y résiste, mais il est encore jeune, car la norme date de 2024.
Avec l'hybride, il faut que **les deux** échouent pour que quelqu'un lise votre trafic. Les
recommandations européennes demandent cette combinaison. Le BSI allemand et l'ANSSI française la
conseillent, et selon les mécanismes agréés de l'UE, ML-KEM ne devrait pas être utilisé seul
(« should not be used in a standalone way »). Les navigateurs web et Signal font déjà ainsi. Cela
coûte environ 2,3 ko et un quart de milliseconde, une fois par connexion.

**Choisissez le post-quantique si** l'un de ces points s'applique :

- Votre client ou votre autorité de contrôle demande des algorithmes post-quantiques sans partie
  classique. Les règles américaines pour les systèmes de sécurité nationale (CNSA 2.0) et le manuel
  du gouvernement australien (ISM) demandent ML-KEM-1024 et ML-DSA-87 et ne veulent pas d'hybride.
- Vous voulez qu'en plus du trafic enregistré, les clés des appareils, les identités et les droits
  résistent eux aussi à un ordinateur quantique. Dans ce mode, rien ne peut être falsifié avec une
  seule clé à courbe elliptique.
- Vous ne voulez dépendre d'aucune courbe elliptique.

Vous abandonnez aussi quelque chose. Le secret du canal repose alors sur ML-KEM seul. Si une faille
est découverte dans ML-KEM, il n'y a pas de second verrou. Vous payez aussi davantage : environ 24
ko pour ouvrir un canal et 7,5 ko par droit, car les clés et les signatures post-quantiques sont
volumineuses.

**Restez en classique si** l'appareil est une puce Nano, ou si la liaison ne porte que de petits
paquets (LoRa, son, un seul datagramme UDP). Les poignées de main plus grandes n'y tiennent pas. Si
un tel appareil traite des données qui doivent rester secrètes pendant des années, donnez-lui une
clé prépartagée ou placez une passerelle devant lui et utilisez l'hybride ou le post-quantique à
partir de la passerelle. La partie ci-dessous montre comment.

Il existe aussi une voie intermédiaire : **l'hybride avec ML-DSA-87 activé** (`require_pq=True`).
L'échange de clés exige alors que X25519 et ML-KEM échouent tous deux, et les identités et les
droits exigent que Ed25519 et ML-DSA échouent tous deux. Seules les clés des appareils dans la
poignée de main restent classiques.

## Appareils petits, anciens ou autres : le classique reste

Certains appareils ne peuvent pas faire plus que le classique. Pensez à une puce de capteur avec 8
ko de mémoire, à un automate de 2010, à un appareil dont vous ne pouvez pas modifier le logiciel ou
à une liaison radio qui porte 50 octets à la fois. Ils continuent de fonctionner en classique, et
cela ne changera pas. Le classique est le réglage par défaut, le noyau C se compile sans les grandes
poignées de main (`make HYBRID=0`) et aucun autre mode ne le désactive.

Vous pouvez quand même mieux protéger un tel appareil, de trois façons :

1. **Une clé prépartagée.** Les deux côtés gardent une clé secrète de 32 octets, installée une fois
   lors de l'appairage, et la mêlent à la poignée de main classique. Celui qui enregistre le trafic
   et casse plus tard X25519 avec un ordinateur quantique n'a toujours pas cette clé. Cela ne coûte
   aucun octet de plus (16 dans deux des six formes), environ 0,6 ko de programme et pas de mémoire
   en plus. Il faut par contre bien s'occuper de la clé. Elle doit être aléatoire, installée de
   façon sûre et gardée comme une clé privée. Dans deux des formes, elle protège le contenu mais pas
   le nom de ceux qui se parlent (SPEC §5.5.3 dit ce qui est couvert).
2. **L'hybride sur la puce elle-même**, s'il y a la place. Le noyau C parle maintenant aussi
   l'hybride : environ 9 ko de programme en plus et environ 20 ko de mémoire libre pendant la
   poignée de main (mesuré pour un Cortex-M4). Un ESP32 ou un Raspberry Pi Pico les a, une puce avec
   8 ko de mémoire ne les a pas.
3. **Une passerelle à deux portes.** La passerelle parle l'hybride ou le post-quantique avec les
   agents et les serveurs, et elle a une porte classique séparée pour les appareils qui ne peuvent
   pas faire plus. Vous nommez les outils accessibles par la porte classique, et tant que vous ne le
   faites pas, rien n'y est accessible. Un attaquant ne peut pas pousser un client hybride vers la
   porte classique, car chaque côté est réglé sur son mode et les deux poignées de main ne
   s'emboîtent pas.

## Rouvrir un canal avec un ticket

Le premier contact en hybride ou en post-quantique est volumineux parce que les clés et les
signatures le sont. Leur taille est fixée par les normes, donc le premier contact ne peut pas être
plus petit. Les suivants, si. Après une poignée de main complète, les deux côtés gardent un
**ticket**, et avec lui la connexion suivante s'ouvre en 128 octets, dans chaque mode.

| | Classique | Hybride | Post-quantique |
| --- | --- | --- | --- |
| Premier contact | 468 octets | 2 756 octets | 24 264 octets |
| Chaque contact suivant tant que le ticket est valable | 128 octets | 128 octets | 128 octets |
| Économie sur ceux-ci | 73 % | 95 % | 99,5 % |

Ce qu'il faut savoir avant de l'activer :

- Un ticket sert une fois. Chaque canal rouvert donne le suivant. Il ne vit qu'en mémoire et
  expire 12 heures après la poignée de main complète (réglable, jusqu'à 7 jours). Ensuite, la
  poignée de main complète a lieu de nouveau.
- Un canal rouvert reçoit des clés neuves, mais pas de nouvel échange ML-KEM. Sa protection contre
  un ordinateur quantique vient du ticket, et donc de la première poignée de main. Vous économisez
  beaucoup d'octets, et en échange vous vous fiez à la mémoire des deux côtés tant que le ticket est
  valable.
- Si quelque chose ne va pas avec un ticket (inconnu, déjà utilisé, expiré, autres réglages), la
  poignée de main complète a lieu. Un mauvais ticket ne rend jamais une connexion plus faible.
- Les droits sont vérifiés à chaque appel, exactement comme avant.
- C'est désactivé tant que vous ne l'activez pas, des deux côtés.

## Ce que disent les autorités (décembre 2026)

| Qui | Position |
| --- | --- |
| UE, feuille de route coordonnée (juin 2025) | Les États membres entament la transition d'ici fin 2026. Les cas d'usage à haut risque protégés d'ici fin 2030. L'hybride est la voie admise pour y arriver. |
| Allemagne, BSI TR-02102-1 | Recommande l'hybride (ML-KEM avec un algorithme classique). |
| France, ANSSI | Hybride fortement recommandé. |
| Mécanismes cryptographiques agréés de l'UE (ECCG) | ML-KEM et ML-DSA ne devraient pas être utilisés seuls (« should not be used in a standalone way »). |
| Royaume-Uni, NCSC | L'hybride comme étape intermédiaire vers le tout post-quantique. |
| États-Unis, NSA CNSA 2.0 | Post-quantique uniquement, ML-KEM-1024 et ML-DSA-87. L'hybride n'est pas exigé. |
| Australie, ASD ISM | Attend du post-quantique uniquement. Préfère ML-KEM-1024. |
| Belgique | Le CCB demande aux organisations de se préparer dès maintenant (inventaire, crypto-agilité) et suit les jalons européens. L'IBPT a fixé une feuille de route pour les opérateurs télécoms (systèmes les plus critiques d'ici 2030). Aucun des deux n'impose l'hybride ni le tout post-quantique. |

Les positions évoluent. Vérifiez les règles qui s'appliquent à vous avant de décider. Ce tableau est
un résumé et non un avis juridique.

## Comment l'activer

Les deux côtés reçoivent le même réglage.

```python
from volmandaat.link import connect, serve
from volmandaat.noise import KeyPair, KemKeyPair
from volmandaat.token import Signer, PQSigner

# hybride : les mêmes clés qu'avant, un mot de plus
serve("0.0.0.0", 7400, signer, KeyPair(), handler, security="hybrid")
conn = connect(host, 7400, signer, KeyPair(), security="hybrid", expect_peer=server_key)

# post-quantique : clé d'appareil ML-KEM et identité ML-DSA à côté de l'identité Ed25519
serve("0.0.0.0", 7400, signer, KemKeyPair(), handler, security="pq", pq_signer=PQSigner())
conn = connect(host, 7400, signer, KemKeyPair(), security="pq", pq_signer=PQSigner(),
               expect_peer_pq=server_pq_id)
```

Avec la passerelle (bridge) :

```sh
python -m volmandaat.bridge keygen gateway.json            # crée aussi les clés post-quantiques ; affiche pq_id
python -m volmandaat.bridge expose-mcp --key gateway.json --owner-pub <clé> --security hybrid -- <serveur mcp>
python -m volmandaat.bridge expose-mcp --key gateway.json --owner-pub <clé> --owner-pq <pq_id> --security pq -- <serveur mcp>
python -m volmandaat.bridge issue --owner owner.json --holder <clé> --holder-pq <pq_id> --target "ledger.*"
python -m volmandaat.bridge serve-mcp --key agent.json --security pq --peer compta=host:7400@<clé>+<pq_id>
```

Rouvrir un canal (des deux côtés) :

```python
from volmandaat.link import Tickets
serve("0.0.0.0", 7400, signer, KeyPair(), handler, security="hybrid", tickets=Tickets())
store, device = Tickets(), KeyPair()   # à garder tous deux tant que le programme tourne
conn = connect(host, 7400, signer, device, security="hybrid", expect_peer=server_key, tickets=store)
conn.resumed                           # False la première fois, True ensuite
```

```sh
python -m volmandaat.bridge expose-mcp --key gateway.json --owner-pub <key> --security hybrid --resume -- <mcp server>
python -m volmandaat.bridge serve-mcp --key agent.json --security hybrid --resume --peer books=host:7400@<key>
```

Une clé prépartagée pour un appareil qui reste en classique :

```sh
python -m volmandaat.bridge keygen-psk shared.key          # le même fichier des deux côtés, à garder secret
python -m volmandaat.bridge expose-mcp --key device.json --owner-pub <key> --psk shared.key -- <mcp server>
python -m volmandaat.bridge serve-mcp --key agent.json --psk shared.key --peer meter=host:7400@<key>
```

Une porte classique à côté du post-quantique (ou de l'hybride), pour les appareils qui ne peuvent
pas faire plus :

```sh
python -m volmandaat.bridge expose-mcp --key gateway.json --owner-pub <key> --owner-pq <pq_id> --security pq \
    --classic-listen 0.0.0.0:7401 --classic-allow "meter.*" --classic-psk shared.key -- <mcp server>
```

En C : `axl_hs_set_psk` (ou `axl_hs_set_psk_fn` pour choisir la clé selon l'appelant), les schémas
`AXL_NOISE_*HFS` pour l'hybride, et `axl_hs_ticket` avec `AXL_NOISE_NNPSK2` pour rouvrir
([c/README.md](../c/README.md)).

Vous pouvez aussi demander un conseil pour votre cas. Cette commande ne modifie rien :

```sh
python -m volmandaat.security --lang fr --keep-years 10 --rules eu   # -> hybride
python -m volmandaat.security --lang fr --rules pure                 # -> post-quantique
python -m volmandaat.security --lang fr --nano                       # -> classique, avec une passerelle
```

Il vous faut `cryptography` 48 ou plus récent (`pip install "volmandaat[pq]"`).

## Ce qui est testé

- Les quatre schémas post-quantiques (`pqNN`, `pqXX`, `pqIK`, `pqKK`) sont vérifiés octet par octet
  contre une implémentation indépendante, la bibliothèque Rust `clatter`, dans les deux rôles, à
  chaque modification.
- 73 tests couvrent les trois modes. Mélanger les modes ne donne jamais de canal, et les messages de
  poignée de main abîmés ou tronqués échouent. Un droit falsifié avec une clé Ed25519 volée seule
  est refusé, tout comme un droit dont la signature post-quantique a été retirée.
- Le scénario 13 de [scenarios.md](scenarios.md) archive le même document dans les trois modes.
- Les formes à clé prépartagée et la poignée de main de réouverture concordent avec une
  bibliothèque indépendante (`noiseprotocol`), depuis Python et depuis C. La poignée de main
  hybride en C donne les mêmes octets que la référence Python, et son ML-KEM est comparé à OpenSSL
  et à `kyber-py`.
- 68 tests couvrent la clé prépartagée, la réouverture et les deux portes. Un ticket sert une fois.
  Un inconnu qui a lu le nom d'un ticket sur la ligne ne peut ni l'utiliser ni le détruire. Un
  ticket expiré ou étranger mène à la poignée de main complète. La porte classique n'atteint que ce
  que vous avez autorisé.
- Le noyau C réussit ses 16 512 contrôles avec et sans l'hybride, aussi sur un Cortex-M4 et un
  Cortex-M0 en émulation.
- Deux audits internes, assistés par IA, de ce code :
  [audits/2026-12-19-post-quantum-audit.md](audits/2026-12-19-post-quantum-audit.md) (les modes) et
  [audits/2026-12-19-compaction-audit.md](audits/2026-12-19-compaction-audit.md) (hybride en C,
  clé prépartagée, réouverture, porte classique : 23 constats, aucun critique ou élevé, tous
  corrigés ou décrits). Ce ne sont pas des audits externes indépendants.

## Ce qui manque encore

- Le mode post-quantique n'est pas encore dans le noyau C (le classique et l'hybride y sont). Il
  demande pour l'instant la référence Python.
- Les tickets ne sont gardés qu'en mémoire. Après un redémarrage, la première connexion est de
  nouveau une poignée de main complète.
- L'hybride en C est testé en émulation, pas encore sur un vrai ESP32 ou Pico.
- Les messages à sens unique (relevés de capteurs) n'ont pas de forme post-quantique.
- Personne en dehors du projet n'a revu cette conception. Les algorithmes sont des normes du NIST
  (FIPS 203 et 204) et la poignée de main suit des travaux publiés (Noise HFS, PQNoise), mais leur
  usage dans Volmandaat est nouveau. Utilisation à vos risques, voir
  l'[avertissement](../DISCLAIMER.md).

Sources : voir la [version anglaise](security-modes.md#sources).

---
Volmandaat a été conçu par Stijn Mollemans. CC BY 4.0.
