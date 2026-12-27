# Pico : Volmandaat sur une puce 8 bits à quelques euros

*Aussi en [anglais](pico.md) et en [néerlandais](pico-vorm.md). Spécification :
[SPEC §5.7](../SPEC.md#57-pico-an-installed-key-instead-of-a-handshake). Mesuré dans un simulateur
et pas encore sur une vraie puce, et relu uniquement au sein du projet.*

Au début d'une connexion, tout autre appareil Volmandaat convient de clés fraîches par un calcul à
clé publique. Une puce 8 bits, du genre de celle d'un Arduino Uno ou d'un capteur bon marché, est
trop petite pour cela. Nous l'avons mesuré. Une étape prend 4,5 secondes, la vérification d'une
signature 6,1 secondes, et le code seul fait trois fois la mémoire de la puce. Sans Pico, une telle
puce a besoin d'un adaptateur à côté d'elle.

La même puce peut chiffrer et sceller un court message avec une clé partagée en 15 millisecondes.
Pico n'utilise que cela. Vous appairez la puce une seule fois avec sa passerelle, par un câble, et
la clé y est alors écrite. Ensuite, la puce parle Volmandaat elle-même.

## Ce à quoi vous renoncez

Lisez ceci d'abord. Pico est plus faible que tous les autres profils Volmandaat, et le tableau
montre où.

| | Tout autre appareil Volmandaat | Un appareil Pico |
| --- | --- | --- |
| **Si quelqu'un ouvre l'appareil et lit sa clé** | Il peut utiliser cet appareil à partir de ce moment. Ce qu'il a enregistré auparavant reste secret, car les clés de chaque session ont été jetées. | Il peut aussi lire **tout ce qu'il a jamais enregistré** de cet appareil, et tout ce qu'il enregistrera ensuite. C'est le prix principal. |
| **À qui l'appareil peut prouver qui il est** | À tout le monde, par une signature. | Seulement à sa propre passerelle, qui détient la même clé. |
| **Qui vérifie les droits** | L'appareil vérifie lui-même chaque droit signé. | La passerelle les vérifie. La puce obéit à qui détient sa clé, dans des limites fixées dans son propre programme. |
| **Paquets arrivés dans le désordre** | Acceptés dans une fenêtre. | Refusés. Pico est fait pour un seul saut : un câble ou une liaison radio. |

Ce qui ne change pas :

- Sans la clé, personne ne peut lire un paquet, le modifier ou rejouer un enregistrement. Un
  enregistrement d'hier n'ouvre rien aujourd'hui, même après une coupure de courant.
- Un inconnu qui envoie un paquet d'ouverture ne coupe rien.
- Un appareil ouvert n'expose que cet appareil, car chaque appareil a sa propre clé.
- Il n'y a aucun calcul à clé publique, donc rien ici qu'un ordinateur quantique puisse casser.
- Les droits, les limites signées, l'exécution unique et le journal fonctionnent comme partout dans
  Volmandaat. Ils se trouvent dans la passerelle.

**Utilisez Pico** pour une puce qui ne peut rien faire de plus fort et qui mesure ou commute quelque
chose de petit. Personne ne doit avoir beaucoup à gagner en l'ouvrant au fer à souder. C'est le cas
d'un thermomètre de congélateur, d'un contact de porte, d'une pompe ou d'une lampe.

**N'utilisez pas Pico** pour un microcontrôleur 32 bits, car il doit utiliser le profil Nano. Ne
l'utilisez pas non plus si des enregistrements doivent rester secrets pendant des années même en cas
de vol, ou si l'appareil doit prouver son identité à d'autres.

## Comment cela fonctionne

Vous appairez l'appareil une seule fois, par un câble sur l'établi. La passerelle produit 32 octets
aléatoires (la clé) et 8 octets aléatoires (une étiquette, non secrète) et écrit les deux dans
l'appareil.

Une session coûte ensuite deux courts paquets et presque aucun calcul :

```
passerelle                                          appareil
open     0x50, étiquette, 8 octets aléatoires frais  --->
         <---   0x51, étiquette, 8 octets qui ne reviennent jamais, preuve   accept
data     0x53, compteur, message Volmandaat scellé          --->
         <---   0x54, compteur, message Volmandaat scellé                           data
```

Chaque paquet est scellé avec XChaCha20-Poly1305 sous la clé installée. C'est un chiffre standard,
celui de libsodium et de Monocypher, et nous l'utilisons tel quel. Nous avons seulement décidé
comment composer le nonce et quand une nouvelle session remplace l'ancienne. Un nonce est un nombre
qui ne peut servir qu'une fois. Ici il compte 24 octets : les 8 octets de la passerelle, les 8
octets de l'appareil, le type de paquet et le compteur. Les 8 octets de l'appareil sont son compteur
de démarrage et le numéro de la session depuis ce démarrage, de sorte qu'aucun nonce n'est jamais
utilisé deux fois. La preuve montre à la passerelle que l'appareil détient la clé et a vu ce paquet
d'ouverture.

Un paquet de données contient un message Volmandaat ordinaire de 128 octets au plus. L'appareil
connaît `call` et répond par `result` ou `error`, en nombres entiers. Pour 18,7 degrés, il envoie
187 dixièmes.

Tailles : 18 + 34 octets pour ouvrir une session, 21 octets autour de chaque message.

## Mesuré

L'appareil d'exemple ([`c/examples/pico_freezer.c`](../c/examples/pico_freezer.c), un
thermomètre de congélateur avec un seuil d'alarme) compilé comme micrologiciel pour un
**ATmega328P** : 32 ko de mémoire programme, 2 ko de RAM, 16 MHz. `make -C c avr-pico` le refait
(il faut `gcc-avr`, `avr-libc`, `simavr`).

| | Pico sur la puce 8 bits | La poignée de main Noise sur le même genre de puce |
| --- | --- | --- |
| Mémoire programme | 24,8 ko sur 32 ko, tout le micrologiciel | 94 ko pour la cryptographie seule : ne tient pas |
| RAM | 0,6 ko fixe + au plus 0,8 ko de pile, sur 2 ko | 1,9 ko de pile pour une vérification de signature |
| Ouvrir une session | 9 ms | environ 40 s |
| Demande, exécution, réponse | 30 ms | à peu près pareil, une fois la session ouverte |
| Octets pour ouvrir une session | 52 | 96 et plus |

Les temps et la pile viennent du simulateur `simavr`, qui exécute le même code sur un ATmega1284P
(le même cœur 8 bits avec plus de mémoire, parce que les paquets de test ne tiennent pas dans 2 ko à
côté de l'appareil). Les tailles valent pour avr-gcc 7.3, et un compilateur plus récent donne des
chiffres légèrement différents. Dans cet essai, la puce a reçu les paquets produits par la référence
Python. Elle a répondu à chacun par exactement les mêmes octets que le modèle Python de l'appareil.

## Testé

| Quoi | Combien |
| --- | --- |
| Le chiffre est bien celui qui est publié | les vecteurs de test du projet XChaCha, en C et en Python. Python comparé à libsodium et à Monocypher sur des entrées aléatoires |
| Cœur C (`make -C c test`) | 976 contrôles : chaque paquet octet pour octet comme Python le produit, chaque bit modifié refusé (sans que rien ne change), rejeux, désordre, autre clé, autre démarrage, compteur revenu en arrière, compteurs épuisés |
| Python (`tests/test_pico.py`) | 28 tests, y compris la liaison et les outils sur la passerelle |
| Python contre C (`c/tests/test_differential.py`) | sessions réelles avec l'un ou l'autre côté en C. Paquets abîmés jugés de la même façon par les deux |
| Fuzzing (`c/fuzz/fuzz_pico.c`) | 14 millions d'entrées en 4 minutes sans anomalie. Exécuté à chaque push |
| Compilation 8 bits | l'appareil d'exemple sous `simavr` face aux paquets de Python |
| Scénario 17 ([scenarios.md](scenarios.md)) | 13 contrôles, dont un qui montre le prix : avec la clé, une demande enregistrée est relue |

Les appareils de ces tests sont simulés. Aucune vraie puce n'a encore exécuté ce code.

## Si vous construisez un appareil Pico

1. **Prenez soin du compteur de démarrage, car tout repose sur lui.** À la mise sous tension,
   lisez-le dans la mémoire permanente, ajoutez un, enregistrez-le et relisez-le. Ne répondez à rien
   avant cela. Gardez-en deux copies, pour qu'une coupure de courant pendant l'écriture en laisse
   une bonne. Gardez-le à côté de la clé, pour que ce qui efface l'un efface l'autre. Si une valeur
   est un jour utilisée deux fois, des commandes enregistrées peuvent être rejouées et le
   chiffrement des réponses de l'appareil est cassé. [`c/tools/avr_pico.c`](../c/tools/avr_pico.c)
   le montre pour l'EEPROM.
2. **Donnez à chaque appareil sa propre clé.** N'utilisez jamais une seule clé pour toute une série.
3. **Mettez les limites dures dans le programme.** L'exemple refuse un seuil d'alarme plus chaud que
   -12,0 degrés, quoi que demande la passerelle. La passerelle vérifie d'abord, et la puce vérifie
   encore une fois.
4. **Appairez sur l'établi**, par un câble, et désactivez la relecture de la puce (lock bits) si
   elle le permet.
5. **Gardez la copie des clés dans la passerelle comme vous gardez des mots de passe**, et laissez
   la passerelle retenir, pour chaque appareil, le numéro de session le plus élevé qu'elle a vu.
   Elle remarque ainsi un compteur revenu en arrière.
6. **Quand un appareil est perdu ou ouvert**, effacez sa clé dans la passerelle. Rien d'autre ne
   doit changer.

## Utilisation

Passerelle, en Python :

```python
from volmandaat.pico import PicoLink, add_pico_tools, pair

kid, key = pair()                         # une fois ; écrivez les deux dans l'appareil par un câble
link = PicoLink(transport, kid, key)      # transport : send(paquet), recv(timeout) -> paquet
add_pico_tools(host, link, {
    "read":  {"to": "t", "doc": "Température du congélateur coffre.", "scale": {"c": 0.1}},
    "alarm": {"to": "a", "doc": "Régler le seuil d'alarme.", "schema": "{c: num<-30..-12>}", "scale": {"c": 0.1}},
}, prefix="chest")
# outils pour les agents : chest.read, chest.alarm {c}, chacun derrière des droits signés comme tout outil Volmandaat
```

Appareil, en C (toute l'API tient en une dizaine de petites fonctions, voir [`c/include/axl.h`](../c/include/axl.h)) :

```c
axl_pico_device(&p, kid, key, boot);                 /* boot : voir le point 1 ci-dessus */
if (axl_pico_accept(&p, pkt, n, out) == AXL_OK) send(out, AXL_PICO_ACCEPT);
else if (axl_pico_unseal(&p, pkt, n, pkt + 5, n, &len) == AXL_OK) {
    /* pkt + 5 contient maintenant un message Volmandaat : axl_msg_decode, exécuter, axl_msg_simple, axl_pico_seal */
}
```

## Où c'est utile

- **Magasins** : un thermomètre dans chaque congélateur coffre et chaque comptoir réfrigéré pour
  quelques euros pièce, qui écrit par une seule passerelle dans le registre d'autocontrôle. Aussi
  des contacts de porte et de couvercle, et la lampe et le buzzer d'une alarme. Les limites de
  l'exemple sont des valeurs d'exemple et non les valeurs légales.
- **Bâtiments et agriculture** : pompes, vannes, capteurs de sol et d'eau sur un câble ou un
  seul saut radio.
- **Ateliers et salles de classe** : tout ce qui est construit sur une carte de la classe Arduino.

## Pas encore fait

- Un essai sur une vraie puce (un Arduino Uno suffit).
- Le code du tramage série (des paquets sur un UART ont besoin d'une longueur et d'une somme de
  contrôle, et le micrologiciel d'exemple utilise un octet de longueur).
- La confidentialité persistante par démarrage, en faisant avancer la clé d'un pas à chaque mise en
  route. L'appareil écrit de toute façon son compteur de démarrage à ce moment-là. Il nous reste à
  trouver ce qui doit se passer quand la passerelle et l'appareil ne sont plus à la même étape.
- Changer une clé sans câble.
- Une relecture par quelqu'un d'extérieur au projet. D'ici là : utilisation à vos propres risques
  ([DISCLAIMER](../DISCLAIMER.md)).
