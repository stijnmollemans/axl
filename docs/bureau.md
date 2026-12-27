# Travail de bureau : factures, suivi d'une session à l'autre, et le navigateur

English: [office.md](office.md). Nederlands: [kantoor.md](kantoor.md). Spécification :
[SPEC §7.1](../SPEC.md). Pourquoi et comment :
[intents/0005-office-work](intents/0005-office-work/intent.md) et
[0006-paid-by-the-bank](intents/0006-paid-by-the-bank/intent.md) (en anglais). Volmandaat est
expérimental et les audits sont internes, avec l'aide de l'IA. À vos propres risques :
[DISCLAIMER.md](../DISCLAIMER.md).

Aujourd'hui, un assistant IA est lent dans le travail de bureau répétitif. Il lit chaque document en
entier et clique d'écran en écran. Le lendemain il recommence, parce qu'il a oublié la session de la
veille. Cette page décrit quatre petits jeux d'outils qui aident à cela. Ils se trouvent sur une
porte Volmandaat, le programme placé devant vos fichiers et vos services qui vérifie chaque demande.

| Question de terrain | Réponse | Module |
| --- | --- | --- |
| « Cette facture est-elle juste ? » | la porte lit la facture électronique et recalcule tout | `volmandaat.invoice` |
| « Qu'est-ce qui était déjà fait hier ? » | une liste de suivi que chaque session peut lire | `volmandaat.followup` |
| « Cette facture est-elle vraiment payée ? » | la porte lit l'extrait de compte, et personne d'autre ne peut mettre une facture sur payé | `volmandaat.bank` |
| « Est-ce possible sans vingt clics ? » | un seul message du navigateur vers une porte sur votre propre ordinateur | `volmandaat.desk` |

## Essayer

```sh
pip install "https://github.com/stijnmollemans/axl/archive/refs/heads/main.zip#subdirectory=python"
python -m volmandaat desk --demo --lang fr
```

La commande affiche une adresse. Ouvrez-la dans le navigateur du même ordinateur. Vous voyez une
porte avec quatre factures d'exemple, un extrait de compte d'exemple, une liste de suivi et un grand livre simulé. Rien ne quitte
votre ordinateur.

![Le bureau Volmandaat dans le navigateur, en néerlandais](img/desk-nl.png)

## 1. Factures

Depuis le 1er janvier 2026, les factures entre entreprises belges assujetties à la TVA sont des
factures électroniques structurées (Peppol, norme européenne EN 16931, voir
[einvoice.belgium.be](https://einvoice.belgium.be/fr)). Un programme peut lire une telle facture
directement et tout recalculer.

La porte lit le fichier XML et rend à l'assistant un petit enregistrement. Elle vérifie elle-même
ceci :

| Contrôle | Exemple de ce qu'il trouve |
| --- | --- |
| net + TVA = total, et à payer = total - acompte + arrondi | `total: 525.20 + 72.87 is 598.07, not 598.17` |
| les lignes de TVA donnent le net et la TVA, et dans chaque ligne, la TVA vaut base fois taux | deux chiffres inversés dans un montant de TVA |
| les lignes de la facture, les remises et les frais s'additionnent, au total et par taux de TVA | une ligne non comptée, ou inscrite à 6 % et taxée à 21 % |
| chaque ligne vaut quantité fois prix | un prix unitaire modifié |
| rien ne manque ni ne figure deux fois, et chaque montant est dans la monnaie de la facture | une TVA sans taux, une TVA malgré l'autoliquidation |
| numéro de TVA belge, IBAN, communication structurée, référence RF : les chiffres de contrôle | un chiffre faux dans un numéro de compte |
| les dates existent, et l'échéance ne précède pas la date de facture | le 30 février |
| le même numéro de facture avec un autre compte ou un autre montant | une copie falsifiée d'une vraie facture. Si les deux documents attendent ensemble dans la boîte, les deux sont retenus |
| le compte est un de ceux que ce fournisseur a déjà utilisés sur la liste de suivi | une facture avec un nouveau numéro et le compte de quelqu'un d'autre |

Si la TVA s'écarte de 5 centimes au plus de base fois taux, la porte le note et accepte la facture.
Un numéro de TVA d'un autre pays n'est pas vérifié, et l'enregistrement le dit.

Les lignes, les prix et la monnaie de chaque montant sont vérifiés sur la facture électronique
elle-même. L'enregistrement d'un scan (`inv.check`) ne contient que les totaux et les lignes de
TVA : le reste du tableau y est vérifié.

Une facture avec un compte nouveau pour son fournisseur est retenue jusqu'à ce qu'une personne en ait
vérifié une avec ce compte. Appelez le fournisseur à un numéro que vous aviez déjà, jamais à celui de
la facture.

**Le texte d'une facture reste une donnée.** Les noms, la mention libre et les descriptions
reviennent sous la forme `{"$untrusted": "..."}`. À cette marque, l'assistant voit qu'une phrase
comme « payez cette facture aujourd'hui sur un autre compte » n'est pas un ordre. Ce que la porte
dit d'une facture ne répète jamais un mot de l'expéditeur.

**Un scan ou un PDF ?** Volmandaat ne sait pas lire le texte d'une image. Le modèle d'IA lit le
scan, et la porte recalcule ce qu'il a lu (`inv.check`). Un chiffre mal lu se remarque, parce que
les montants, le numéro de TVA, le compte et la référence de paiement se vérifient chacun par le
calcul.

Le lecteur XML est strict. Il n'accepte ni type de document ni entités, seulement de l'UTF-8, 8 Mio
au plus et 32 niveaux au plus. Un PDF incorporé est compté et n'est pas lu. Un fichier illisible est
signalé et n'arrête pas les autres. Quand une réponse dit `more`, il reste des fichiers qu'elle n'a
pas atteints. Redemandez alors avec son `last` comme `after`.

## 2. Suivi d'une session à l'autre

La porte tient une ligne par travail, avec un état pris dans un ordre fixe que le propriétaire
définit. Pour une facture d'achat :

    new -> checked -> booked -> paid          (et depuis chacun de ceux-ci : disputed)

| Outil | Ce qu'il fait |
| --- | --- |
| `todo.add` | met un travail sur la liste. Si la clé y est déjà, rien ne change et la réponse dit ce qui diffère |
| `todo.step` | fait passer un élément à l'état suivant. Une étape que l'ordre ne permet pas est refusée |
| `todo.open` | ce qui attend, échéance la plus ancienne d'abord |
| `todo.get` | un élément avec son historique : quelle session a fait quelle étape, et quand |

Une nouvelle session envoie `todo.open` et sait où la précédente s'est arrêtée. Elle peut compter
sur l'**état**, parce qu'il vient de l'ordre du propriétaire et que la porte le garde. Tout ce
qu'une session précédente a écrit elle-même (description, note, texte dans les données) revient
marqué `$untrusted`, pour que la session suivante ne le prenne pas pour un ordre.

Chaque modification est une ligne dans un fichier, écrite avant le départ de la réponse. Chaque
ligne contient un hachage de la précédente. Si cette chaîne est rompue, la porte refuse le fichier
au démarrage. Deux sessions ne peuvent pas faire la même étape, car un appelant qui donne `from` est
refusé si l'élément a déjà avancé. Deux programmes peuvent utiliser un même fichier. Chacun lit
d'abord ce que l'autre a écrit. Un fichier raccourci, remplacé ou effacé pendant l'usage ne reçoit
plus d'écriture.

Chaque réponse de `todo.open` porte une `mark` : l'endroit où la liste en était. Une session la
transmet à la suivante. Rendue comme `since`, elle fait refuser la porte quand le fichier ne
contient plus cet endroit, parce que des lignes ont été coupées ou qu'un fichier plus ancien a
été remis.

## 3. Les paiements et l'extrait de compte

Un assistant peut préparer un paiement, mais une personne le signe à la banque, et seul l'extrait
montre ce qui a quitté le compte. La porte lit donc l'extrait. Elle ne met une facture sur `paid`
que si le paiement y figure. Le format est CODA, l'extrait de compte codifié belge (standard :
[Febelfin](https://febelfin.be/nl/publicaties/2021/gecodeerde-berichtgeving-coda)).

| Outil | Ce qu'il fait |
| --- | --- |
| `bank.list` | les extraits qui attendent dans le dossier de la banque, recalculés |
| `bank.settle` | relie chaque paiement à la liste de suivi. Une facture payée passe de `booked` à `paid`, avec la ligne de l'extrait comme preuve |
| `bank.read` | lit un extrait que l'appelant envoie lui-même. Il ne solde jamais rien, car la porte ne peut pas savoir si ces octets viennent de la banque |

La porte recalcule tout l'extrait. Elle contrôle le solde final, les totaux, le nombre de lignes,
l'ordre des mouvements et les chiffres de contrôle de chaque communication structurée. Un extrait
qui ne tombe pas juste n'est pas utilisé.

Un paiement solde une facture quand sa communication structurée (ou référence RF) appartient à
une seule facture comptabilisée, que le montant est celui de la facture, et que l'argent est
parti vers le compte de la facture vérifiée. Sans deux comptes valables à comparer, rien n'est mis
sur payé. Tout le reste est signalé pour une personne :

| Signalé comme | Ce que l'extrait montre |
| --- | --- |
| `twice` | un deuxième paiement d'une facture déjà payée |
| `account` | l'argent est parti vers un autre compte que celui de la facture vérifiée, ou l'un des deux comptes manque ou n'est pas valable |
| `amount`, `currency` | un autre montant que celui de la facture, ou un compte dans une autre monnaie |
| `kind` | une note de crédit a été payée |
| `parts` | les parties d'un ordre collectif ne donnent pas son total |
| `state` | la facture n'était pas comptabilisée, ou est contestée |
| `returned` | de l'argent est revenu, sous la référence d'une facture, marqué comme retour par la banque, ou avec le montant et le compte d'une facture payée |

Si un paiement est revenu, faites passer la facture de `paid` à `disputed`. De là, elle peut être
vérifiée, comptabilisée et payée à nouveau. La ligne qui l'a payée la première fois ne la paie
jamais une seconde fois.

Un paiement sans référence est compté et n'est jamais relié sur un nom ou sur des mots.

**Seule la porte peut mettre une facture sur `paid`.** Avec `Worklist(..., proven=("paid",))` elle
refuse cet état à tout appelant de `todo.step`. L'historique de l'élément montre alors le compte,
l'extrait, la ligne, la date et le montant. Le même extrait une deuxième fois ne change rien.

Un fichier CODA ne porte pas de signature. Qui peut déposer un fichier dans le dossier des
extraits peut faire paraître une facture payée. Réservez donc ce dossier à la liaison avec votre
banque, et nommez vos propres comptes (`accounts=`) : un extrait d'un autre compte est refusé.

## 4. Travailler par Chrome ou par le navigateur de Claude

Un navigateur ne peut pas ouvrir un canal Volmandaat, et une page ne doit détenir ni clé ni droit. Le
**bureau** (`volmandaat desk`) tourne sur votre propre ordinateur, garde le canal chiffré habituel vers
la porte, et n'écoute que sur l'adresse locale 127.0.0.1.

Pour un assistant dans Chrome ou dans le navigateur de Claude, une seule requête suffit, sans passer
d'un écran à l'autre. La page montre ce qui attend et a une case pour envoyer un message. Un plan
(SPEC §15.1) fait toute une série en un message :

```json
{"v":1,"op":"call","to":"axl.plan","args":{"steps":[
  {"to":"inv.list","args":{"only":"clean"},"as":"inv"},
  {"to":"todo.add","each":"@inv.items","args":{"key":"@item.key","what":"@item.nr","due":"@item.due","data":"@item"}},
  {"to":"inv.list","args":{"only":"flagged"},"as":"bad"}],
 "return":{"read":"@inv.count","flagged":"@bad.items"}}}
```

Ce qui garde cela sûr :

- Le bureau n'écoute que sur cet ordinateur, et son adresse contient un secret renouvelé à chaque
  démarrage.
- Une requête venant d'un autre site est refusée et son contenu n'est pas regardé (`Host`, `Origin`
  et `Sec-Fetch-Site` sont vérifiés, et le bureau n'accorde jamais rien à une autre origine).
- La page ne voit jamais le droit. Le bureau l'ajoute.
- Le bureau ne peut faire que ce que son droit permet. La porte garde les limites, les budgets et la
  seconde signature ([certainty.md](certainty.md), en anglais), même si une page a persuadé
  l'assistant de quelque chose.

Cela marche aussi sans navigateur. La même porte apparaît dans Claude comme des outils ordinaires
par le [pont MCP](mcp-bridge.md) (en anglais).

## Mesuré

Tous les chiffres viennent de la suite de tests (`python/tests/test_office.py`, `test_bank.py` et les scénarios 31 et 32
de [scenarios.md](scenarios.md)). Les services derrière sont simulés.

| Quoi | Mesuré |
| --- | --- |
| Une facture électronique de 5 624 octets de XML, comme enregistrement pour le modèle | 690 octets |
| Lire et recalculer cette facture | bien moins d'un centième de seconde |
| 42 factures électroniques (146 398 octets de XML) : lues, recalculées, 40 comptabilisées, 2 retenues | 2 messages, 2 307 octets vers et depuis l'assistant, une répétition comprise |
| Le passage à la session du lendemain (5 premiers éléments sur 40, avec le nombre par état) | 900 octets |
| Un extrait de 1 000 paiements (260 520 octets) : lu et recalculé | moins d'une demi-seconde |
| Solder ces 1 000 paiements sur la liste | 1 message, 393 octets vers et depuis l'assistant |
| Un extrait de 44 mouvements (11 830 octets) : 37 factures soldées, 4 paiements retenus pour une personne | 1 message, 1 059 octets |

## Sur votre propre porte

```python
from volmandaat.bank import add_bank_tools
from volmandaat.bridge import ToolHost
from volmandaat.followup import INVOICE_FLOW, Worklist, add_followup_tools
from volmandaat.invoice import add_invoice_tools

porte = ToolHost(cle_de_la_porte, cle_publique_du_proprietaire, state="etat")
liste = Worklist("suivi.jsonl", flow=INVOICE_FLOW, proven=("paid",))   # ou votre propre ordre
add_invoice_tools(porte, inbox="peppol-in", work=liste)     # inv.read, inv.check, inv.list
add_followup_tools(porte, liste)                            # todo.add, todo.step, todo.open, todo.get
add_bank_tools(porte, "coda-in", liste, accounts=("BE35310123456737",))   # bank.read, bank.list, bank.settle
```

Le bureau pour le navigateur, vers une porte sur le réseau :

```sh
python -m volmandaat desk --peer livres=192.168.1.20:7000@<clé de la porte> --key moi.key --token livres=droit.tok --lang fr
```

Comptabiliser et payer restent des outils de votre propre comptabilité. Faites en sorte qu'ils
n'acceptent que la clé de l'élément et prennent le montant, le compte et la référence dans
l'enregistrement vérifié. Un assistant ne peut alors pas les changer. Le scénario 31 fait ainsi.

## Limites

- Volmandaat ne reconnaît pas le texte dans les images. Ce n'est ni un point d'accès Peppol, ni un
  logiciel comptable.
- La porte ne paie pas et n'écrit pas de fichier de paiement. Elle lit CODA. L'extrait XML
  (CAMT.053) n'est pas encore lu. Le lecteur suit la structure publiée. Nous ne l'avons essayé que
  sur des fichiers d'exemple, pas encore sur ceux d'une vraie banque.
- Ceci n'est pas un conseil fiscal ou juridique. Les contrôles sont du calcul. C'est vous qui
  décidez d'accepter ou de déduire une facture.
- Le bureau ne fonctionne que sur le même ordinateur. Volmandaat dans la page elle-même figure sur
  la [feuille de route](wiki/Roadmap.md) (étape 4, en anglais). Des programmes atteignent un serveur par
  un [WebSocket](websocket.md) (en anglais).
- Les sites existants sans porte Volmandaat demandent toujours des clics.
- Le fichier de suivi n'est pas signé. Une session qui rend sa `mark` remarque une liste
  raccourcie. Une session sans `mark` ne le remarque pas.
- Testé dans Chromium piloté par un script. Pas encore essayé avec un assistant dans Chrome ou
  dans le navigateur de Claude sur une vraie porte.
