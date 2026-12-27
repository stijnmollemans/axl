# Premiers pas avec Volmandaat

Ce guide est pour vous si un assistant comme Claude vous aide au bureau, au magasin ou à la maison. Vous
n'avez pas besoin de savoir programmer. Si vous êtes développeur, lisez plutôt le
[démarrage rapide](quickstart.md) (en anglais).
[English](first-steps.md) · [Nederlands](eerste-stappen.md)

## Qu'est-ce que Volmandaat ?

Imaginons qu'un assistant enregistre une facture pour vous, baisse le chauffage ou prépare un paiement. Il
doit alors parler à un programme ou à un appareil. Volmandaat est la langue qu'ils utilisent pour cela. Tout
ce qu'ils s'envoient est chiffré, et le programme ou l'appareil vérifie lui-même si l'assistant peut faire ce
qu'il demande.

## Qu'est-ce que cela change pour vous ?

| Vous voulez | Comment cela se passe |
| --- | --- |
| Que l'assistant ne fasse rien de plus que ce que vous permettez | Vous lui donnez un droit avec des limites, par exemple « enregistrer des factures jusqu'à 5 000 euros, jusqu'à ce soir ». S'il demande plus, le programme ou l'appareil refuse. C'est aussi le cas s'il se trompe ou si quelqu'un le piège. |
| Voir d'abord ce qui va se passer | Vous lisez la demande comme une phrase normale, par exemple « Appelle ledger.book avec nr = 2026-0412, amount = 1210.0, vat_rate = 21 (une seule fois au plus) ». Cette phrase est faite à partir du message lui-même. Vous pouvez aussi demander un essai à blanc. Tout est alors vérifié et rien n'est exécuté. |
| Que rien ne se fasse deux fois | Si la connexion tombe et que l'assistant réessaie, la facture n'est quand même enregistrée ou payée qu'une fois. |
| Que quelqu'un d'autre regarde les gros montants | Vous choisissez une limite. Au-dessus, une deuxième personne doit signer cette demande-là. |
| Un maximum pour toute la journée | Vous fixez un budget pour toutes les demandes ensemble, par exemple 5 000 euros par jour ou 200 ml par nuit. |
| Pouvoir prouver après coup ce qui s'est passé | L'appareil signe un reçu. Tout le monde peut le vérifier plus tard, même sans connexion avec l'appareil. |
| Arrêter un droit tout de suite | Si un ordinateur est volé ou si quelqu'un s'en va, vous retirez le droit avec un seul message signé. Tout ce qui a été transmis à partir de ce droit s'arrête aussi. |
| Que personne ne lise vos échanges | Chaque conversation est chiffrée et les deux côtés prouvent qui ils sont. Si des données doivent rester secrètes pendant des années, vous choisissez la protection hybride ou post-quantique. |

## Pouvez-vous déjà l'utiliser ?

Vous pouvez l'essayer. Volmandaat est encore expérimental et il n'existe pas encore de produit fini.

- L'[application](../app/README.md) contient des exemples à essayer. Dans
  [Mon bureau](mon-bureau.md), vous travaillez avec vos propres dossiers clients. Pour relier votre assistant à un
  autre programme ou appareil, il vous faut quelqu'un qui a quelques connaissances techniques.
- Vous ne pouvez pas encore acheter d'appareils équipés de Volmandaat. Votre assistant parle à un pont, comme
  à n'importe quel autre connecteur, et le pont parle au programme ou à l'appareil. Pour les anciens
  appareils et les voitures, il existe un adaptateur.
- Nous testons avec une banque, une comptabilité, une lampe et une pompe simulées. Les messages, les droits,
  le chiffrement et les journaux sont réels.
- Nous avons contrôlé la sécurité nous-mêmes, avec l'aide de l'IA. Il n'y a pas encore eu d'audit
  indépendant. N'utilisez donc pas Volmandaat là où une erreur peut mettre des personnes en danger. Vous
  l'utilisez à vos risques et périls, lisez l'[avertissement](../DISCLAIMER.md).

Volmandaat est gratuit et open source. Il n'y a pas d'abonnement. Il tourne sur vos propres appareils, vos
données ne passent donc pas par nous.

## Essayez en cinq minutes

Le plus facile est l'application. [Téléchargez-la](https://stijnmollemans.github.io/axl/?lang=fr#download) pour
Windows, macOS ou Linux, installez-la comme n'importe quel programme et choisissez une des 13 tâches. Nous
n'avons pas de certificat payant pour les fichiers, Windows et macOS affichent donc un avertissement au premier
lancement. La page de téléchargement dit quoi choisir.

Vous pouvez aussi utiliser Python 3.10 ou plus récent, gratuit sur [python.org](https://www.python.org/downloads/).
Ouvrez une fenêtre de commande (« Terminal » ou « PowerShell » sur Windows, « Terminal » sur un Mac) et tapez
ces deux lignes :

```
pip install "https://github.com/stijnmollemans/axl/archive/refs/heads/main.zip#subdirectory=python"
python -m volmandaat demo --lang fr
```

Vous donnez à un assistant le droit de régler une lampe jusqu'à 60 %. La lampe accepte 40 % et refuse 90 %.
Il y a ensuite un essai à blanc, et la lampe signe un reçu. Une personne qui a copié le droit est refusée. Quand
vous retirez le droit, la lampe ne fait plus rien. La lampe est simulée. Les clés, le chiffrement et les
contrôles sont réels.

Pour enlever Volmandaat, désinstallez l'application comme n'importe quel programme, ou tapez
`pip uninstall volmandaat`.

## L'utiliser avec votre propre assistant

Il y a quatre étapes. Les commandes se trouvent dans le guide du [pont MCP](mcp-bridge.md) (en anglais).
Donnez-le à la personne qui l'installe pour vous.

1. **Créer les clés.** Vous, l'assistant et chaque programme ou appareil recevez une clé. Gardez la vôtre
   comme une carte bancaire, car celui qui l'a peut distribuer des droits.
2. **Choisir ce que l'assistant peut voir.** Vous recevez une liste d'actions, comme « créer une facture » ou
   « lire le solde », et vous les approuvez une à une. Si la description d'une action change plus tard, elle
   est bloquée jusqu'à ce que vous l'approuviez de nouveau.
3. **Donner un droit.** Vous décidez ce qu'il peut faire, jusqu'à quelle limite, sur quel appareil et pour
   combien de temps. Commencez petit, par exemple avec un droit de huit heures qui permet seulement de lire.
4. **Connecter l'assistant.** Dans Claude Desktop, vous ajoutez un bloc aux réglages. Ensuite, vous demandez
   simplement ce dont vous avez besoin.

## Quand l'assistant dit que quelque chose n'a pas marché

| L'assistant signale | Ce qui s'est passé | Ce que vous faites |
| --- | --- | --- |
| refusé (`denied`) | La demande sort du droit. Le montant est trop élevé, c'est un autre appareil, ou le droit a expiré. | Si c'était voulu, vous n'avez rien à faire. Sinon, donnez un droit plus large ou un nouveau droit. |
| approbation nécessaire (`approval_required`) | Une deuxième personne doit signer cette demande. | Relisez la phrase et faites signer cette personne. |
| budget épuisé (`over_budget`) | Le nombre ou le montant maximum est atteint. | Si le droit a un budget par jour ou par mois, attendez le suivant. Sinon, donnez un nouveau droit. |
| retiré (`revoked`) | Le droit a été arrêté. | Si l'assistant peut continuer, donnez-lui un nouveau droit. |
| modifié (`changed`) | Une action n'est plus la même que quand vous l'avez approuvée. | Regardez ce qui a changé. Si c'est en ordre, approuvez-la de nouveau. |
| indisponible (`unavailable`) | L'appareil n'a pas répondu ou n'a pas pu enregistrer son compte. Nous ne savons pas si la demande a été exécutée. | Laissez l'assistant réessayer. Il envoie la même clé, donc rien ne se fait en double. |

## Les mots que vous rencontrerez

| Mot | Sens |
| --- | --- |
| Agent | Un assistant IA qui exécute lui-même des étapes. |
| Droit (capability, token) | Un billet que le propriétaire signe : qui peut faire quoi, jusqu'à quelle limite, sur quel appareil et jusqu'à quand. |
| Appareil | Tout ce qui se trouve de l'autre côté. Cela peut être une lampe ou un robot, mais aussi un logiciel comptable ou un site web. |
| Pont (bridge), passerelle (gateway) | Le programme qui traduit entre votre assistant et un appareil. |
| Plan | Un seul message avec toute une série d'étapes, par exemple enregistrer cinquante factures. |
| Essai à blanc (dry run) | Tout vérifier sans rien exécuter. |
| Reçu (receipt) | Une preuve de ce qui s'est passé, signée par l'appareil. |
| Poignée de main (handshake) | Le début d'une connexion, quand les deux côtés échangent des clés. |
| Hybride, post-quantique | Deux façons de protéger une connexion, prévues aussi contre les futurs ordinateurs quantiques. Voyez les [modes de sécurité](modes-de-securite.md). |
| Journal (audit log) | La liste de tout ce qui a été demandé, exécuté et refusé. Si quelqu'un y change quelque chose plus tard, cela se voit. |

## Pour aller plus loin

- [Pourquoi Volmandaat](pourquoi-volmandaat.md) : des exemples en comptabilité, au magasin, à l'entrepôt et en droit, avec des mesures
- [Budget, deuxième signature, retrait et reçu](certainty.md) (en anglais)
- [Tous les cas testés](scenarios.md) (en anglais)
- [Le site](https://stijnmollemans.github.io/axl/?lang=fr)
