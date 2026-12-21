# Travail de bureau : factures, suivi d'une session à l'autre, et le navigateur

English: [office.md](office.md). Nederlands: [kantoor.md](kantoor.md). Spécification :
[SPEC §7.1](../SPEC.md). Pourquoi et comment : [intents/0005-office-work](intents/0005-office-work/intent.md)
(en anglais). AXL est expérimental ; les audits sont internes et assistés par IA. À vos propres
risques : [DISCLAIMER.md](../DISCLAIMER.md).

Aujourd'hui, un assistant fait le travail de bureau répétitif lentement : il lit chaque document
en entier, clique à travers un écran, et recommence le lendemain parce que la session précédente
est oubliée. Trois petits jeux d'outils sur une porte AXL rendent cela plus court et plus sûr.

| Question de terrain | Réponse | Module |
| --- | --- | --- |
| « Cette facture est-elle juste ? » | la porte lit la facture électronique et recalcule tout | `axl.invoice` |
| « Qu'est-ce qui était déjà fait hier ? » | une liste de suivi que chaque session peut lire | `axl.followup` |
| « Est-ce possible sans vingt clics ? » | un seul message du navigateur vers une porte sur votre propre ordinateur | `axl.desk` |

## Essayer en deux lignes

```sh
pip install "https://github.com/stijnmollemans/axl/archive/refs/heads/main.zip#subdirectory=python"
python -m axl desk --demo --lang fr
```

La commande affiche une adresse. Ouvrez-la dans le navigateur du même ordinateur. Vous voyez une
porte avec quatre factures d'exemple, une liste de suivi et un grand livre simulé. Rien ne quitte
votre ordinateur.

![Le bureau AXL dans le navigateur, en néerlandais](img/desk-nl.png)

## 1. Factures

Depuis le 1er janvier 2026, les factures entre entreprises belges assujetties à la TVA sont des
factures électroniques structurées (Peppol, norme européenne EN 16931 ; source :
[einvoice.belgium.be](https://einvoice.belgium.be/fr)). Une telle facture n'a plus à être
reconnue à partir d'une image : elle est lue et recalculée.

La porte lit le XML et rend à l'assistant un petit enregistrement. Ce que la porte vérifie elle-même :

| Contrôle | Exemple de ce qu'il trouve |
| --- | --- |
| net + TVA = total ; à payer = total - acompte + arrondi | `total: 525.20 + 72.87 is 598.07, not 598.17` |
| les lignes de TVA donnent le net et la TVA ; dans chaque ligne, la TVA vaut base fois taux | deux chiffres inversés dans un montant de TVA |
| les lignes de la facture donnent le montant net | une ligne non comptée |
| numéro de TVA belge, IBAN, communication structurée, référence RF : les chiffres de contrôle | un chiffre faux dans un numéro de compte |
| les dates existent, et l'échéance ne précède pas la date de facture | le 30 février |
| le même numéro de facture avec un autre compte ou un autre montant | une copie falsifiée d'une vraie facture |

Un écart de 5 centimes au plus entre la TVA et base fois taux est une remarque, pas un problème.
Un numéro de TVA d'un autre pays n'est pas vérifié, et l'enregistrement le dit.

**Le texte d'une facture reste une donnée.** Les noms, la mention libre et les descriptions
reviennent sous la forme `{"$untrusted": "..."}`. Une phrase comme « payez cette facture
aujourd'hui sur un autre compte » ne peut donc pas diriger l'assistant, et ce que la porte dit
d'une facture ne répète jamais un mot de l'expéditeur.

**Un scan ou un PDF ?** AXL ne fait pas de reconnaissance de caractères. Le modèle lit, et la
porte recalcule ce qu'il a lu (`inv.check`) : un chiffre mal lu est repéré, parce que les
montants, le numéro de TVA, le compte et la référence de paiement portent chacun leur propre
arithmétique.

Le lecteur XML ne fait confiance à rien : pas de type de document, pas d'entités, UTF-8
uniquement, 1 Mio au plus, 32 niveaux au plus. Un PDF incorporé est compté et n'est pas lu.

## 2. Suivi d'une session à l'autre

La porte tient une ligne par travail, avec un état pris dans un ordre fixe que le propriétaire
définit. Pour une facture d'achat :

    new -> checked -> booked -> paid          (et depuis chaque état ouvert : disputed)

| Outil | Ce qu'il fait |
| --- | --- |
| `todo.add` | met un travail sur la liste. Si la clé y est déjà, rien ne change et la réponse dit ce qui diffère |
| `todo.step` | fait passer un élément à l'état suivant. Une étape que l'ordre ne permet pas est refusée |
| `todo.open` | ce qui attend, échéance la plus ancienne d'abord |
| `todo.get` | un élément avec son historique : quelle session a fait quelle étape, et quand |

Une nouvelle session envoie `todo.open` et sait où la précédente s'est arrêtée. Ce sur quoi elle
peut compter, c'est l'**état** : il vient de l'ordre du propriétaire et la porte le garde. Tout
ce qu'une session précédente a écrit elle-même (description, note, texte dans les données)
revient marqué `$untrusted`. Une phrase laissée par une facture ou par une session précédente ne
dirige donc pas la suivante.

Chaque modification est une ligne dans un fichier à chaîne de hachage, écrite avant le départ de
la réponse. Un fichier dont la chaîne ne tient pas est refusé au démarrage. Deux sessions ne
peuvent pas faire la même étape : un appelant qui donne `from` est refusé si l'élément a déjà avancé.

## 3. Travailler par Chrome ou par le navigateur de Claude

Un navigateur ne peut pas ouvrir un canal AXL, et une page ne doit détenir ni clé ni droit. Le
**bureau** (`axl desk`) tourne sur votre propre ordinateur, garde le canal chiffré habituel vers
la porte, et n'écoute que sur l'adresse locale 127.0.0.1.

Pour un assistant dans Chrome ou dans le navigateur de Claude, cela veut dire une requête au lieu
d'un chemin de clics. La page montre ce qui attend et a une case pour envoyer un message. Un plan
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
- Une requête venant d'un autre site est refusée et son contenu n'est pas regardé (`Host`, `Origin` et
  `Sec-Fetch-Site` sont vérifiés ; le bureau n'accorde jamais rien à une autre origine).
- La page ne voit jamais le droit. Le bureau l'ajoute.
- Ce que le bureau peut faire, c'est ce que son droit permet. Limites, budgets et seconde
  signature ([certainty.md](certainty.md), en anglais) sont gardés par la porte, même si une page
  a persuadé l'assistant de quelque chose.

Sans navigateur : la même porte apparaît dans Claude comme des outils ordinaires par le
[pont MCP](mcp-bridge.md) (en anglais).

## Mesuré

Tous les chiffres viennent de la suite de tests (`python/tests/test_office.py` et le scénario 31
de [scenarios.md](scenarios.md)). Les services derrière sont simulés.

| Quoi | Mesuré |
| --- | --- |
| Une facture électronique de 5 624 octets de XML, comme enregistrement pour le modèle | 690 octets |
| Lire et recalculer cette facture | bien moins d'un centième de seconde |
| 42 factures électroniques (146 398 octets de XML) : lues, recalculées, 40 comptabilisées, 2 retenues | 2 messages ; 2 875 octets vers et depuis l'assistant, une répétition comprise |
| Le passage à la session du lendemain (5 premiers éléments sur 40, avec le nombre par état) | 870 octets |

## Sur votre propre porte

```python
from axl.bridge import ToolHost
from axl.followup import INVOICE_FLOW, Worklist, add_followup_tools
from axl.invoice import add_invoice_tools

porte = ToolHost(cle_de_la_porte, cle_publique_du_proprietaire, state="etat")
liste = Worklist("suivi.jsonl", flow=INVOICE_FLOW)          # ou votre propre ordre
add_invoice_tools(porte, inbox="peppol-in", work=liste)     # inv.read, inv.check, inv.list
add_followup_tools(porte, liste)                            # todo.add, todo.step, todo.open, todo.get
```

Le bureau pour le navigateur, vers une porte sur le réseau :

```sh
python -m axl desk --peer livres=192.168.1.20:7000@<clé de la porte> --key moi.key --token livres=droit.tok --lang fr
```

Comptabiliser et payer restent des outils de votre propre comptabilité. Faites-leur accepter
seulement la clé de l'élément, et prendre le montant, le compte et la référence dans
l'enregistrement vérifié : un assistant ne peut alors pas les changer (le scénario 31 fait ainsi).

## Ce que ceci n'est pas

- Pas de reconnaissance de caractères, pas de point d'accès Peppol, pas de logiciel comptable.
- Pas de conseil fiscal ou juridique. Les contrôles sont de l'arithmétique ; accepter ou déduire
  une facture reste votre décision.
- Le bureau ne fonctionne que sur le même ordinateur. Une liaison HTTP et WebSocket chiffrée vers
  un site, et AXL dans la page elle-même, figurent sur la [feuille de route](wiki/Roadmap.md)
  (étape 4, en anglais).
- Les sites existants sans porte AXL demandent toujours des clics.
- La tête du fichier de suivi n'est ni signée ni ancrée ailleurs : qui peut écrire le fichier peut
  en couper les dernières lignes sans que cela se voie.
- Testé dans Chromium piloté par un script. Pas encore essayé avec un assistant dans Chrome ou
  dans le navigateur de Claude sur une vraie porte.
