# Premiers pas avec Volmandaat, pour ceux qui utilisent un assistant IA

Ce guide s'adresse à vous si vous laissez un assistant comme Claude travailler avec vous au
bureau, au magasin ou à la maison, et que vous voulez savoir ce que Volmandaat fait pour vous. Il n'est
pas nécessaire de savoir programmer pour le lire. Si vous développez, commencez plutôt par le
[démarrage rapide pour développeurs](quickstart.md) (en anglais).
[English](first-steps.md) · [Nederlands](eerste-stappen.md)

## Volmandaat en trois phrases

Un assistant qui fait réellement quelque chose pour vous, comme enregistrer une facture, baisser
le chauffage ou préparer un paiement, doit pour cela parler à un programme ou à un appareil. Volmandaat
est le langage de cette conversation. Il est toujours chiffré, et l'appareil ou le programme
vérifie lui-même si l'assistant a le droit de faire ce qu'il demande.

## Ce que vous en voyez

| Vous voulez | Comment cela se passe avec Volmandaat |
| --- | --- |
| Que l'assistant ne puisse pas faire plus que ce que vous autorisez | Vous lui donnez un droit avec des limites, par exemple « enregistrer des factures jusqu'à 5 000 euros, jusqu'à ce soir ». Tout ce qui en sort est refusé par l'appareil ou le programme lui-même, même si l'assistant se trompe ou se laisse tromper. |
| Voir d'abord ce qui va se passer | Vous lisez la demande sous forme de phrase ordinaire, par exemple « Appelle ledger.book avec nr = 2026-0412, amount = 1210.0, vat_rate = 21 (une seule fois au plus) ». La phrase est produite à partir du message lui-même : ce que vous approuvez est ce qui part. Un essai à blanc vérifie tout sans rien exécuter. |
| Que rien ne se fasse deux fois | Si la connexion tombe et que l'assistant réessaie, l'écriture ou le paiement n'est tout de même exécuté qu'une fois. |
| Un second regard pour les gros montants | Au-delà d'un seuil que vous choisissez, une deuxième personne doit signer cette demande précise. |
| Un plafond pour toute la journée | Un budget compte sur l'ensemble des demandes, par exemple 5 000 euros par jour ou 200 ml par nuit au plus. |
| Une preuve après coup | L'appareil signe un reçu. Chacun peut le vérifier plus tard, sans devoir faire confiance à l'appareil ni le joindre. |
| Arrêter un droit sur-le-champ | Ordinateur volé ou collaborateur parti : un seul message signé retire le droit, avec tout ce qui en a été transmis. |
| Que personne ne lise par-dessus l'épaule | Chaque conversation est chiffrée et les deux côtés prouvent qui ils sont. Pour des données qui doivent rester secrètes pendant des années, vous choisissez la protection hybride ou post-quantique. |

## Est-ce pour vous aujourd'hui ?

Soyons honnêtes : Volmandaat est expérimental. C'est un langage ouvert avec une référence qui fonctionne,
pas un produit fini.

- Il existe une [application](../app/README.md) qui montre Volmandaat et vous permet de l'essayer. Relier un
  assistant à un vrai appareil est autre chose : quelqu'un qui a quelques connaissances techniques
  doit le mettre en place.
- Les appareils ne sont pas vendus avec Volmandaat aujourd'hui. En pratique, tout passe par un pont :
  votre assistant parle au pont comme à n'importe quel autre connecteur, et le pont parle Volmandaat à
  l'appareil ou au programme. Pour les anciens appareils et les voitures, il existe un adaptateur.
- Les cas pratiques testés tournent contre des systèmes simulés (banque, comptabilité,
  lampe, pompe). Les messages, les droits, le chiffrement et les journaux sont réels.
- Les contrôles de sécurité ont été faits en interne, avec l'aide de l'IA. Il n'y a pas encore
  d'audit externe indépendant. N'utilisez donc pas Volmandaat là où une erreur met des personnes en
  danger, et lisez l'[avertissement](../DISCLAIMER.md) : vous l'utilisez à vos risques et périls.

Volmandaat est gratuit et open source. Il n'y a pas d'abonnement et aucune entreprise ne voit vos
données : tout tourne sur vos propres appareils.

## Voyez par vous-même, en cinq minutes

Le plus simple est l'application : [téléchargez-la](https://stijnmollemans.github.io/volmandaat/?lang=fr#download) pour Windows, macOS ou
Linux, installez-la comme n'importe quel programme et choisissez une des 13 tâches du
quotidien. Les fichiers
ne sont pas signés avec un certificat payant, Windows et macOS avertissent donc au premier
lancement ; la page de téléchargement indique quoi choisir.

Ou utilisez Python (version 3.10 ou plus récente, gratuit sur [python.org](https://www.python.org/downloads/)) :
ouvrez une fenêtre de commande (Windows : « Terminal » ou « PowerShell » ; Mac : « Terminal ») et
tapez ces deux lignes :

```
pip install "https://github.com/stijnmollemans/volmandaat/archive/refs/heads/main.zip#subdirectory=python"
python -m volmandaat demo --lang fr
```

Vous voyez alors une courte histoire qui se passe réellement sur votre ordinateur : vous donnez à
un assistant le droit de commander une lampe jusqu'à 60 %, la lampe exécute 40 % et refuse 90 %,
un essai à blanc suit, la lampe signe un reçu, un inconnu muni d'un droit copié est refusé, et
après le retrait du droit plus rien ne se passe. La lampe est simulée ; les clés, le chiffrement
et les contrôles sont réels.

Pour l'enlever : `pip uninstall volmandaat`.

## Comment l'utiliser avec votre propre assistant

Voici les quatre étapes. Le détail technique, avec les commandes exactes, se trouve dans le guide
du [pont MCP](mcp-bridge.md) (en anglais) ; donnez-le à la personne qui l'installe pour vous.

1. **Créer les clés.** Vous comme propriétaire, l'assistant et chaque appareil ou programme
   recevez chacun votre propre clé. Gardez votre clé de propriétaire comme une carte bancaire :
   celui qui la détient peut distribuer des droits.
2. **Approuver ce que l'assistant peut voir.** Vous parcourez la liste des actions (par exemple
   « créer une facture », « lire le solde ») et vous les approuvez une à une. Si la description
   d'une action change plus tard, elle est bloquée jusqu'à ce que vous l'approuviez de nouveau.
3. **Donner un droit.** Vous décidez quoi, jusqu'à quelle limite, sur quel appareil et pour combien
   de temps. Commencez petit et court : un droit de huit heures qui ne fait que lire est un bon début.
4. **Connecter l'assistant.** Dans Claude Desktop, c'est un seul bloc de réglages qui pointe vers
   le pont. Ensuite, vous demandez simplement ce que vous voulez, avec vos propres mots.

## Quand l'assistant dit que quelque chose n'a pas marché

| L'assistant signale | Ce que cela veut dire | Ce que vous faites |
| --- | --- | --- |
| refusé (`denied`) | La demande sort du droit : un montant trop élevé, un autre appareil, ou le droit a expiré. | Rien, si c'était voulu. Sinon, donnez un droit plus large ou un nouveau droit. |
| approbation nécessaire (`approval_required`) | Une deuxième personne doit signer cette demande précise. | Relisez la phrase et faites signer la personne indiquée. |
| budget épuisé (`over_budget`) | Le plafond du nombre ou du montant est atteint. | Attendez le jour ou le mois suivant si le droit a un budget par période, ou donnez un nouveau droit. |
| retiré (`revoked`) | Le droit a été arrêté. | Donnez un nouveau droit si l'assistant peut continuer. |
| modifié (`changed`) | Une action ne ressemble plus à ce que vous aviez approuvé. | Regardez ce qui a changé et approuvez de nouveau, ou non. |
| indisponible (`unavailable`) | L'appareil n'a pas répondu ou n'a pas pu enregistrer son compte. L'issue est inconnue. | Laissez l'assistant réessayer : grâce à la clé « une seule fois au plus », rien ne se fait en double. |

## Les mots que vous rencontrerez

| Mot | Sens |
| --- | --- |
| Agent | Un assistant IA qui exécute lui-même des étapes, et ne fait pas que répondre. |
| Droit (capability, token) | Un billet signé par le propriétaire : qui peut faire quoi, jusqu'à quelle limite, sur quel appareil, jusqu'à quand. |
| Appareil | Tout ce qui se trouve à l'autre bout : une lampe, un robot, mais aussi un logiciel comptable ou un site web. |
| Pont (bridge), passerelle (gateway) | Le programme qui traduit entre votre assistant et un appareil. |
| Plan | Un seul message avec toute une série d'étapes, par exemple enregistrer cinquante factures. Plus rapide et moins cher que cinquante questions séparées. |
| Essai à blanc (dry run) | Tout vérifier sans rien exécuter. |
| Reçu (receipt) | Une preuve, signée par l'appareil, de ce qui s'est passé. |
| Poignée de main (handshake) | Le premier instant d'une connexion, pendant lequel les deux côtés échangent des clés. |
| Hybride, post-quantique | Deux modes de sécurité qui résistent aussi aux ordinateurs quantiques de demain. Explications : [modes de sécurité](modes-de-securite.md). |
| Journal (audit log) | La liste de tout ce qui a été demandé, exécuté et refusé. Une modification après coup se voit. |

## Pour aller plus loin

- [Pourquoi Volmandaat](pourquoi-volmandaat.md) : cas d'usage en comptabilité, commerce, robotique et droit, avec des mesures
- [Formes compactes pour les petites puces](forme-pico.md)
- [Les cas pratiques testés](scenarios.md) (en anglais)
- [Le site](https://stijnmollemans.github.io/volmandaat/?lang=fr)
