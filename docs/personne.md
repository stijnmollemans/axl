# Répondre à ce qu'un assistant demande

English: [person.md](person.md). Nederlands: [persoon.md](persoon.md). Spécification :
[SPEC §7.2](../SPEC.md). Pourquoi : [intention 0008](intents/0008-the-person-decides/intent.md).
Expérimental en 1.0 : cela peut encore changer. Les audits sont internes et assistés par IA. À vos propres risques :
[DISCLAIMER.md](../DISCLAIMER.md).

Un assistant peut faire beaucoup de choses seul. Pour le reste il doit vous demander, et l'appareil
attend votre signature. La question arrive sur une page de votre propre ordinateur.

```sh
pip install "https://github.com/stijnmollemans/axl/archive/refs/heads/main.zip#subdirectory=python"
python -m volmandaat person demo --lang fr
```

Ouvrez l'adresse affichée. Un assistant veut fixer une remise et faire un paiement. La banque et le
rayon sont simulés. Les clés, le canal et votre signature sont réels.

![Une question à l'écran](img/person-fr.png)

## Ce que vous pouvez répondre

| Vous dites | Ce qui se passe |
| --- | --- |
| **Oui** | Vous signez exactement cette action, valable dix minutes et une seule fois |
| **Oui, avec ma modification** | Vous tapez 25 au lieu de 40. L'appareil fait 25 et l'assistant l'apprend |
| **Non**, avec une raison si vous voulez | Rien ne se passe. Le non est signé lui aussi |
| Rien | Rien ne se passe. La question expire |

## Ce que l'écran fait pour vous

- **Vous voyez l'action elle-même**, avec chaque valeur. La raison donnée par l'assistant est à part,
  avec la mention qu'elle n'est pas vérifiée.
- **Ce qui est nouveau se voit** : un nom jamais approuvé, un montant plus élevé que jamais, un texte
  avec des caractères cachés ou des lettres d'un autre alphabet.
- **Un nouveau numéro de compte, vous le comparez vous-même.** Ses quatre derniers caractères sont
  cachés. Vous les tapez depuis votre dossier ou votre contrat, jamais depuis le message. Dans le
  scénario, la fausse facture échoue à cet endroit.
- **Vous fixez le nombre de questions.** Après 40 questions, par exemple, le droit de demander prend
  fin. Un assistant ne peut pas le transmettre à un autre.
- **Arrêter** refuse toute question d'un assistant, retient un oui qu'il n'avait pas encore reçu et
  retire les droits que vous lui avez donnés, sur les appareils mêmes.
- **Un clic répond à une seule question.** Quand une question se ferme et que la suivante remonte, ses
  boutons attendent une seconde.
- **Un aperçu de la journée** : ce qui a été demandé, vos réponses et la rapidité de vos oui.

## Votre propre écran

1. Créez une clé : `python -m volmandaat.bridge keygen moi.key`. Son `ed25519_pub` est la personne qui décide.
2. Donnez à l'assistant un droit qui demande votre signature :
   `python -m volmandaat.bridge issue --owner moi.key --holder <assistant> --rsc <appareil> --target bank.pay --approver <vous> --free eur=0:500`.
   Un collègue qui peut signer en votre absence : `--deputy <clé>`, trois au maximum. Si deux personnes
   doivent signer : `--signatures 2`. Le logiciel de l'assistant demande alors à l'une puis à l'autre et
   s'arrête au premier non.
3. Écrivez `person.json` :

```json
{"key": "moi.key", "listen": "127.0.0.1:7420", "lang": "fr",
 "assistants": {"Claude": "<clé>"},
 "devices": {"Banque": {"key": "<clé>", "address": "bank.local:7400"}},
 "rights": [{"assistant": "Claude", "device": "Banque", "token": "bank.tok"}],
 "phrases": {"bank.pay": "Payer {eur} euros à {to_name}, compte {iban}"}}
```

4. Laissez-le demander : `python -m volmandaat person allow --config person.json --assistant Claude --questions 40 --days 7`
   donne deux droits, l'un pour demander, l'autre pour recevoir les réponses.
5. Démarrez : `python -m volmandaat person run --config person.json`.

**Avec Claude ou un autre client MCP**, c'est le pont qui pose la question. Ajoutez votre écran et
nommez-le :
`python -m volmandaat.bridge serve-mcp ... --peer moi=127.0.0.1:7420@<vous> --token moi=demande.tok --token moi=reponse.tok --person moi`.
Claude fait un seul appel ordinaire. Il apprend le résultat et ne détient jamais de signature. S'il
vous faut plus de 50 secondes, il apprend que la question attend. S'il refait le même appel plus
tard, la question reprend.

En Python, `volmandaat.person.signed_call` fait la même chose pour votre propre agent.

## Ce que l'écran ne fait pas

- **Il ne protège pas un ordinateur contrôlé par quelqu'un d'autre.** Qui peut lire `moi.key` peut
  signer. Placez l'écran sur un ordinateur ou un compte hors de portée de l'assistant.
- Il ne voit pas où vous avez cherché le numéro. Recopié du même faux courriel, il correspondra.
  Un assistant peut aussi glisser un indice dans une valeur visible (« finit par 67, puis 69 »).
- Votre non ne lie pas votre suppléant. Les deux réponses figurent dans les journaux.
- Une question, une action. Pas encore d'application pour téléphone ni d'avis hors de la page.
- Le journal sur votre ordinateur contient ce que vous avez approuvé, noms et montants compris.
  Gardez-le aussi soigneusement que vos autres papiers.
- L'écran a été testé par des scripts, pas encore avec des personnes au travail.
