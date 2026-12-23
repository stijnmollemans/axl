# Pourquoi Volmandaat : des cas d'usage concrets et ce qu'ils rapportent

Conçu par **Stijn Mollemans**. Chiffres issus de [`bench/`](../bench/README.md), reproductibles.
English version: [why-volmandaat.md](why-volmandaat.md). Nederlandse versie: [waarom-volmandaat.md](waarom-volmandaat.md).
Choisir entre post-quantique et hybride : [modes-de-securite.md](modes-de-securite.md).

## Volmandaat est un interprète

Les personnes, les IA et les machines ont chacune besoin d'une autre forme du même message. Volmandaat
donne à un message trois formes exactes :

| Pour | Forme | Exemple |
| --- | --- | --- |
| une personne | phrase | `Appelle ledger.book avec nr = 2026-0412, amount = 1210.0, vat_rate = 21 (une seule fois au plus, clé 2026-0412) (#7).` |
| une IA | texte JSON | `{"v":1,"op":"call","id":7,"to":"ledger.book","args":{"nr":"2026-0412","amount":1210.0,"vat_rate":21},"meta":{"idem":"2026-0412"}}` |
| une machine | 72 octets en binaire, ensuite chiffrés | `a6 00 01 01 03 02 07 03 6b 6c 65 64 67 65 72 2e 62 6f 6f 6b …` |

Le binaire et le JSON se convertissent l'un dans l'autre sans perte. La phrase sert à lire et à
approuver. Un modèle apprend Volmandaat avec l'[introduction](../PRIMER.md) (environ 1 300 tokens), plus
ou moins bien selon le modèle ([mesuré](models.md)) ; une puce de 40 ko parle la forme binaire ;
une personne lit la phrase.

## D'où vient le gain

Les graphiques sont en anglais.

![Tokens pour comptabiliser 50 factures](img/tokens-workflow.svg)

![Temps pour comptabiliser 50 factures](img/time-workflow.svg)

![Tokens pour présenter 20 outils](img/tokens-catalog.svg)

![Octets pour une comptabilisation](img/bytes-call.svg)

![Octets pour une poignée de main](img/bytes-handshake.svg)

![Octets pour ouvrir un canal dans chaque mode de sécurité](img/bytes-security.svg)

![Secondes par le son](img/sound.svg)

## Cas d'usage

### 1. Clôture comptable mensuelle pour des clients du commerce de détail (finance)

Un bureau comptable reçoit les factures d'achat de ses clients détaillants via Peppol
(obligatoire pour les factures B2B belges depuis le 1er janvier 2026 ; un e-reporting en temps
quasi réel est prévu à partir de 2028). Un agent doit lister les factures, contrôler le taux de
TVA (0, 6, 12 ou 21 %) et la communication structurée, les comptabiliser et préparer les
paiements.

| | Sans Volmandaat | Avec Volmandaat |
| --- | --- | --- |
| Travail du modèle pour 50 factures | 101 appels d'outils qui passent par le modèle : 28 000 à 900 000 tokens d'entrée, 4 à 102 tours | un seul plan : ~2 100 tokens, 2 tours |
| Temps (estimation) | 1,5 à 6 minutes | ~6 secondes |
| Double comptabilisation après un délai dépassé | possible | impossible : `meta.idem` par facture ou par traitement |
| Limites de montant | dans le prompt de l'agent | dans la capacité signée (`amount: [0, 5000]`), contrôlée par la comptabilité elle-même |
| Aperçu avant la clôture | aucun | `meta.dry` contrôle les droits et les arguments du plan entier |
| Preuve pour le réviseur | journaux de l'hôte IA | journal d'audit de chaque étape, chaîné par empreintes et lisible en phrases |

### 2. Chaîne du froid et stock en magasin (IoT, administration)

Les frigos d'un supermarché transmettent leurs températures pour le registre de sécurité
alimentaire ; les rayons transmettent leur stock. Une puce de quelques euros fait tourner le
profil Volmandaat Nano (40 ko de flash, ~6 ko de RAM mesurés) et envoie des rapports chiffrés à sens
unique (Noise K) avec un compteur : une mesure rejouée ou falsifiée est donc rejetée. Un agent
lit le registre avec une capacité qui permet seulement de lire les mesures, jamais de les
modifier.

### 3. Robots d'entrepôt (robotique)

Un agent planificateur envoie des tâches de prélèvement et de dépose à un bras robotisé. La
capacité limite la zone et la vitesse (`speed: [0, 0.5]`) : même un agent désorienté ou manipulé
ne peut donc pas faire sortir le bras de ces limites. Une séquence complète part en un seul plan
et peut d'abord être essayée à blanc, et le mode datagramme continue de fonctionner quand des
paquets Wi-Fi se perdent ou arrivent dans le désordre. Chaque mouvement est chiffré : 150 octets
par commande en UDP, au lieu d'environ 1 ko pour du JSON en HTTPS.

### 4. Travail sur les contrats (droit)

Un agent rassemble des clauses de contrats et les classe. Le texte des documents est marqué comme
non fiable : les instructions cachées dans un contrat ne sont donc pas suivies. Les descriptions
d'outils sont épinglées par leur empreinte : si un outil change sa description en douce
(« rug pull »), il est bloqué jusqu'à ce qu'une personne l'approuve à nouveau. Le classement
utilise une clé d'idempotence, de sorte qu'une nouvelle tentative ne crée pas un second
enregistrement.

### 5. D'agent à agent

Deux agents qui se rencontrent sur une ligne téléphonique passent de la parole à des données
chiffrées transmises par le son : une requête de capteur prend 2,4 secondes au lieu de 5,4, et
les deux identités sont prouvées. Les agents qui parlent déjà MCP ou A2A atteignent les appareils
Volmandaat par les ponts.

### 6. Au-delà du bureau : maison, agriculture, soins, usine, logistique, informatique

Les mêmes briques servent dans d'autres secteurs. Chacun de ces cas tourne de bout en bout dans
la suite de tests, avec des systèmes simulés ([scenarios.md](scenarios.md), en anglais) :

- **Maison (Home Assistant)** : la routine du soir en un seul message ; les limites du chauffage
  dans le droit signé ; l'agent ne peut pas atteindre les serrures et ne les voit même pas ; un
  outil qui change après une mise à jour est bloqué jusqu'à ce que le propriétaire l'approuve.
- **Agriculture** : une mesure de sol chiffrée fait 51 octets et tient dans la plus petite trame
  LoRaWAN ; la vanne refuse plus de minutes d'arrosage que la limite signée.
- **Soins** : une ronde de nuit dans 24 chambres ne renvoie que les alertes ; un tiroir à
  médicaments s'ouvre une seule fois, avec un droit que l'infirmière ou l'infirmier transmet pour
  cinq minutes.
- **Industrie** : le droit d'un sous-traitant est lié à une seule machine et à une seule fenêtre
  de maintenance, et chaque niveau de délégation ne peut que le restreindre.
- **Logistique** : un casier de consigne à colis s'ouvre exactement une fois, pour un seul
  livreur, pendant dix minutes.
- **Exploitation informatique** : un agent ne voit et n'utilise que la préproduction ; un plan
  qui touche à la production échoue à l'essai à blanc ; un assistant lancé par l'agent reçoit
  moins de droits que lui.

### 7. Des données qui doivent rester secrètes longtemps

Des comptes annuels, des contrats ou des dossiers de soins doivent rester secrets pendant des
années. Celui qui enregistre le trafic aujourd'hui pourrait le déchiffrer le jour où un
ordinateur quantique existe. Volmandaat vous laisse choisir par connexion : classique, hybride (X25519
et ML-KEM-768 ensemble) ou post-quantique (ML-KEM-1024 et ML-DSA-87). Ouvrir un canal coûte
468 octets en classique, 2 756 en hybride et 24 264 en post-quantique ; ensuite, les messages
ont la même taille, et la même paire rouvre son canal plus tard en 128 octets dans chaque mode.
Les appareils petits ou anciens restent en classique, au besoin avec une clé prépartagée ou
derrière une passerelle dotée d'une porte classique séparée ; le noyau C pour les puces parle
aussi l'hybride. Comment choisir : [modes-de-securite.md](modes-de-securite.md).

### 8. La certitude autour d'une action

Quatre situations reviennent dans chaque bureau et chaque atelier, et une comparaison avec les
autres protocoles ([landscape-2026-12-20.md](landscape-2026-12-20.md), en anglais) a montré que
presque aucun ne les règle sur l'appareil lui-même. Volmandaat le fait, dans la référence Python depuis
la version 0.7 et sur les petites puces (le noyau C) depuis la 0.8, où cela coûte environ 13 ko
de programme :

- **Un budget sur de nombreux appels** : au plus 500 euros par jour dans un droit d'un an, au plus 200 ml sur cet
  ordre. L'appareil tient lui-même le compte, même après un redémarrage, et les agents auxiliaires
  partagent le même budget.
- **Une deuxième signature** : au-delà d'un seuil, une deuxième personne signe une action précise.
  La signature (247 octets) ne vaut pour rien d'autre et ne sert qu'une fois.
- **Retirer un droit** : un ordinateur portable volé est arrêté par un seul message signé de
  147 octets, avec tout ce qui a été transmis à partir de son droit.
- **Un accusé de réception** : le service signe ce qui a été fait, la réponse et l'heure
  (284 octets). Un client ou un réviseur le vérifie plus tard avec la seule clé publique du
  service.

Comment les utiliser, et ce qu'ils ne font pas : [certainty.md](certainty.md) (en anglais).

## Ce que Volmandaat n'est pas

- Pas un remplaçant de MCP ou d'A2A : Volmandaat fait le pont vers eux et ajoute une couche sûre et
  compacte.
- Pas un moyen d'échanger des « pensées » brutes entre modèles : les modèles ne partagent pas
  d'espace vectoriel, et Volmandaat reste lisible.
- Pas audité par un tiers : des audits internes assistés par IA ont été réalisés
  ([rapports](audits/)), pas d'audit externe indépendant. Expérimental, à ne pas utiliser pour des
  systèmes critiques pour la sécurité.
