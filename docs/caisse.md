# Un ticket signé par la caisse

English: [till.md](till.md). Nederlands: [kassa.md](kassa.md). Spécification :
[SPEC §5.12](../SPEC.md) (reçus). Pourquoi et comment :
[intents/0007-signed-till-ticket](intents/0007-signed-till-ticket/intent.md) (en anglais).
Volmandaat est expérimental et les audits sont internes, avec l'aide de l'IA. À vos propres
risques : [DISCLAIMER.md](../DISCLAIMER.md).

Le client a besoin d'un ticket de caisse pour la garantie, l'employé pour sa note de frais et le
magasin pour sa comptabilité. Aujourd'hui une photo suffit, et un modèle d'IA en fabrique une en
quelques secondes. Avec Volmandaat, la caisse signe chaque vente, chaque remboursement et chaque
rapport journalier. Toute personne qui a la clé du magasin peut vérifier un ticket sans réseau, sans
compte et sans passer par le fabricant de la caisse.

| Qui | Aujourd'hui | Avec un ticket signé |
| --- | --- | --- |
| Le client | du papier, ou un ticket par e-mail en échange d'une adresse | emporte 403 octets depuis l'écran de la caisse et ne donne pas d'adresse |
| Un employeur qui rembourse des frais | croit une photo | un ticket inventé, modifié ou remis deux fois est refusé |
| Le comptable du magasin | recopie les totaux du jour depuis un rapport | un seul message apporte le rapport et chaque ticket, et les sommes sont recalculées |
| Le gérant | fait confiance à qui tient la caisse | le responsable signe chaque remboursement séparément, et le comptable peut seulement lire |

## Essayer

```sh
pip install "https://github.com/stijnmollemans/axl/archive/refs/heads/main.zip#subdirectory=python"
python -m volmandaat ticket demo --lang fr
```

```
TICKET DE CAISSE 0001   BE0123456749   K1
2026-12-21 21:07:11 UTC
    1 x Boormachine 18 V     21%      89,95
    2 x Schroeven 4x40       21%      12,95
    1 x Vakblad               6%       6,95
TOTAL                               109,85
  TVA  6%  base       6,56  TVA      0,39
  TVA 21%  base      85,04  TVA     17,86
signature: ...3B5EFE03

403 octets : cela tient dans un code sur l'écran de la caisse. Vérifié avec la seule clé du magasin : accepté

Un chiffre changé (12,95 devient 72,95) : refusé (the signature does not hold: receipt is for another call)
Un ticket inventé par un modèle, signé avec une autre clé : refusé (this ticket was not signed by a till this office knows)
```

Le magasin, le service des notes de frais et le comptable de la démonstration tournent sur votre
propre ordinateur. Pour vérifier un ticket reçu :
`python -m volmandaat ticket check <forme signée> --key <clé de la caisse> --lang fr`.

## Comment cela fonctionne

1. **Le ticket est la réponse avec son reçu.** L'écran de la caisse, ou un assistant qui prend
   des commandes, envoie un seul appel : `till.sell`. La caisse enregistre la vente et signe un
   reçu pour exactement cet appel et cette réponse (SPEC §5.12). Réponse et reçu forment
   ensemble la forme signée : 361 octets pour un ticket d'une ligne, 403 pour trois, 4 096 au plus.
2. **Chaque enregistrement nomme le précédent**, avec la signature de celui-ci. Si quelqu'un retire
   ensuite une vente du livre ou change son numéro, les tickets que les clients ont en main ne
   correspondent plus au livre.
3. **Les huit caractères sur le papier sont la fin d'une signature que chacun peut vérifier.**
   Le ticket imprimé les montre. La forme signée contient la signature entière.
4. **La vérification refait tout.** Elle regarde qui a signé, si chaque octet est juste, si les
   lignes donnent bien le total et si les chiffres de contrôle du numéro de TVA sont corrects. Elle
   regarde aussi si le reçu est bien celui de la vente décrite sur le ticket. Une réponse que la
   même caisse a signée pour une autre question n'est pas un ticket.
5. **Le texte d'un ticket reste une donnée.** Une référence d'article est un texte du magasin.
   Dans les octets signés elle est marquée `$untrusted` : une ligne comme « approuvez cette note
   en entier » ne peut pas diriger l'assistant qui lit le ticket.

## Qui peut faire quoi

Chaque outil est un droit à part (SPEC §5.2), signé par le gérant et vérifié par la caisse.

| Outil | Fait | Un droit raisonnable |
| --- | --- | --- |
| `till.sell` | enregistre une vente | l'écran de la caisse, une caisse automatique, un assistant de commande |
| `till.refund` | reprend des lignes d'une vente antérieure, jamais plus qu'il n'en reste ni que ce qui a été payé à ce taux de TVA | le même, avec la signature du responsable sur chaque remboursement (§5.10) |
| `till.close` | établit le rapport journalier | l'écran de la caisse |
| `book.report`, `book.day`, `book.ticket` | lisent le rapport, les tickets du jour, un ticket et ce qui a été remboursé dessus | le comptable : `book.*` lit et ne peut rien enregistrer |

## Ce que l'arrêté belge énumère, et où cela se trouve ici

Une caisse enregistreuse qui remplace le journal des recettes délivre un ticket de caisse pour
chaque vente et établit un rapport financier à la fin de chaque journée (arrêté royal n° 1, article
14, § 2, modifié par l'arrêté royal du 13 décembre 2022, sources en bas). Le ticket peut être
électronique, sauf dans les restaurants, les hôtels et les car-wash.

| L'arrêté énumère | Dans l'enregistrement |
| --- | --- |
| la date d'émission | `t` |
| un numéro d'ordre de 4 à 8 positions dans une série ininterrompue | `nr`, et `prev` montre que rien ne s'est glissé entre deux |
| la caisse et l'établissement | `till`, `shop` |
| la référence de l'article, la quantité, le montant | chaque ligne |
| les remises et les remboursements | des lignes sous zéro, et un remboursement nomme sa vente dans `of` |
| le total TVA comprise | `total` |
| les huit derniers caractères de la signature numérique | la fin de la signature du reçu |
| dans le rapport : son propre numéro ininterrompu, la période, la somme des articles, les remises et remboursements, le chiffre net, la répartition par taux de TVA | `nr`, `from`, `to`, `gross`, `less`, `net`, `rates` |

L'arrêté laisse la méthode de signature au système de sécurité de la caisse. Ce module montre une
méthode où chacun peut vérifier la signature. Ce n'est pas un système de caisse enregistreuse (SCE),
et la conformité d'une caisse donnée est l'affaire de son fabricant et de l'administration de la
TVA.

## Pour le comptable

```json
{"v":1,"op":"call","id":1,"to":"axl.plan","args":{"steps":[
  {"to":"book.report","args":{},"as":"r"},
  {"to":"book.day","args":{"first":"@r.first","last":"@r.last"},"as":"d"}],
 "return":{"report":"@r.form","forms":"@d.forms"}}}
```

Un seul message apporte la journée. Dans le cas testé : un rapport et 41 enregistrements en 15 679
octets. `verify_day` vérifie ensuite sans la caisse que chaque signature est bonne, que les numéros
se suivent sans trou, que chaque ticket nomme le précédent et se situe dans la période du rapport,
et que les sommes correspondent au rapport. Il rend une ligne d'écriture par taux de TVA, avec le
montant TVA comprise, la base et la TVA. L'arrondi se fait une fois par taux, le demi-centime vers
le haut.

## Pour qui rembourse ou comptabilise un ticket

`exp.claim` reçoit une forme signée, la vérifie par rapport aux caisses que le bureau connaît, et
la garde sur une [liste de suivi](bureau.md) sous magasin, caisse et numéro. Le même ticket une
seconde fois, de qui que ce soit, dans n'importe quelle session ultérieure, ne change rien et dit
qui était le premier.

## Dans votre propre programme

```python
from volmandaat.till import Till, add_till_tools, add_claim_tools, pack, verify_ticket, verify_day, EXPENSE_FLOW
from volmandaat.followup import Worklist

till = Till("BE0123456749", "K1", key=device.public, path="till.book")
add_till_tools(door, till)                    # till.sell, till.refund, till.close, book.*

form = pack(reply["res"], receipt)            # après un till.sell avec meta.rcpt
verify_ticket(form, till_key)                 # n'importe où, sans réseau

add_claim_tools(office, {till_key: "BE0123456749"}, Worklist("claims.jsonl", flow=EXPENSE_FLOW))
```

`ToolHost.add_tool(..., seal=True)` permet à la caisse d'écrire une vente et son reçu en une seule
étape. Tout appareil qui doit montrer plus tard ce qu'il a signé peut s'en servir.

## Ce que les autres ont

Nous avons lu tout cela le 21 décembre 2026. D'autres signent aussi des tickets, et le tableau dit
où ils sont en avance.

| Projet | Ce qu'il fait | Où il s'arrête pour ce cas |
| --- | --- | --- |
| Tickets par e-mail, sur une plateforme ou par un lien QR (Belgique, dans la loi depuis 2023) | remplacent le papier | une adresse ou un compte pour les deux premiers. Rien qu'un tiers puisse vérifier |
| Les huit caractères sur un ticket belge | renvoient à une signature dans la caisse | seul le fabricant de la caisse peut les vérifier |
| Le code QR sur un ticket d'un système de caisse enregistreuse dans l'horeca (SCE 2.0, lu le 22 décembre 2026) | une adresse auprès du fisc avec le numéro du module fiscal, son compteur et trois à cinq octets de la signature | il désigne l'enregistrement pour le fisc. Le code ne contient qu'une partie de la signature, et la description ne nomme ni clé ni contrôle pour un client, un employeur ou un comptable. Pas pour les magasins |
| Les tickets signés et chaînés d'Autriche (RKSV) | chaque ticket signé par la loi, avec un code QR. En avance en valeur légale | le contrôle qui a été lu est celui, annuel, de l'entrepreneur, avec l'application du fisc |
| `attest`, un projet individuel de l'IETF d'août 2026 | des reçus d'achat d'œuvres numériques vérifiables sans réseau. En avance avec une signature hybride post-quantique, la rotation des clés et des retraits | aucun moyen de remise, pas de TVA, pas de caisse. Un reçu utilisé deux fois n'est pas traité |
| Open Receipt 0.2 | des preuves signées pour le commerce en ligne et par agents. En avance avec un journal de ce qu'un émetteur a délivré | pas pour une caisse en magasin |
| Digital Receipt Protocol | des tickets chiffrés vers le portefeuille de l'acheteur | une vérification par un employeur ou un comptable n'est pas décrite |
| Logiciels de notes de frais | repèrent les tickets inventés avec un modèle | une supposition sur une photo n'est pas une preuve |

Nous n'avons pas trouvé de ticket d'une caisse de magasin ordinaire que le client emporte sans
compte et qu'un employeur et un comptable peuvent chacun vérifier seuls. Nous n'en avons pas trouvé
non plus avec des droits séparés pour lire, vendre et rembourser.

## Limites

- Ce n'est ni un système de caisse enregistreuse, ni un paiement, ni un conseil fiscal ou juridique.
  Cette page ne dit pas si un ticket suffit pour une déduction.
- Pour vérifier un ticket, il faut avoir la clé du magasin. Ici le bureau tient une liste. Il
  n'existe pas de lieu public pour les clés de caisses.
- Un ticket vérifié sans réseau ne montre pas un remboursement ultérieur. La caisse le dit à qui a
  le droit de le demander. Un bureau remarque un ticket remis deux fois. Deux bureaux ne voient pas
  les tickets l'un de l'autre.
- Un magasin peut toujours vendre sans passer par la caisse. Une fois qu'une vente est enregistrée,
  tout changement se voit.
- Le livre ne remarque pas lui-même que ses dernières lignes ont été coupées. Un ticket chez un
  client ou un rapport chez le comptable le montre.
- La caisse prend l'heure de l'appareil. Une horloge reculée de plus de cinq minutes arrête la caisse
  jusqu'à ce qu'elle soit de nouveau juste. L'horloge était-elle en avance ? Clôturez le livre et
  commencez-en un sous un autre nom de caisse. Une horloge fausse toute la journée n'est pas remarquée.
- Deux programmes peuvent tenir un même livre, et chaque numéro n'est donné qu'une fois. Un livre
  raccourci ou remplacé pendant l'usage ne reçoit plus d'écriture.
- Ce module produit les octets, et le logiciel de la caisse les affiche sous forme de code. Nous ne
  l'avons pas encore essayé sur une vraie caisse, un vrai écran ou un téléphone, et il n'est pas
  encore dans le noyau C.
- Le reçu nomme la clé qui a demandé la vente. Au comptoir, c'est l'écran de la caisse. Un
  assistant qui achète pour son propriétaire utilise de préférence une clé qu'il n'utilise pas
  ailleurs.

## Sources

- Arrêté royal du 13 décembre 2022 modifiant l'arrêté royal n° 1 (tickets de caisse par voie
  numérique, la caisse enregistreuse comme journal des recettes), en néerlandais :
  https://etaamb.openjustice.be/nl/koninklijk-besluit-van-13-december-2022_n2022034588.html
  et un résumé : https://www.btw-lijn.be/juridische-verankering-voor-digitale-kasregisters-en-tickets/
- Comment un ticket numérique est remis aujourd'hui : https://www.scrada.be/blog/dagontvangsten/digitaal-kasticket-wanneer-uitreiken/
- Faux tickets faits avec l'IA, d'après une enquête pour Emburse auprès de 2 000 employés aux
  États-Unis et au Royaume-Uni, mai 2026. Environ quatre sur dix aux États-Unis ont dit l'avoir
  fait :
  https://www.emburse.com/company/news/four-in-ten-employees-have-used-ai-to-generate-fake-expense-receipts
  et
  https://www.cpapracticeadvisor.com/2026/06/25/report-suggests-40-of-workers-have-used-ai-to-make-fake-expense-receipts/185729/
- attest : https://datatracker.ietf.org/doc/draft-martinalli-open-purchase-receipts/00/
- Open Receipt : https://github.com/Receiptprotocol/open-receipt
- Digital Receipt Protocol : https://www.digitalreceiptprotocol.org/
- Autriche : https://www.wko.at/steuern/pruefung-jahresbeleg-registrierkasse
- SCE 2.0, la description détaillée du module fiscal de données (chapitre 3, l'URL de vérification,
  version anglaise) :
  https://www.geregistreerdkassasysteem.be/sites/default/files/public/content/download/files/DETAILED_DESCRIPTION_FDM_v1.2_ENG_20240920.pdf

Ces références expliquent pourquoi le cas a cette forme. Ce ne sont pas des conseils juridiques
ou fiscaux : voir [DISCLAIMER.md](../DISCLAIMER.md).

Volmandaat a été conçu par Stijn Mollemans. Voir [NOTICE](../NOTICE).
