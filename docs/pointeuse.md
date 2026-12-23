# Une pointeuse que l'employé et l'employeur peuvent prouver tous les deux

English: [clock.md](clock.md). Nederlands: [klok.md](klok.md). Spécification :
[SPEC §5.10 et §5.12](../SPEC.md) (signature d'une personne, reçus). Pourquoi et comment :
[intents/0015-time-clock](intents/0015-time-clock/intent.md) (en anglais). Volmandaat est expérimental et ses
audits sont internes et assistés par IA. À vos propres risques : [DISCLAIMER.md](../DISCLAIMER.md).

Anne pointe à 08:55. Son téléphone signe ce pointage, la pointeuse signe ce qu'elle a noté, et les deux
gardent le résultat. En cas de désaccord sur les heures un an plus tard, Anne et son employeur ont les
mêmes enregistrements signés. Toute personne qui a la clé publique de la pointeuse peut les vérifier.

| Qui | Avec cette pointeuse |
| --- | --- |
| L'employé | garde chaque pointage en moins de 700 octets, avec les deux signatures, et peut recompter la feuille du mois |
| L'employeur | peut montrer que l'employé a signé chaque pointage et chaque correction, et quel responsable a accepté |
| Le bureau de paie | reçoit des minutes signées par personne et par jour, sans voir les heures de la journée |
| Un inspecteur | vérifie les heures d'une personne sans voir celles des autres |

## Essayer

```sh
pip install "https://github.com/stijnmollemans/volmandaat/archive/refs/heads/main.zip#subdirectory=python"
python -m volmandaat clock demo --lang fr
```

```
Le téléphone d'Anne signe chaque pointage, la pointeuse signe ce qu'elle a noté, et Anne garde les deux :
  2026-12-21 08:55  arrivée
  2026-12-21 12:30  pause
  2026-12-21 13:00  retour
  2026-12-21 17:05  départ
  685 octets par pointage, à vérifier avec la clé publique de la pointeuse et rien d'autre

L'employeur, qui détient la clé de la pointeuse, déplace son début d'un quart d'heure : refusé
  (ce qu'Anne a signé vaut pour un autre moment)

Mardi elle a oublié de pointer en partant. Mercredi elle signe les heures réelles, et le responsable accepte :
  2026-12-22 08:58  arrivée
  2026-12-23 08:50  demande pour le 2026-12-22: 08:58-12:30, 13:00-17:00 ("oubli de pointage")
  2026-12-23 08:50  demande 6 acceptée

Le bureau de paie reçoit des minutes par jour, et aucune heure de la journée :
HEURES 2026-12  BE0123456749 C1  (2027-01-04 09:00)
  17               total 15:12   21: 7:40  22: 7:32
```

Toute la démonstration tourne sur votre ordinateur. Pour vérifier un enregistrement ou une feuille que vous
avez reçus : `python -m volmandaat clock check <forme signée> --key <clé de la pointeuse> --lang fr`.

## Comment ça marche

1. **Deux signatures sur chaque pointage.** La clé de l'employé signe le pointage et l'enregistrement
   précédent. La pointeuse vérifie cela et signe sa réponse. La pointeuse et sa clé sont à l'employeur,
   mais il ne peut pas signer à la place de l'employé.
2. **Rien ne disparaît au milieu.** Chaque enregistrement nomme le précédent, et l'employé a signé ce nom.
   Si quelqu'un enlève un mardi et renumérote le reste, la vérification s'arrête là.
3. **Un oubli se corrige à deux.** L'employé signe les heures réelles, avec une raison. Un responsable signe
   oui ou non. Les pointages restent dans le livre, comme une demande restée sans réponse. Personne ne
   décide de ses propres heures. Un assistant peut rédiger la demande, et l'employé la signe alors
   [sur son propre écran](personne.md).
4. **La feuille pour la paie** donne les jours passés avec les minutes de chacun. Elle dit quels jours sont
   incomplets et lesquels attendent une réponse. `sheet_changes` compare deux feuilles d'un mois et montre
   ce qui a changé après le paiement des salaires.
5. **Ce qu'il faut regarder.** La pointeuse signale moins de 11 heures entre deux jours, plus de 6 heures
   sans pause d'un quart d'heure et un service sans fin. Une personne juge, car la loi a des exceptions.

Les heures comptent pour le jour où le service a commencé, à l'heure belge, aussi les nuits où l'heure
change. Les pauses ne sont pas comptées. Un service de plus de 14 heures est considéré comme oublié et reste
ouvert jusqu'à sa correction.

## Qui peut faire quoi

Chaque groupe d'opérations est un droit à part (SPEC §5.2), signé par le propriétaire et vérifié par la
pointeuse.

| Opérations | Pour | Ce qu'elles font |
| --- | --- | --- |
| `clock.punch`, `clock.ask`, `clock.mine`, `clock.sheet` | l'employé | pointer, demander une correction, reprendre ses enregistrements et son mois |
| `clock.punch` seulement | un appareil à l'entrée | transmet les pointages que les employés ont signés |
| `staff.now`, `staff.asked`, `staff.decide` | le responsable | voir qui travaille, lire les demandes, décider avec une signature |
| `pay.sheet` | le bureau de paie | reprendre les minutes par jour d'un mois |
| `view.staff`, `view.book`, `view.flags` | un inspecteur, tant que son droit court | lire les enregistrements, une personne à la fois |

Dans la semaine testée, douze personnes pointent 287 fois sur un seul appareil. Le bureau de paie reprend la
semaine en un message, 1 418 octets aller et retour.

## Dans votre programme

```python
from volmandaat.clock import Clock, Mine, add_clock_tools, signed, verify_series, verify_sheet

clock = Clock("BE0123456749", "C1-2027", key=device.public, staff={"17": ann.public},
              managers=[boss.public], path="clock.book")
add_clock_tools(host, clock)

mine = Mine(ann, clock_key, path="my-hours")          # sur le téléphone d'Anne
args = mine.punch("in")                               # à envoyer avec clock.punch et meta.rcpt
mine.take(reply["res"], reply["meta"]["rcpt"])        # vérifie la réponse et la garde

args = signed(boss, "staff.decide", {"id": "17", "nr": 6, "yes": True}, clock_key)

verify_series(forms, clock_key)                       # heures par jour, corrections, qui a décidé, points d'attention
verify_sheet(sheet, clock_key, forms)                 # la feuille correspond-elle à ces enregistrements ?
```

## Les règles en Belgique

Lu le 22 décembre 2026. Vérifiez la situation actuelle avant de vous y fier.

- **Temps partiel, en vigueur.** Les écarts par rapport à l'horaire figurent dans un document, ou dans un
  système de suivi du temps qui note, par travailleur et par jour, le début et la fin du travail et des
  pauses. Il est conservé cinq ans, et le travailleur et l'inspection peuvent le consulter.
- **Tout le monde, pas encore en vigueur.** Un avant-projet de loi demande un enregistrement objectif et
  fiable du temps de travail, prévu pour le 1er janvier 2027 avec une transition jusqu'au 31 mars 2027. Le
  Conseil national du travail était divisé le 30 septembre 2026 (avis n° 2.499), et le 9 décembre aucun
  projet n'était déposé à la Chambre. Un secrétariat social écrivait le 26 novembre que la date n'est
  probablement pas tenable.
- **Repos.** Onze heures de suite entre deux jours de travail, et une pause après six heures (loi sur le
  travail du 16 mars 1971, articles 38ter et 38quater). Les deux ont des exceptions.

Aucun juriste ni service d'inspection n'a évalué ce module par rapport à ces règles.

## Ce que font les autres

Lu le 22 décembre 2026, sur des pages publiques.

| Produit | Ce qu'il fait | Ce que ses pages ne décrivent pas |
| --- | --- | --- |
| Beebole, Protime, Odoo, Shiftbase, TimeChimp, Kelio, Clockify (une comparaison pour la Belgique) | planning, congés, rapports, lien avec la paie, approbation, parfois un journal des modifications. En avance comme produits finis | une signature ou une preuve que l'employé garde |
| Clockify, ClockIt et Timeero pour assistants IA (MCP) | un assistant lit les heures, et peut chez certains les modifier ou les approuver. En avance par leur diffusion | une signature de l'employé ou du responsable sur une modification précise |
| HashTime | place une empreinte de ses propres heures sur une blockchain. En avance pour la preuve publique du moment | une confirmation par l'employeur |
| VeriDoc timesheets | place une empreinte de la feuille d'heures sur une blockchain, avec un code QR | la signature de l'employé sur une correction |
| OpenClockWork | une chaîne signée d'enregistrements, pour un contrôle par les RH. Le plus proche, et en avance avec une application qui fonctionne | un reçu pour l'employé, un lien avec la paie |

Nous n'avons pas trouvé de pointeuse où l'employé et l'employeur signent tous les deux chaque pointage,
signent tous les deux une correction, et où la paie ne voit que des minutes.

## Limites

- Une clé n'est pas une personne. Qui a le téléphone d'Anne peut pointer avec. L'enregistrement ne contient
  volontairement ni lieu, ni photo, ni empreinte digitale.
- L'employeur peut toujours refuser de noter un pointage, couper la fin d'une série, ou omettre une décision
  que le téléphone n'a pas encore reprise. La copie de l'employé montre quels derniers enregistrements
  manquent.
- Une signature laisse quelques minutes : qui a la clé de la pointeuse peut avancer un pointage de dix minutes
  ou le retarder de cinq. La copie de l'employé montre alors deux enregistrements sous un même numéro.
- Un téléphone doit connaître le dernier enregistrement avant de signer le suivant. Si une réponse s'est
  perdue, il la redemande d'abord avec `clock.mine`.
- Savoir si la clé qui a décidé est celle d'un responsable revient au lecteur : `verify_series` la donne.
- Au plus 150 numéros de personnel par pointeuse, y compris les personnes parties et les seconds téléphones.
  Commencez chaque année un nouveau livre sous un nouveau nom. L'ancien peut alors être supprimé une fois
  son délai passé.
- Cela fonctionne avec Python sur un ordinateur. Rien n'a été essayé sur un vrai terminal ou un téléphone, et
  ce n'est pas dans le noyau C. Relire une année de dix personnes (environ 8 800 enregistrements) prend
  quelques secondes au démarrage.
- Ce n'est pas un programme de paie et il ne donne pas de conseil juridique. Le paiement des pauses et le coût
  des heures supplémentaires relèvent du règlement de travail et du bureau de paie.

## Sources

- Temps partiel et suivi du temps, SPF Emploi (en néerlandais) :
  https://werk.belgie.be/nl/themas/arbeidsreglementering/deeltijdse-arbeid/toezicht-op-de-prestaties-van-de-deeltijdse
- Temps de repos, même service : https://werk.belgie.be/nl/themas/arbeidsreglementering/arbeidsduur-en-rusttijden/rusttijden
- Le projet pour 2027 : https://checkingoapp.com/be/nl/tijdsregistratie-verplicht-2027 et
  https://pointon.be/nl/blog/verplichte-tijdregistratie-belgie-2027
- Comparaison de sept produits : https://beebole.com/blog/verplichte-tijdsregistratie-belgie
- Pour assistants IA : https://clockify.me/help/integrations-and-add-ons/use-clockify-mcp-server-to-connect-to-ai-agent,
  https://get.clockit.io/features/mcp-server et https://timeero.com/post/timeero-mcp-server
- HashTime : https://apps.apple.com/us/app/hashtime/id6756709105
- VeriDoc : https://veridocglobal.com/use-cases/timesheets/
- OpenClockWork : https://github.com/patrickschiller/openclockwork

Volmandaat a été conçu par Stijn Mollemans. Voir [NOTICE](../NOTICE).
