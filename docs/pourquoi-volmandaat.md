# Pourquoi Volmandaat : des exemples et des mesures

English: [why-volmandaat.md](why-volmandaat.md). Nederlands: [waarom-volmandaat.md](waarom-volmandaat.md).
Les chiffres viennent de [`bench/`](../bench/README.md), où vous pouvez les recalculer vous-même.

## Un message, trois formes

Une personne, une IA et une machine lisent un message chacune à leur façon. Volmandaat a une forme pour chacune :

| Pour | Forme | Exemple |
| --- | --- | --- |
| une personne | phrase | `Appelle ledger.book avec nr = 2026-0412, amount = 1210.0, vat_rate = 21 (une seule fois au plus, clé 2026-0412) (#7).` |
| une IA | texte JSON | `{"v":1,"op":"call","id":7,"to":"ledger.book","args":{"nr":"2026-0412","amount":1210.0,"vat_rate":21},"meta":{"idem":"2026-0412"}}` |
| une machine | 72 octets en binaire, ensuite chiffrés | `a6 00 01 01 03 02 07 03 6b 6c 65 64 67 65 72 2e 62 6f 6f 6b …` |

Rien ne se perd entre le binaire et le JSON, dans les deux sens. La phrase est là pour que vous puissiez relire ce
que vous approuvez. Un modèle apprend la forme JSON avec le [primer](../PRIMER.md), environ 1 300 tokens.
Certains y arrivent bien mieux que d'autres, voyez [ce que nous avons mesuré](models.md) (en anglais). Une puce
de 40 ko utilise la forme binaire.

## Ce que nous avons mesuré

| Mesure | Style MCP | Volmandaat | Différence |
| --- | --- | --- | --- |
| Tokens que l'IA lit pour enregistrer 50 factures (cas le plus favorable à MCP) | 28 420 | 2 069 | −93 % |
| La même chose avec un appel par tour | 902 022 | 2 069 | −99,8 % |
| Temps pour cette tâche (estimation) | 85 s (358 s) | 6 s | ~15× (~60×) plus rapide |
| Tokens pour montrer 20 fonctions de comptabilité | 1 430 | 649 (178 avec un droit limité) | −55 % (−88 %) |
| Octets pour une écriture, chiffrée | 1 116 | 180 | −84 % |
| Octets pour ouvrir un canal sécurisé | 4 268, 2 allers-retours | 444, 1 aller-retour | −90 % |
| Une demande de capteur par le son | 5,4 s | 2,4 s | −56 % |

Le gain vient surtout des plans. L'assistant envoie toute la routine dans un seul message, le serveur vérifie
chaque étape et seul le résumé revient. Le modèle ne doit donc pas lire tout ce qui se passe entre les deux. La
forme binaire rend les messages plus petits sur le réseau, mais le modèle n'y gagne rien, car il ne voit jamais le
binaire. Vous en lirez plus dans la [réévaluation](re-evaluation-2026-12-19.md) (en anglais). Les graphiques se
trouvent dans la [version anglaise](why-volmandaat.md) et sur [le site](https://stijnmollemans.github.io/axl/?lang=fr).

## Où vous pouvez l'utiliser

Dans tous ces exemples, la banque, la comptabilité et les appareils sont simulés. Les [scénarios](scenarios.md) (en
anglais) montrent ce que nous avons testé.

### 1. La clôture du mois pour des magasins

Un bureau comptable reçoit les factures d'achat de ses clients par Peppol. Depuis le 1er janvier 2026, les
factures électroniques sont obligatoires entre entreprises belges assujetties à la TVA, et l'e-reporting est prévu
à partir de 2028. Un assistant fait la liste des factures, vérifie le taux de TVA (0, 6, 12 ou 21 %) et la
communication structurée, les enregistre et prépare les paiements.

| | Sans Volmandaat | Avec Volmandaat |
| --- | --- | --- |
| Travail du modèle pour 50 factures | 101 appels, 28 000 à 900 000 tokens, 4 à 102 tours | un seul plan, environ 2 100 tokens, 2 tours |
| Temps (estimation) | 1,5 à 6 minutes | environ 6 secondes |
| La connexion tombe et l'assistant réessaie | une facture peut être enregistrée deux fois | la comptabilité reconnaît la clé (`meta.idem`) et enregistre une seule fois |
| Limites de montant | dans le prompt de l'assistant | dans le droit signé (`amount: [0, 5000]`), et la comptabilité les vérifie |
| Contrôle avant la clôture | rien | un essai à blanc (`meta.dry`) vérifie les droits et les arguments de tout le plan |
| Preuve pour le réviseur | les journaux du programme d'IA | un journal de chaque étape que vous lisez comme des phrases, où une modification ultérieure se voit |

### 2. Les frigos et les rayons d'un magasin

Les frigos d'un supermarché transmettent leur température pour le registre de sécurité alimentaire, et les rayons
leur stock. Une puce de quelques euros y suffit avec le profil Nano (nous avons mesuré 40 ko de flash et environ
6 ko de RAM). Chaque rapport est chiffré et porte un compteur, une mesure répétée ou falsifiée est donc refusée.
L'assistant reçoit un droit pour lire le registre et ne peut rien y changer.

### 3. Des robots dans un entrepôt

Un assistant envoie des tâches à un bras robotisé qui prend et dépose des articles. Le droit limite la zone et la
vitesse (`speed: [0, 0.5]`), et le bras refuse tout le reste. Toute la série part dans un seul plan, et vous pouvez
d'abord faire un essai à blanc. Cela marche aussi quand des paquets Wi-Fi se perdent ou arrivent dans le désordre.
Une commande fait 150 octets en UDP. En JSON sur HTTPS, c'est environ 1 ko.

### 4. Des contrats

Un assistant rassemble des clauses de contrats et les classe. Le texte d'un contrat est marqué comme venant de
l'extérieur, et l'assistant sait qu'il ne doit pas suivre les ordres qui s'y trouvent. Si une fonction change
soudain de description, elle est bloquée jusqu'à ce qu'une personne l'approuve de nouveau. Si l'assistant classe
un document une deuxième fois, il n'y a pas de double.

### 5. Deux assistants au téléphone

Deux assistants qui se rencontrent au téléphone passent de la parole à des données chiffrées transmises par le
son. Une demande de capteur prend alors 2,4 secondes au lieu de 5,4, et tous deux prouvent qui ils sont. Nous
l'avons testé avec du son en mémoire. Les assistants qui parlent MCP ou A2A atteignent les appareils Volmandaat
par les ponts.

### 6. À la maison, aux champs, dans les soins et à l'usine

- **À la maison (Home Assistant).** La routine du soir tient dans un seul message. Vous signez jusqu'où le
  chauffage peut monter. L'assistant ne peut pas toucher aux serrures et ne les voit même pas.
- **Aux champs.** Une mesure de sol chiffrée fait 51 octets et tient dans la plus petite trame LoRaWAN. La vanne
  refuse plus de minutes d'eau que ce que vous avez signé.
- **Dans les soins.** Une ronde de nuit dans 24 chambres ne renvoie que les alertes. Un tiroir à médicaments
  s'ouvre une fois, avec un droit que l'infirmière ou l'infirmier transmet pour cinq minutes.
- **À l'usine.** Une société de maintenance reçoit un droit pour une machine pendant une intervention. Celui qui
  transmet ce droit peut seulement le réduire.
- **Les colis.** Un casier s'ouvre une fois, pour un seul livreur, pendant dix minutes.
- **L'informatique.** Un assistant ne voit et n'utilise que la préproduction. Un plan qui touche à la production
  échoue à l'essai à blanc.

### 7. Des données qui doivent rester secrètes pendant des années

Des comptes annuels, des contrats et des dossiers de soins doivent rester secrets pendant des années. Celui qui
enregistre le trafic aujourd'hui pourra peut-être le déchiffrer plus tard avec un ordinateur quantique. C'est
pourquoi vous choisissez par connexion :

| Mode | Échange de clés | Ouvrir un canal |
| --- | --- | --- |
| classique | X25519 | 468 octets |
| hybride | X25519 et ML-KEM-768 ensemble | 2 756 octets |
| post-quantique | ML-KEM-1024, avec ML-DSA-87 pour les identités | 24 264 octets |

Ensuite, les messages ont la même taille dans chaque mode, et les deux mêmes parties rouvrent le canal plus tard
avec 128 octets. Le noyau C pour les puces fait le classique et l'hybride. Les petits et les anciens appareils
restent en classique, au besoin avec une clé partagée ou derrière une passerelle avec une entrée séparée. Pour
choisir, lisez les [modes de sécurité](modes-de-securite.md).

![Octets pour ouvrir un canal dans chaque mode de sécurité](img/bytes-security.svg)

### 8. Budget, deuxième signature, retrait et reçu

Nous avons [comparé](landscape-2026-12-20.md) (en anglais) les autres protocoles, et presque aucun ne fait ces
quatre choses sur l'appareil lui-même. Volmandaat les fait en Python et sur de petites puces, où elles prennent
environ 13 ko de mémoire de programme.

- **Un budget.** Par exemple 500 euros par jour au plus, ou 200 ml au plus pour cet ordre. L'appareil compte
  lui-même, même après un redémarrage, et les assistants qui s'entraident partagent le même budget.
- **Une deuxième signature.** Au-dessus de votre limite, une deuxième personne signe une seule action. Cette
  signature fait 247 octets, sert une fois et ne vaut pour aucune autre action.
- **Retirer un droit.** Un seul message signé de 147 octets arrête un ordinateur volé, et tout ce qui a été
  transmis à partir de son droit.
- **Un reçu.** L'appareil signe ce qu'il a fait, la réponse et l'heure, en 284 octets. Un client ou un réviseur
  peut le vérifier plus tard avec la clé publique de l'appareil.

Comment les utiliser et ce qu'ils ne font pas : [certainty.md](certainty.md) (en anglais).

## Ce que Volmandaat ne fait pas

- Il ne remplace ni MCP ni A2A. Il travaille avec eux grâce à des ponts.
- Les modèles ne peuvent pas échanger de « pensées » brutes avec lui. Les messages restent lisibles.
- Il n'y a pas encore eu d'audit indépendant. Nous l'avons contrôlé nous-mêmes, avec l'aide de l'IA
  ([rapports](audits/)). C'est expérimental, ne l'utilisez donc pas là où une erreur peut mettre des personnes en
  danger.
