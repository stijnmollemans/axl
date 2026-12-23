# Disclaimer

**Use Volmandaat at your own risk.**

Volmandaat (specification, code, documentation, website and examples) is experimental and is offered
free of charge, "as is", without warranty of any kind, express or implied, including fitness for
a particular purpose, correctness, security and non-infringement.

To the fullest extent permitted by applicable law, Stijn Mollemans and all contributors accept no
liability for any damage, loss, cost or claim that results from using Volmandaat or from being unable to
use it. This includes loss of data, money or profit, business interruption, wrong bookings or
payments, damage caused by machines or robots, and security incidents. You decide whether Volmandaat is
suitable for your purpose and you carry the consequences of that decision.

- The code is licensed under Apache License 2.0. Its sections 7 (Disclaimer of Warranty) and
  8 (Limitation of Liability) apply in full: see [LICENSE](LICENSE).
- The specification text is licensed under CC BY 4.0, whose section 5 holds the same kind of
  disclaimer and limitation: see [LICENSE-SPEC.md](LICENSE-SPEC.md).
- The audits of 2026-12-19 and 2026-12-20 are internal, AI-assisted reviews
  ([round 1](docs/audits/2026-12-19-internal-audit.md),
  [round 2](docs/audits/2026-12-19-internal-audit-round-2.md),
  [post-quantum report](docs/audits/2026-12-19-post-quantum-audit.md),
  [report on hybrid in C, pre-shared key and reopening](docs/audits/2026-12-19-compaction-audit.md),
  [report on budgets, approvals, withdrawals and receipts](docs/audits/2026-12-20-certainty-audit.md),
  [report on the same in the C core for chips](docs/audits/2026-12-20-c-guard-audit.md)).
  They are not independent
  external audits and not a certification. No external audit has been done yet.
- The post-quantum and hybrid modes use algorithms standardised by NIST (ML-KEM, ML-DSA) through
  a third-party library. Volmandaat itself is not certified or validated under any scheme (for example
  FIPS 140, Common Criteria or CNSA 2.0).
- Do not use Volmandaat for safety-critical systems (people's safety, medical devices, vehicles, robots
  working near people without their own certified safety system) or as the only safeguard for
  payments or legal obligations.
- The scenarios, benchmarks and legal references (for example Belgian rules on e-invoicing,
  price reductions or data protection) are illustrations. They are not legal, tax, financial or
  safety advice.

Nothing in this disclaimer excludes liability that cannot be excluded by law.

---

## Disclaimer (Nederlands)

**Gebruik van Volmandaat is op eigen risico.**

Volmandaat (specificatie, code, documentatie, website en voorbeelden) is experimenteel en wordt gratis
aangeboden, "zoals het is", zonder enige garantie, uitdrukkelijk of stilzwijgend, ook niet over
geschiktheid voor een bepaald doel, juistheid, veiligheid of het niet schenden van rechten.

Voor zover de toepasselijke wet dat toelaat, aanvaarden Stijn Mollemans en alle bijdragers geen
enkele aansprakelijkheid voor schade, verlies, kosten of vorderingen die voortkomen uit het
gebruik van Volmandaat of uit de onmogelijkheid om het te gebruiken. Dat omvat verlies van gegevens,
geld of winst, bedrijfsonderbreking, foute boekingen of betalingen, schade door machines of
robots en beveiligingsincidenten. U beslist zelf of Volmandaat geschikt is voor uw doel en u draagt de
gevolgen van die beslissing.

- De code valt onder de Apache License 2.0. Artikel 7 (uitsluiting van garantie) en artikel 8
  (beperking van aansprakelijkheid) gelden volledig: zie [LICENSE](LICENSE).
- De tekst van de specificatie valt onder CC BY 4.0, met in artikel 5 een gelijkaardige
  uitsluiting en beperking: zie [LICENSE-SPEC.md](LICENSE-SPEC.md).
- De audits van 19 en 20 december 2026 zijn interne, AI-ondersteunde controles
  ([ronde 1](docs/audits/2026-12-19-internal-audit.md),
  [ronde 2](docs/audits/2026-12-19-internal-audit-round-2.md),
  [post-quantumrapport](docs/audits/2026-12-19-post-quantum-audit.md),
  [rapport over hybride in C, vooraf gedeelde sleutel en heropenen](docs/audits/2026-12-19-compaction-audit.md),
  [rapport over budgetten, goedkeuringen, intrekkingen en ontvangstbewijzen](docs/audits/2026-12-20-certainty-audit.md),
  [rapport over hetzelfde in de C-kern voor chips](docs/audits/2026-12-20-c-guard-audit.md)).
  Het zijn geen
  onafhankelijke externe audits en geen certificering. Er is nog geen externe audit gebeurd.
- De post-quantum- en de hybride modus gebruiken algoritmen die NIST heeft gestandaardiseerd
  (ML-KEM, ML-DSA), via een bibliotheek van derden. Volmandaat zelf is onder geen enkele regeling
  gecertificeerd of gevalideerd (bijvoorbeeld FIPS 140, Common Criteria of CNSA 2.0).
- Gebruik Volmandaat niet voor veiligheidskritische systemen (veiligheid van personen, medische
  toestellen, voertuigen, robots die bij mensen werken zonder eigen gecertificeerd
  veiligheidssysteem) en niet als enige beveiliging voor betalingen of wettelijke verplichtingen.
- De scenario's, metingen en verwijzingen naar wetgeving (bijvoorbeeld Belgische regels over
  e-facturatie, prijsverminderingen of gegevensbescherming) zijn illustraties. Ze zijn geen
  juridisch, fiscaal, financieel of veiligheidsadvies.

Niets in deze disclaimer sluit aansprakelijkheid uit die volgens de wet niet kan worden
uitgesloten.

---

## Avertissement (français)

**Vous utilisez Volmandaat à vos risques et périls.**

Volmandaat (spécification, code, documentation, site web et exemples) est expérimental et est proposé
gratuitement, « en l'état », sans aucune garantie, expresse ou implicite, y compris quant à
l'adéquation à un usage particulier, à l'exactitude, à la sécurité et à l'absence de contrefaçon.

Dans toute la mesure permise par le droit applicable, Stijn Mollemans et tous les contributeurs
déclinent toute responsabilité pour les dommages, pertes, coûts ou réclamations qui résultent de
l'utilisation de Volmandaat ou de l'impossibilité de l'utiliser. Cela comprend la perte de données,
d'argent ou de bénéfices, l'interruption d'activité, les écritures ou paiements erronés, les
dommages causés par des machines ou des robots et les incidents de sécurité. C'est vous qui
décidez si Volmandaat convient à votre usage, et vous assumez les conséquences de cette décision.

- Le code est sous licence Apache 2.0. Ses articles 7 (exclusion de garantie) et 8 (limitation
  de responsabilité) s'appliquent pleinement : voir [LICENSE](LICENSE).
- Le texte de la spécification est sous licence CC BY 4.0, dont l'article 5 contient une
  exclusion et une limitation du même ordre : voir [LICENSE-SPEC.md](LICENSE-SPEC.md).
- Les audits des 19 et 20 décembre 2026 sont des examens internes assistés par IA
  ([rapport](docs/audits/2026-12-19-internal-audit.md),
  [rapport post-quantique](docs/audits/2026-12-19-post-quantum-audit.md),
  [rapport sur l'hybride en C, la clé prépartagée et la réouverture](docs/audits/2026-12-19-compaction-audit.md),
  [rapport sur les budgets, les approbations, les retraits et les accusés de réception](docs/audits/2026-12-20-certainty-audit.md),
  [rapport sur les mêmes fonctions dans le noyau C pour les puces](docs/audits/2026-12-20-c-guard-audit.md)).
  Ce ne sont ni des
  audits externes indépendants ni une certification. Aucun audit externe n'a encore eu lieu.
- Les modes post-quantique et hybride utilisent des algorithmes normalisés par le NIST (ML-KEM,
  ML-DSA), via une bibliothèque tierce. Volmandaat lui-même n'est certifié ni validé dans aucun cadre
  (par exemple FIPS 140, Critères communs ou CNSA 2.0).
- N'utilisez pas Volmandaat pour des systèmes critiques pour la sécurité (sécurité des personnes,
  dispositifs médicaux, véhicules, robots travaillant près de personnes sans leur propre système
  de sécurité certifié), ni comme seule protection pour des paiements ou des obligations légales.
- Les scénarios, les mesures et les références à la législation (par exemple les règles belges
  sur la facturation électronique, les réductions de prix ou la protection des données) sont des
  illustrations. Ce ne sont pas des conseils juridiques, fiscaux, financiers ou de sécurité.

Rien dans cet avertissement n'exclut une responsabilité qui ne peut pas être exclue en vertu de
la loi.
