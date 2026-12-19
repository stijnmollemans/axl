# Classique, hybride ou post-quantique : lequel choisir ?

*Aussi en [English](security-modes.md) et en [Nederlands](beveiligingsmodi.md). Spécification :
[SPEC §5.5 et §5.6](../SPEC.md#55-security-modes-classic-hybrid-post-quantum).*

AXL chiffre chaque connexion. Depuis la version 0.5, c'est vous qui choisissez **comment**, parmi
trois modes. AXL ne choisit pas à votre place, et deux appareils ne négocient jamais le mode entre
eux : vous le réglez des deux côtés. C'est voulu. Si les appareils pouvaient convenir du mode sur la
ligne, un attaquant placé entre eux pourrait leur imposer le plus faible.

## La question en une minute

Le chiffrement d'aujourd'hui (X25519) résiste aux ordinateurs d'aujourd'hui. Un grand ordinateur
quantique, s'il voit le jour, pourrait le casser. Personne ne sait quand. Ce qui est certain, c'est
qu'un attaquant peut **enregistrer votre trafic aujourd'hui et le déchiffrer plus tard**. La
question n'est donc pas « existe-t-il un ordinateur quantique ? » mais « combien de temps ce que
j'envoie doit-il rester secret ? ».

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
| Temps de calcul de la poignée de main (deux côtés, portable) | 0,5 ms | 0,8 ms | 1,2 ms |
| Un droit (jeton de capacité) | 195 octets | 195 octets | 7 466 octets |
| Messages après la poignée de main | même taille et même vitesse | idem | idem |
| Fonctionne sur les plus petites puces (Nano, 38 ko) | Oui | Non | Non |
| Fonctionne sur LoRa, par le son, en paquets UDP isolés | Oui | Seulement après une poignée de main sur une liaison en flux | Seulement après une poignée de main sur une liaison en flux |

Les chiffres sont mesurés avec la référence Python (`bench/results.json`, clé `security`). Vous
pouvez les mesurer sur votre propre machine : `python -m axl.security --lang fr`.

## Comment peser le choix

**Choisissez l'hybride si** vos données doivent rester secrètes pendant des années et qu'aucune
règle ne vous impose autre chose. C'est la voie médiane sûre. ML-KEM a été normalisé en 2024 et est
donc jeune ; X25519 a résisté à vingt ans d'attaques mais cède devant un ordinateur quantique. Avec
l'hybride, il faut que **les deux** échouent pour que quelqu'un lise votre trafic. C'est ce que
demandent les recommandations européennes (le BSI allemand et l'ANSSI française recommandent la
combinaison, et les mécanismes agréés de l'UE précisent que ML-KEM ne devrait pas être utilisé
seul : « should not be used in a standalone way »), et ce que font déjà les navigateurs web et Signal. Cela coûte environ 2,3 ko et un quart de
milliseconde, une fois par connexion.

**Choisissez le post-quantique si** l'un de ces points s'applique :

- Votre client ou votre autorité de contrôle demande des algorithmes post-quantiques sans partie
  classique. Les règles américaines pour les systèmes de sécurité nationale (CNSA 2.0) et le manuel
  du gouvernement australien (ISM) demandent ML-KEM-1024 et ML-DSA-87 et ne veulent pas d'hybride.
- Vous voulez que les clés des appareils, les identités et les droits résistent eux aussi à un
  ordinateur quantique, et pas seulement le trafic enregistré. Dans ce mode, rien ne peut être
  falsifié avec une seule clé à courbe elliptique.
- Vous ne voulez dépendre d'aucune courbe elliptique.

Sachez ce que vous abandonnez : le secret du canal repose alors sur ML-KEM seul. Si une faille est
découverte dans ML-KEM, il n'y a pas de second verrou. Vous payez aussi davantage : environ 24 ko
pour ouvrir un canal et 7,5 ko par droit, car les clés et les signatures post-quantiques sont
volumineuses.

**Restez en classique si** l'appareil est une puce Nano, ou si la liaison ne porte que de petits
paquets (LoRa, son, un seul datagramme UDP). Les poignées de main plus grandes n'y tiennent pas. Si
un tel appareil traite des données qui doivent rester secrètes pendant des années, placez une
passerelle devant lui et utilisez l'hybride ou le post-quantique à partir de la passerelle.

Il existe aussi une voie intermédiaire : **l'hybride avec ML-DSA-87 activé** (`require_pq=True`).
L'échange de clés exige alors que X25519 et ML-KEM échouent tous deux, et les identités et les
droits exigent que Ed25519 et ML-DSA échouent tous deux. Seules les clés des appareils dans la
poignée de main restent classiques.

## Ce que disent les autorités (décembre 2026)

| Qui | Position |
| --- | --- |
| UE, feuille de route coordonnée (juin 2025) | Les États membres entament la transition d'ici fin 2026 ; les cas d'usage à haut risque protégés d'ici fin 2030. L'hybride est la voie admise pour y arriver. |
| Allemagne, BSI TR-02102-1 | Recommande l'hybride (ML-KEM avec un algorithme classique). |
| France, ANSSI | Hybride fortement recommandé. |
| Mécanismes cryptographiques agréés de l'UE (ECCG) | ML-KEM et ML-DSA ne devraient pas être utilisés seuls (« should not be used in a standalone way »). |
| Royaume-Uni, NCSC | L'hybride comme étape intermédiaire vers le tout post-quantique. |
| États-Unis, NSA CNSA 2.0 | Post-quantique uniquement, ML-KEM-1024 et ML-DSA-87 ; l'hybride n'est pas exigé. |
| Australie, ASD ISM | Attend du post-quantique uniquement ; préfère ML-KEM-1024. |
| Belgique | Le CCB demande aux organisations de se préparer dès maintenant (inventaire, crypto-agilité) et suit les jalons européens ; l'IBPT a fixé une feuille de route pour les opérateurs télécoms (systèmes les plus critiques d'ici 2030). Aucun des deux n'impose l'hybride ni le tout post-quantique. |

Les positions évoluent. Vérifiez les règles qui s'appliquent à vous avant de décider ; ce tableau
est un résumé et non un avis juridique.

## Comment l'activer

Les deux côtés reçoivent le même réglage.

```python
from axl.link import connect, serve
from axl.noise import KeyPair, KemKeyPair
from axl.token import Signer, PQSigner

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
python -m axl.bridge keygen gateway.json            # crée aussi les clés post-quantiques ; affiche pq_id
python -m axl.bridge expose-mcp --key gateway.json --owner-pub <clé> --security hybrid -- <serveur mcp>
python -m axl.bridge expose-mcp --key gateway.json --owner-pub <clé> --owner-pq <pq_id> --security pq -- <serveur mcp>
python -m axl.bridge issue --owner owner.json --holder <clé> --holder-pq <pq_id> --target "ledger.*"
python -m axl.bridge serve-mcp --key agent.json --security pq --peer compta=host:7400@<clé>+<pq_id>
```

Demandez un conseil pour votre cas (c'est un conseil ; rien n'est modifié) :

```sh
python -m axl.security --lang fr --keep-years 10 --rules eu   # -> hybride
python -m axl.security --lang fr --rules pure                 # -> post-quantique
python -m axl.security --lang fr --nano                       # -> classique, avec une passerelle
```

Il vous faut `cryptography` 48 ou plus récent (`pip install "axl-proto[pq]"`).

## Ce qui est testé

- Les quatre schémas post-quantiques (`pqNN`, `pqXX`, `pqIK`, `pqKK`) sont vérifiés octet par octet
  contre une implémentation indépendante, la bibliothèque Rust `clatter`, dans les deux rôles, à
  chaque modification.
- 73 tests couvrent les trois modes : mélanger les modes ne donne jamais de canal, les messages de
  poignée de main abîmés ou tronqués échouent, un droit falsifié avec une clé Ed25519 volée seule
  est refusé, une signature post-quantique retirée est refusée.
- Le scénario 13 de [scenarios.md](scenarios.md) archive le même document dans les trois modes.
- Un audit interne, assisté par IA, de ce code : [audits/2026-12-19-post-quantum-audit.md](audits/2026-12-19-post-quantum-audit.md).
  Ce n'est pas un audit externe indépendant.

## Ce qui manque encore

- Le noyau C ne parle que le mode classique ; l'hybride et le post-quantique demandent pour
  l'instant la référence Python.
- Les messages à sens unique (relevés de capteurs) n'ont pas de forme post-quantique.
- Personne en dehors du projet n'a revu cette conception. Les algorithmes sont des normes du NIST
  (FIPS 203 et 204) et la poignée de main suit des travaux publiés (Noise HFS, PQNoise), mais leur
  usage dans AXL est nouveau. Utilisation à vos risques ; voir l'[avertissement](../DISCLAIMER.md).

Sources : voir la [version anglaise](security-modes.md#sources).

---
AXL a été conçu par Stijn Mollemans. CC BY 4.0.
