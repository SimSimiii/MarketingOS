# MarketingOS — audit de confiance des 1 et 2 décembre 2026

**Utilité 7/10. Vendabilité pour un pilote accompagné 6,5/10.** Le parcours guidé mérite des tests humains ciblés sur un premier email d'acquisition en anglais. La préparation des preuves, la revue des affirmations et l'export constituent la valeur la plus convaincante. Dans le nouveau lot approfondi, les deux premières audiences ont bloqué. Une reprise Loom sur la seconde audience a livré un email à 88/100. Paper Shoot est resté bloqué après vérification des preuves produit. Un lancement autonome pour toutes les marques reste prématuré, en particulier pour les offres où le stock ou la variante décident de l'achat. Volonté de payer, réutilisation et ventes à mesurer auprès de vrais clients.

## Protocole

Deux nouvelles marques : Loom (logiciel B2B) et Paper Shoot (appareil photo vendu en ligne). Une homepage canonique comme seule source initiale, acquisition de nouveaux clients pour l'offre propre, un email en anglais, stratégie automatique, preset balanced. La première audience exacte de chaque carte sera conservée. Aucun fait, CTA ou lien de documentation ajouté par l'évaluateur.

Parcours détaillé par les vraies routes applicatives, via le worker ASGI de la skill marketingos-brand-audit, sur le code actuel et une nouvelle base `backend/confidence-audit-2026-12-01.db`. Pas de listener, de lifespan, d'envoi ou de déploiement. Ce protocole ne constitue pas un nouveau test de navigation autonome dans l'interface et ses délais ne doivent pas être assimilés à ceux du bouton de préparation compacte.

Branche master, HEAD `276ca36f1b94c212d41b779af222391e721096b0`, avec les changements locaux préexistants. Manifestes SHA-256 conservés dans les deux cas. Fournisseurs CLI facturés aux abonnements, aucune facturation API. Modèles par défaut conservés.

## Premières observations vérifiées

- Loom : 7 pages, 8 015 mots, 221 faits admis, 58 candidats rejetés pour citation non retrouvée. Compilation : 7 appels, 9 min 50 s. 138 capacités atomiques. Les limites du Starter et les différences de canal Loom.com/Atlassian.com sont présentes.
- Paper Shoot : 12 pages, 10 679 mots, 298 faits admis, 14 candidats rejetés. Compilation : 11 appels, 12 min 04 s. 42 capacités. Une fiche produit riche, mais beaucoup de collections et accessoires, ainsi que des répétitions de carrousels.
- Paper Shoot : la synthèse d'offre énumère surtout des bundles d'accessoires et une carte cadeau ; elle omet l'appareil photo principal malgré le prix du Cork Camera Set présent dans E26/E78. Les trois CTA de cette synthèse n'ont pas d'URL. L'effet sur la génération reste à vérifier ; le registre et les liens sources peuvent permettre la récupération.
- Loom : avertissement de corpus partiel citant la homepage pourtant capturée. Le message ne distingue pas clairement une page source d'un lien non lu.
- Les scans approfondis ont lu cinq alternatives sur six par marque, pour six appels modèles chacun. La synthèse annonçait zéro différence documentée et signalait 29 propositions sans équivalent chez Loom, 25 chez Paper Shoot. Certains profils contenaient pourtant des contrastes sourcés. Chez Loom, les limites des offres gratuites et le rattachement de Zoom Clips à Workplace changent l'évaluation. Chez Paper Shoot, le flash intégré de Cappy et l'absence de flash du Paper Shoot changent l'usage en basse lumière. La synthèse de positionnement construit ses comparaisons à partir des propositions classées sur le même axe et n'affiche pas les raisons sourcées produites par les profils. Certaines de ces raisons demandent elles-mêmes une vérification de portée avant diffusion.

Sur la première audience Loom, deux difficultés remontent du même [fil Hacker News de 2024](https://news.ycombinator.com/item?id=40094955). Elles concernent les vidéos de démonstration trop lourdes pour GitHub et s'appuient sur une seule source historique. Le dossier courant `142621a6-ae49-4897-abae-30de1d0fe7dc` a classé 30 faits et relié deux problèmes. Il a jugé le besoin partiellement couvert. La validation a rejeté le périmètre proposé car il ne correspondait pas à une alternative explicitement formulée dans la cible. Le précontrôle a renvoyé `DISCOVERY_ONLY` et demandé un forçage. Aucun email ne sera noté pour cette première audience. Le cas initial est archivé dans `first-audience-case.json`. Le second segment, consacré au support, fait l'objet d'un essai distinct à partir de la même carte et des analyses précédentes.

Sur Paper Shoot, la recherche a retenu deux problèmes d'achat tirés de deux articles de la même newsletter. L'expérience d'un appareil d'occasion vieillissant est celle d'une personne millennial, alors que le segment recherche une cible Gen Z. Le dossier initial courant `4944bddc-b7d5-4021-a1b8-c0d0d2669320` demandait une offre neuve sous 200 USD avec disponibilité confirmée. Son extrait contenait trois variantes indisponibles à 158,50 USD, sans les preuves du Cork Camera Set à 169 USD présentes dans le registre. La [fiche officielle](https://www.papershoot.com/products/cork-camera-set) affiche cette variante et un bouton de panier. Le stock exact reste à établir. La vérification officielle intégrée, lancée une fois sur la même audience, a ajouté six faits et une Knowledge v2. Le nouveau dossier courant `f78aa238-8d44-475b-8176-4ae4a1fa7e9b` accepte la tranche de prix mais garde deux limites sur le rendu Y2K et le flash. Le précontrôle a retourné `DISCOVERY_ONLY` aux deux passages. Aucun forçage ni email.

## Comparaisons historiques

| Audit complet précédent | Résultat observé | Limite pour ce verdict |
| --- | --- | --- |
| [Sunsama](sunsama-new-user-2026-11-30.md) | Utilité 7/10, email 75/100 puis 76/100 après retouche. Export dans l'interface et CTA vérifié. | Un seul cas neuf dans le parcours compact. Problèmes issus surtout d'un témoignage de 2021, angle assez descriptif. |
| [HelpKit](helpkit-acquisition-ui-2026-11-18.md) | Email 90/100, essai documenté, export dans l'interface. | Recherche sans problème acheteur vérifié. Score éditorial d'un autre jour et d'une autre marque. |
| [Plausible, Carrd et Bellroy](commercial-correction-2026-11-30.md) | Trois emails retenus sur cinq lancements, sources et dossier vérifiés. | Rejeux, avec réutilisation amont détaillée dans le rapport. |
| [WP Rocket en affiliation](wp-rocket-affiliate-ui-2026-11-18.md) | Lien conservé et note d'affiliation présente, export vérifié. | Plusieurs tentatives, rédaction directe préférée à l'aveugle. Paramètre synthétique, aucune attribution mesurée. |

Les appels terminés de la première tentative de cartographie n'étaient pas visibles avant l'interruption des workers. Les décomptes de la reprise portent sur les appels capturés. Les sources, la compilation, les capacités et les scans déjà terminés sont réutilisés pour la même marque.

## Notes des étapes observées

| Étape | Loom | Paper Shoot | Pourquoi |
| --- | ---: | ---: | --- |
| Collecte | 7,5/10 | 6,5/10 | Les principaux usages et tarifs Loom sont présents. Paper Shoot collecte beaucoup d'accessoires et seulement une fiche appareil détaillée. |
| Knowledge | 7,5/10 | 6/10 | Les sources et limites de Loom sont bien représentées. La synthèse Paper Shoot perd l'appareil et sa destination d'achat. |
| Capacités | 7/10 | 7/10 | Fonctions et restrictions utiles présentes dans les deux cas. Des répétitions et le lien partiel avec l'offre compliquent la lecture. |
| Concurrents | 7/10 | 7/10 | Cinq alternatives lues et pertinentes. Certains prix, modèles et périmètres ne sont pas directement comparables. |
| Positionnement | 4,5/10 | 4,5/10 | Des contrastes concrets figurent dans les profils, mais la synthèse exploitable les transmet mal. |
| Cartographie | 5/10 | 5/10 | Sept pistes par marque. Les premières ciblent respectivement un utilisateur existant et un profil où une fonction absente peut devenir décisive. |
| Recherche initiale | 4,5/10 | 5/10 | Des citations d'origine existent, mais peu sont actuelles, indépendantes et alignées sur la cible. |
| Dossier initial | 6/10 | 5,5/10 | Blocages explicites et réserves concrètes. Chez Loom, le message d'action ne reflète pas le conflit de périmètre. Chez Paper Shoot, une fiche pertinente manque dans l'extrait du dossier. |

La seconde recherche Loom vaut 6/10. Deux récits publiés par Atlassian soutiennent mieux l'usage des vidéos pour les explications répétées, avec une corroboration indépendante encore insuffisante. Le dossier courant du support vaut 7,5/10. Il autorise uniquement une campagne pour le support SaaS B2B, avec un mécanisme sourcé et des restrictions sur les intégrations, l'analytique et la fréquence à laquelle un résultat client peut être promis.

## Génération et export

| Cas | Résultat | Note de l'email |
| --- | --- | ---: |
| Loom, première cible | Dossier courant, génération refusée sur ce périmètre. | Non noté |
| Loom, seconde cible | Livraison complète, revue indépendante approuvée, aucune réserve bloquante. Texte et HTML disponibles. | 88/100 |
| Paper Shoot, première cible, puis vérification officielle | Deux dossiers courants, aucun ne permet de traiter le besoin dans son ensemble. | Non noté |

L'email Loom propose de remplacer une explication récurrente par une courte démonstration partageable. Le témoignage Pearson est correctement attribué et ne devient pas une promesse pour le destinataire. Points perdus pour l'énoncé technique absolu sur le traitement du lien, une certaine répétition autour de l'idée de réutilisation, une invitation finale vague et un HTML propre mais générique. Barème éditorial figé : faits 24/25, audience et offre 18/20, argument 16/20, objet/corps/CTA 13/15, rendu 9/10, promesses et répétition 8/10.

La trace confirme le dossier courant `97295f40-4a4e-4dd9-9ed4-e565e7b434db` v1, la recherche v1 de la même audience, le périmètre support SaaS B2B, aucune preuve interdite et aucun forçage. E67 (capture multi-supports), E31 (lien partageable) et E218 (témoignage Pearson) sont chacune assignées et utilisées. Le bouton s'ouvre sur le formulaire Loom d'Atlassian (HTTP 200, champ visible). Les deux rendus ont été examinés et ne présentent aucun débordement à 390 et 1280 px. La consultation du résultat et des exports vaut 8,5/10 sur les fichiers enregistrés. La trace contient néanmoins la mention « nobody could read it » et un intérêt de 0,0 alors qu'aucune lecture simulée n'a eu lieu. Cette ambiguïté visible dans le rapport technique ne reflète pas un échec de la copie.

[Texte exact](../optimization/loom-confidence-2026-12-01/runs/31547567-9ead-46a7-91fb-e60ffdc9ff5c/email-1.txt) · [HTML](../optimization/loom-confidence-2026-12-01/runs/31547567-9ead-46a7-91fb-e60ffdc9ff5c/email-1.html) · [Mobile](../optimization/loom-confidence-2026-12-01/runs/31547567-9ead-46a7-91fb-e60ffdc9ff5c/email-1-390.png) · [Ordinateur](../optimization/loom-confidence-2026-12-01/runs/31547567-9ead-46a7-91fb-e60ffdc9ff5c/email-1-1280.png) · [Contrôle du CTA](../optimization/loom-confidence-2026-12-01/runs/31547567-9ead-46a7-91fb-e60ffdc9ff5c/cta-check.json).

## Effort et quota

| Périmètre | Appels terminés capturés | Durée cumulée des jobs |
| --- | ---: | ---: |
| Loom, préparation jusqu'au premier refus | 18 | 31 min 36 s |
| Loom, recherche, dossier et génération sur la seconde cible avec réutilisation des analyses amont | 7 | 11 min 40 s |
| Paper Shoot, préparation jusqu'au premier refus | 22 | 39 min 22 s |
| Paper Shoot, vérification officielle et dossier v2 | 3 | 5 min 22 s |

50 appels terminés capturés au total. Les durées excluent la collecte, les manipulations, l'interruption et les temps entre travaux. Le temps actif humain n'a pas été chronométré. Aucun supplément, brief libre, fait ni CTA donné à la main. La première reprise compte une autre décision d'audience, la seconde une demande de vérification. Pour Loom, 4 appels et 3 min 48 s ont servi à la génération, dont deux appels de stratégie. La valorisation affichée pour cette génération est de 1,5802 USD. La compilation ne donne pas une valorisation complète dans les snapshots et ces chiffres ne représentent pas un débit API. Le parcours compact Sunsama avait pris 8 min 25 s d'opérations jusqu'au premier email.

## Optimisations repérées

1. **Rendre la cible cohérente avec l'objectif commercial.** Pour une demande de nouveaux clients, distinguer explicitement les personnes qui utilisent déjà l'offre gratuite, celles qui utilisent un concurrent et les nouveaux acheteurs. Le premier segment Loom se présente comme un utilisateur ayant atteint le quota Loom, alors que le quota n'est qu'un signal facultatif dans sa définition. Le classement doit signaler ce décalage. Un test doit vérifier la cohérence du libellé, de la définition et de l'action recommandée.
2. **Faire apparaître les restrictions décisives dès le choix.** La première cible Paper Shoot porte l'étiquette de compatibilité soutenue tout en excluant explicitement ceux qui exigent un flash intégré. L'étiquette peut refléter les capacités requises effectivement présentes, mais la carte doit rendre l'exclusion visible sans qu'on lise les notes longues. Vérifier également l'alignement du modèle de caméra dans les avis et les fiches actuelles.
3. **Prioriser l'offre qui sera vendue.** Lier le produit principal, sa fiche détaillée, son prix variant et sa destination d'achat. Faire remonter les offres accessoires dans un contexte séparé. Contrôle reproductible sur les pages Paper Shoot déjà capturées.
4. **Récupérer la valeur du scan dans la synthèse.** Produire un petit nombre de contrastes entre offres et usages vérifiables à partir des profils déjà capturés. Aligner la variante, le plan, la période et la devise, et conserver les cas non comparables. Mesurer le taux de contrastes utiles et corrects plutôt que le volume de propositions.
5. **Conserver le parcours compact comme entrée de la première campagne.** Les extractions approfondies prennent environ 10 à 12 minutes avant le scan dans ce lot. Privilégier une preuve de besoin, une objection et un argument d'achat dans la première vue. Mesurer le délai jusqu'à l'export et la réduction des reprises avant d'augmenter le budget de recherche.
6. **Compter les sources qui éclairent réellement la décision.** Écarter au chargement les pages de vérification de navigateur et filtrer les résultats communautaires selon le métier ou le produit, pas seulement quelques mots en commun. Paper Shoot compte comme sources l'écran de contrôle de Tom's Guide et des fils Hacker News sur une batterie Tesla et des tarifs administratifs sans rapport. Pour Loom, le besoin le mieux étayé sur la seconde audience provient de deux articles d'Atlassian, dont un témoignage partenaire. Afficher la portée commerciale et l'indépendance de ces preuves.
7. **Rendre le refus exploitable.** Proposer une alternative à partir de la carte quand la cible est en cause et une vérification bornée quand une preuve d'offre manque. Unifier aussi l'affichage du rapport final avec le statut de la revue. Une lecture simulée absente ne devrait produire ni note zéro ni message d'incompréhension.

## Preuves durables

- `docs/optimization/loom-confidence-2026-12-01/`
- `docs/optimization/papershoot-confidence-2026-12-01/`

Chaque cas conserve les entrées, snapshots des étapes, journaux de jobs, contrôles indépendants et notes provisoires par étape. Les contrôles de l'évaluateur ne sont pas injectés dans la génération.

## Limites de mesure

Notes éditoriales et utilité pratique à distinguer des achats, conversions, rétention, prix acceptable et volonté de payer, qui ne sont pas mesurés. Temps d'opération mesuré séparément du temps actif humain, non chronométré. Aucun score de probabilité de réussite commerciale ne sera inventé.

## Vérification à demander aux premiers testeurs

Avec 3 à 5 personnes qui ont déjà une offre et une acquisition à préparer en anglais, faire réaliser la première campagne guidée pour leur propre marque. Observer l'arrivée au premier export et relever les moments où un testeur doit demander de l'aide. Comparer le résultat à son processus habituel.

| Mesure | Ce qu'elle permet de décider |
| --- | --- |
| Proportion qui arrive seule à un export exploitable et motif des blocages | Maturité de l'interface et de la préparation. |
| Minutes d'attente et minutes actives, séparément | Effet du temps machine, de la relecture et des corrections sur la valeur réelle. |
| Corrections matérielles de cible, promesse, prix, signature et destination | Fiabilité du premier résultat. Distinguer ces corrections des préférences de ton. |
| Utilisation de l'email pour une vraie campagne et demande spontanée d'en refaire un | Valeur d'usage et premier signal de réutilisation. |
| Acceptation d'un pilote à un prix explicitement annoncé | Premier signal direct de volonté de payer. |

## Corrections avant le pilote

- Préparation guidée. Les audiences dont la définition exige d'utiliser l'offre actuelle sont conservées dans la carte et écartées du choix automatique pour l'acquisition. Le rejeu des données Loom classe le premier segment parmi ces audiences, et laisse la piste support éligible. Si la première piste examinée bloque et qu'une autre est disponible, la préparation précise la raison du passage et réutilise les analyses sauvegardées.
- Dossier. Le rejeu de la Knowledge initiale Paper Shoot conserve la preuve E78 du Cork Camera Set à 169 USD et la fiche source dans les extraits compact et approfondi. Aucun fait de disponibilité correspondant n'a été ajouté. Une nouvelle compilation peut retenir un statut de stock ou un bouton d'achat s'ils sont explicitement rattachés au produit et à la variante dans la source.

Les contrôles ont utilisé les snapshots et les tests sans appel modèle. Les notes et résultats éditoriaux du présent audit restent ceux des campagnes effectivement observées.
