# Mon bureau : travailler avec vos propres dossiers clients

[English](own-office.md) · [Nederlands](eigen-kantoor.md)

Dans l'[application](../app/README.md), vous trouvez « Mon bureau » à gauche. Vous y créez un dossier par
client et vous y glissez des factures électroniques et des extraits bancaires. Votre assistant les vérifie et
propose des écritures et des paiements. Vous approuvez ces propositions, puis un fichier est prêt pour votre
comptabilité ou votre banque.

Volmandaat est encore expérimental. Commencez avec un seul client et vérifiez les résultats. Ce qui n'est pas
encore possible figure à la fin.

## Pour commencer

1. Ouvrez l'application et choisissez « Mon bureau ».
2. Indiquez le nom, le numéro de TVA et le compte bancaire de votre client.
3. Importez vos fournisseurs depuis un fichier CSV de votre comptabilité. Il faut une colonne avec le numéro de
   TVA et une avec l'IBAN. Chaque compte de ce fichier est considéré comme vérifié par vous, relisez donc la
   liste avant.
4. Glissez des factures électroniques (`.xml`) et des extraits CODA (`.cod`) dans la fenêtre.

Sans liste, l'application retient la première facture de chaque fournisseur. Vous cherchez le compte dans un
contrat ou une facture plus ancienne et vous tapez ses quatre derniers chiffres.

## Ce qui est retenu

| Sur la facture | Ce que vous voyez |
| --- | --- |
| Le numéro de TVA d'un autre client | La facture est adressée à une autre entreprise |
| Un fournisseur absent de votre liste | Ce fournisseur n'est pas encore sur votre liste |
| Un nouveau compte d'un fournisseur connu | Ce compte n'est pas sur votre liste. Appelez le fournisseur à un numéro que vous aviez déjà |
| Une erreur dans un montant, la TVA ou un chiffre de contrôle | Le calcul, avec le bon montant |

Si vous avez vérifié une telle facture vous-même, vous pouvez quand même la faire comptabiliser. Elle ne peut
être payée que lorsque le compte est sur la liste.

## Approuver

Une proposition est une liste de 100 factures au plus. Vous décochez ce que vous ne voulez pas et vous
approuvez le reste en une fois. L'application vérifie alors chaque ligne de nouveau. Si quelque chose a changé
depuis la proposition, rien ne se passe et vous voyez de quelle facture il s'agit.

- Après une écriture, un fichier CSV est prêt, avec une ligne par taux de TVA. Vous l'importez dans votre
  comptabilité.
- Après un paiement, un fichier SEPA est prêt (`pain.001.001.09`). Vous le déposez auprès de votre banque et
  vous l'y signez. Volmandaat ne paie rien lui-même.
- Une facture est indiquée comme payée quand le paiement figure sur un extrait bancaire.

Si vous n'avez finalement pas envoyé un fichier de paiement à la banque, choisissez « retirer ». Vous pouvez
ensuite faire payer ces factures de nouveau. Une facture qui figure dans un fichier de paiement ne peut pas
aller dans un deuxième.

## Approuver sur votre téléphone

Vous pouvez lier un téléphone, un iPhone ou un Android.

1. Choisissez « Lier un téléphone » sur votre ordinateur et dirigez l'appareil photo du téléphone vers le code.
2. Appuyez sur « Lier » dans la page qui s'ouvre. Le téléphone crée une clé d'accès et affiche six chiffres.
3. Tapez ces chiffres sur votre ordinateur.

Une nouvelle proposition figure ensuite aussi sur cette page, avec toutes ses lignes. Vous décochez ce que vous ne
voulez pas et vous approuvez le reste avec votre empreinte, votre visage ou le code du téléphone. Votre ordinateur
vérifie chaque ligne de nouveau, comme pour le bouton dans la fenêtre. Le fichier pour votre banque ou votre
comptabilité est créé sur l'ordinateur.

- La fenêtre de Volmandaat doit rester ouverte. Si elle est fermée, votre réponse attend douze heures au plus.
- Pour recevoir un avis sur votre téléphone, installez l'application gratuite ntfy. La page explique comment. Cet
  avis ne contient ni noms ni montants.
- Les propositions passent chiffrées par le service public [ntfy.sh](https://ntfy.sh). Il voit votre adresse
  internet, le moment et la taille des envois, mais pas leur contenu. Si vous ne liez pas de téléphone, rien n'est
  envoyé.
- Téléphone perdu ? Choisissez « Retirer ce téléphone » dans la fenêtre. Il ne peut alors plus rien approuver.
- Un téléphone peut copier ses clés d'accès vers vos autres appareils, par exemple avec iCloud. Ceux-ci peuvent alors
  approuver aussi.

## Essayer auprès de votre banque

Nous n'avons pas de compte dans votre banque, vous faites donc cette partie vous-même. Elle coûte un centime au plus.

**Le fichier de paiement**

1. Choisissez « Créer le fichier de test » et indiquez un autre compte du même client. Le fichier s'appelle
   `trial-<date>-<heure>.xml` et contient un paiement de 0,01 euro.
2. Déposez-le dans votre banque en ligne, à l'endroit prévu pour les fichiers de paiement (SEPA, `pain.001`). Vérifiez que
   vous voyez un paiement, avec le bon nom, le bon compte et le bon jour.
3. Si c'est correct, votre banque accepte nos fichiers. Vous pouvez signer le paiement ou l'effacer.
4. Si la banque refuse le fichier, copiez le texte de l'erreur et
   [transmettez-le](https://github.com/stijnmollemans/axl/issues). Demandez à votre banque quelle version de
   `pain.001` elle accepte. La nôtre est `pain.001.001.09`.

**L'extrait de compte**

1. Demandez à votre banque ou à votre logiciel comptable un extrait en CODA (`.cod`) et glissez-le dans le dossier.
2. Sous « Extraits de compte lus », vous voyez le solde initial, le solde final et le nombre de mouvements. Mettez le PDF du
   même extrait à côté.
3. Si tout est égal, le fichier a été bien lu. Sinon, transmettez la raison affichée. Ne nous envoyez jamais le fichier
   lui-même, car il contient de vrais noms et de vrais comptes.

## Connecter Claude

Choisissez « Connecter Claude sur cet ordinateur » et relancez l'application Claude. Demandez par exemple :
« Vérifie les nouvelles factures du client 1 et propose les écritures. » L'application modifie le fichier de
réglages de Claude et garde l'ancien à côté.

Claude peut lire et vérifier des factures, et proposer des écritures et des paiements. Il ne peut pas approuver
une proposition, ajouter un client ni modifier la liste des fournisseurs. Aucune commande n'existe pour cela.
Vous pouvez aussi lui fermer un dossier.

Ce que Claude lit part vers Anthropic. Vérifiez si votre secret professionnel, le RGPD et vos accords avec le
client le permettent. Vous pouvez aussi préparer les écritures et les paiements sans assistant, en indiquant
vous-même le compte général.

Pour un autre programme qui connaît MCP, `volmandaat office config` affiche les réglages.

## Où tout se trouve

Les dossiers sont dans le dossier de l'application, sous Windows `%LOCALAPPDATA%\Volmandaat\office`. Ajoutez ce
dossier à votre sauvegarde. Vous recevez un avis pour une nouvelle proposition tant que la fenêtre est ouverte.

## Ce qui n'est pas encore possible

- Il n'y a pas encore de lien direct avec un logiciel comptable. Le CSV est un fichier général, et vous
  associez les colonnes dans votre logiciel.
- Nous avons essayé l'approbation dans un navigateur qui imite un téléphone, avec une copie du service ntfy sur notre propre
  ordinateur. Elle n'a pas encore été essayée sur un vrai téléphone. Un seul téléphone peut être lié à la fois.
- Celui qui contrôle notre site contrôle la page sur votre téléphone. Vérifiez donc encore le montant quand vous signez
  à la banque.
- Nous n'avons pas encore essayé CODA ni le fichier de paiement auprès d'une vraie banque. Le fichier de
  paiement est conforme au schéma officiel ISO 20022. Commencez par le fichier de test ci-dessus.
- Le fichier de paiement sert aux paiements en euros dans la zone SEPA.
- Un programme qui peut écrire dans le dossier du bureau peut aussi écrire une approbation ou lier un téléphone. Ne donnez donc pas
  accès à ce dossier à votre assistant. Votre signature à la banque reste le dernier contrôle.
- Aucune partie indépendante n'a encore audité la sécurité.

Pour les développeurs : `python/volmandaat/office.py`, `suppliers.py`, `sepa.py` et `phone.py`,
et les spécifications du [bureau](intents/0018-own-office/spec.md) et du
[téléphone](intents/0019-approve-on-the-phone/spec.md) (en anglais).
