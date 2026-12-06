# Sunsama — audit réel du parcours d’acquisition, 30 novembre 2026

**Verdict éditorial : oui, le parcours évalué est suffisamment utile pour être proposé payant. Note globale d’utilité : 7/10.** Le résultat est un email d’acquisition anglais exploitable après une relecture normale de marque, obtenu à partir du seul nom et de la homepage. La valeur payante observée vient surtout de la préparation automatique, du contexte conservé, de la vérification des affirmations et des versions exportables. La recherche concurrentielle et la profondeur des observations clients restent sensiblement moins convaincantes. Le test ne mesure ni achats, ni disposition réelle à payer, ni rétention, ni rentabilité ; il ne constitue pas un benchmark comparatif avec ChatGPT.

## Protocole et intégrité du test

- Nouvelle marque : [Sunsama](https://www.sunsama.com/), créée dans l’application pour cet audit. Rôle simulé : son fondateur cherchant de nouveaux clients.
- Parcours réel dans le navigateur, avec le frontend et le backend locaux. Les sources et les appels modèles sont réels. Aucun mock d’API ni remplacement du texte produit.
- Entrées initiales : nom de marque et URL uniquement. Préparation guidée, audience recommandée, un email, réglages par défaut. Aucun brief libre, preuve, concurrent, prix, lien de documentation supplémentaire ou CTA fourni par l’opérateur.
- Toutes les étapes amont sont fraîches pour cette marque. La génération réutilise leur résultat courant, comme prévu dans le parcours normal ; aucune ancienne analyse d’une autre marque n’est recyclée.
- Une seule génération de campagne. Ensuite une demande locale ordinaire : « Make this shorter and more direct. Keep the supported reason to buy and the existing destination. » Proposition acceptée dans l’interface, sans retouche manuelle.
- Code produit figé pendant l’audit : les empreintes des 457 fichiers suivis dans le manifeste sont identiques à la fin. Branche courante conservée. Aucune correction du produit pour améliorer ce résultat.
- Base isolée d’audit, pas de campagne envoyée, pas de formulaire Sunsama soumis. Modèles via les abonnements connectés, pas de solde API.

## Notes d’utilité par étape

Les notes évaluent l’aide réellement apportée à un expéditeur, pas simplement la réussite technique de l’étape. La note globale est un jugement sur le parcours et le livrable ; ce n’est pas une moyenne statistique ni une prévision de conversion.

| Étape | Note /10 | Apport et limite observés |
| --- | ---: | --- |
| Création et préparation guidée | 9 | Deux champs suffisent. Le système choisit une audience et prépare une campagne sans imposer de prompt libre ni de choix de faits. |
| Collecte des sources | 8 | Huit pages récupérées automatiquement : homepage, tarifs, page métier, intégrations et sécurité. Le prix et la destination commerciale sont disponibles. La couverture reste partielle et un avertissement cite paradoxalement la homepage pourtant capturée. |
| Compréhension et Knowledge | 7,5 | Produit, essai, prix, voix et preuves identifiés ; 28 entrées dans le registre de preuves, 58 faits affichés au total. Une formulation de tarification d’équipe mélange dans la même phrase total et montant annuel par personne : risque de mauvaise réutilisation, absent du mail livré. |
| Capacités dérivées | 6,5 | Huit capacités vérifiées sont disponibles pour raisonner sur le produit. Jira est présent dans les documents et les faits métier, mais absent de ce profil ; l’analyse de l’autre audience le traite donc comme non établi. La transmission des informations entre couches est incomplète. |
| Concurrents et positionnement | 5 | Quatre alternatives pertinentes repérées, mais une seule profilée : Akiflow. Aucune différence documentée n’est produite ; des comparaisons de tarifs restent non alignées. Cette étape aide à voir le marché, beaucoup moins à choisir un argument distinctif. |
| Choix des audiences | 6,5 | Deux groupes cohérents, recommandation automatique utilisable. Ils restent proches du positionnement explicite du site. Le système distingue correctement compatibilité produit, indices de besoin et achat non démontré. |
| Recherche sur l’audience retenue | 5 | Quatre sources, deux problèmes et trois expressions clients. Les deux problèmes reposent sur le même témoignage de 2021 ; pas de corroboration actuelle indépendante ni de fil communautaire original consulté. C’est une aide à formuler une hypothèse, pas une validation solide du marché. |
| Dossier de pertinence | 7 | Relie le problème de journée trop chargée au mécanisme de plan ajustable et à l’essai. Dix faits classés, deux correspondances problème/produit, une lacune assumée. Le dossier reste très centré sur le fonctionnement et les conditions d’usage. |
| Stratégie et choix des arguments | 6,5 | Retient un argument cohérent : faire correspondre les priorités au temps disponible. Offre, audience et destination restent alignées. Peu de découverte commerciale nouvelle ; les témoignages collectés ne renforcent pas le texte final. |
| Premier email d’acquisition | 7,5 | Problème reconnaissable, produit compréhensible, mécanisme concret, essai et CTA exacts. Utilisable sans réécriture complète. La liste des calendriers prend une place excessive et la formulation persuade moins qu’elle n’explique. |
| Contrôle factuel | 8 | Revue indépendante des affirmations avec citations, appliquée au texte original puis à la proposition. Vérification indépendante du lien d’essai et de ses conditions. Le passage de la revue ne constitue pas une preuve de pouvoir de persuasion. |
| Ajustement local et historique | 8 | Demande simple prise en compte : 159 à 129 mots, original conservé, différences affichées, version choisie exportée. La liste de calendriers subsiste ; l’amélioration éditoriale est modeste. Les boutons Refuser et Ajuster davantage sont visibles, mais leurs actions n’ont pas été exercées dans ce cas. |
| Rendu, copie et export | 9 | Texte copié et téléchargé conforme à la version choisie ; HTML identique après normalisation des fins de ligne Windows. Rendus navigateur mobile et desktop lisibles, sans débordement. Présentation propre mais générique ; pas de validation dans tous les clients email. |

## Ce qui est réellement arrivé jusqu’au mail

Audience sélectionnée : **Busy professional trying to avoid burnout**. Le système n’en déduit pas que le destinataire souffre effectivement de burnout et n’en promet pas la prévention. Le premier paragraphe décrit conditionnellement une journée dont les tâches dépassent le temps libre autour des réunions.

La campagne atteste l’utilisation de la recherche v1 et du dossier courant v1 pour cette même audience : statut `current`, aucun motif d’obsolescence, aucun fallback ancien, aucun passage forcé outre une recommandation. L’admission effective est `GO_NARROW` : écrire sur le mécanisme documenté et son essai, sans prétendre démontrer l’adéquation universelle à l’audience. Les preuves E7, E12 et E18 sont assignées et utilisées : plan ajustable, calendriers compatibles et essai.

L’email obtenu est bien un message destiné à un nouveau client potentiel, avec une inscription à l’essai comme prochaine étape commerciale. Il conserve toutefois une tonalité de démonstration du fonctionnement. L’explication du mécanisme est utile ; l’énumération de Google, Outlook, Apple, Fastmail, Nextcloud et CalDAV n’est pas nécessaire pour porter cet argument à ce niveau de détail.

Le système a collecté des témoignages et des distinctions. Ils ne sont pas utilisés dans ce mail. Leur absence n’est pas en elle-même une erreur factuelle, mais le livrable tire peu de valeur persuasive de cette partie de la préparation. L’angle retenu reformule efficacement une valeur existante ; ce cas ne démontre pas une découverte d’audience ou d’usage inattendu.

## Livrables et vérifications

- [Premier email, texte exact sans modification](../optimization/sunsama-new-user-2026-11-30/runs/4ac9e7f7-b522-47db-af41-08acedbe476e/email-1.txt).
- [Version courte acceptée, texte exact sans modification](../optimization/sunsama-new-user-2026-11-30/runs/4ac9e7f7-b522-47db-af41-08acedbe476e/selected-revision/email-1.txt).
- [HTML exporté de la version choisie](../optimization/sunsama-new-user-2026-11-30/runs/4ac9e7f7-b522-47db-af41-08acedbe476e/selected-revision/ui-export.html).
- [Rendu mobile](../optimization/sunsama-new-user-2026-11-30/runs/4ac9e7f7-b522-47db-af41-08acedbe476e/selected-revision/email-1-390.png) et [rendu desktop](../optimization/sunsama-new-user-2026-11-30/runs/4ac9e7f7-b522-47db-af41-08acedbe476e/selected-revision/email-1-1280.png), inspectés visuellement.
- [Vérifications des exports de la version choisie](../optimization/sunsama-new-user-2026-11-30/runs/4ac9e7f7-b522-47db-af41-08acedbe476e/selected-revision/export-check.json).
- [Dossier complet des observations, captures et métriques](../optimization/sunsama-new-user-2026-11-30/commercial-review.json).

La [destination du bouton](https://www.sunsama.com/start/signup) a été ouverte séparément : réponse HTTP 200, formulaire d’inscription visible et conditions d’essai cohérentes avec le message. Les [tarifs officiels](https://www.sunsama.com/pricing) confirment également l’accès aux fonctionnalités pendant l’essai. Ces consultations de contrôle n’ont pas alimenté la génération.

L’original et la proposition ont chacun une revue approuvée, avec deux clés de liaison distinctes au texte. L’acceptation conserve l’original, sélectionne la proposition et ne déclenche pas une nouvelle campagne. La conformité des exports de la version acceptée a été vérifiée à nouveau.

Grille éditoriale stable du premier email : faits 25/25 ; audience/offre 15/20 ; spécificité et valeur argumentative 8/20 ; objet/corps/CTA 11/15 ; rendu 9/10 ; absence d’affirmations gratuites et de répétitions 7/10. **75/100**. La version acceptée gagne un point sur les répétitions : **76/100**. Ces scores sont ceux de cet audit, distincts des verdicts automatiques de l’application.

## Effort, durée et appels

| Travail | Appels modèles | Durée de l’opération |
| --- | ---: | ---: |
| Préparation complète | 12 | 6 min 00 s |
| Stratégie, rédaction, revue de l’email | 3 | 2 min 25 s |
| Proposition locale et nouvelle revue | 2 | 1 min 03 s |
| Total | **17** | **9 min 29 s de durées d’opérations cumulées** |

L’attente cumulée n’est pas le temps total d’une session : la navigation, la lecture des analyses et les vérifications ajoutent du temps. Aucune mesure fiable du temps humain actif n’a été réalisée. Le premier email était disponible environ 12 min 49 s après la création de marque, en incluant les inspections intermédiaires de cet audit.

Préparation et génération affichent une valorisation théorique des tokens de 1,797322 + 0,7833 dollars. Ce ne sont **pas** des débits API ni une mesure de marge de MarketingOS. La retouche consomme deux appels supplémentaires, comptabilisés séparément. Les étapes amont ne sont pas relancées pour la retouche.

## Optimisations prioritaires après ce verdict

1. **Rendre le positionnement exploitable.** Aligner les périodes, unités et conditions comparées, et exploiter les contrastes effectivement documentés avant de conclure qu’aucune différence n’est établie. Quatre noms trouvés ne valent pas quatre analyses.
2. **Mieux étayer les problèmes clients.** Utiliser le budget de recherche disponible pour essayer d’obtenir des voix originales et une corroboration indépendante, puis s’arrêter proprement si elles restent introuvables. Le rapport doit conserver la distinction entre une hypothèse utile et une demande validée.
3. **Mieux transformer le dossier en argument de vente.** Donner davantage de place à la conséquence utile du mécanisme pour l’acheteur et à une preuve pertinente, et moins au catalogue d’intégrations. Le résultat actuel est clair ; il reste commercialement assez sage.
4. **Conserver davantage d’informations entre les couches.** Le cas Jira montre qu’une source collectée et comprise peut ne pas atteindre le catalogue de capacités utilisé ensuite. Clarifier aussi les unités de prix composées.
5. **Alléger l’explication dans l’interface.** Le résumé de préparation et le rapport détaillé exposent de longs passages de réserves et des identifiants de preuves. La page de campagne indique aussi `Website: Not set` malgré la marque et les sources présentes : ambiguïté visuelle, sans perte constatée du CTA dans le livrable.

Ces faiblesses diminuent la note ; elles n’empêchent pas l’usage payant jugé ici. Je proposerais ce parcours dès maintenant à de premiers utilisateurs payants pour leur faire gagner le travail de préparation et de vérification. Je ne le présenterais pas comme une recherche de marché exhaustive, une découverte garantie d’angles originaux ou un moteur de ventes démontré.

Les essais unitaires n’ont pas été relancés : aucun code produit n’a changé pendant cet audit fonctionnel. Les erreurs ponctuelles de navigation du script de test et d’encodage des fichiers ont été corrigées dans l’outillage d’observation ; elles ne sont pas comptées comme des défauts du produit.
