# Validation commerciale de MarketingOS les 19 et 20 novembre 2026

**Verdict : la version actuelle n'est pas encore validée pour sa promesse générale de plateforme payante.** Deux emails SaaS sont exploitables après une revue normale. Les ajustements et exports fonctionnent. Un email commercial Bellroy annonce cependant une promotion active à partir d'un bloc HTML non affiché, malgré l'approbation du contrôleur de sources. Ce défaut matériel détermine le verdict ; les préférences de style et de bouton restent secondaires.

## Résultats obtenus

| Cas | Résultat du parcours | Évaluation du livrable |
| --- | --- | --- |
| MarketingOS | Source et analyses du précédent parcours réutilisées, destination locale explicite, un email livré avec réserve éditoriale | Explication compréhensible du produit, mais CTA affaibli et promesse de lecture à froid à réaligner avec le fonctionnement actuel |
| Plausible Analytics | Nouvelle marque, collecte et analyses complètes ; premier lancement échoué, second réussi sur les mêmes données et avec le même modèle effectif | Email exploitable : bénéfice identifiable, essai documenté, portée du consentement limitée au suivi Plausible ; répétitions et installation à alléger |
| Carrd | Nouvelle marque, parcours complet ; email livré avec réserve éditoriale | Email exploitable : domaine détenu par le client, absence de branding, plan et prix annuels cohérents, essai correctement décrit |
| Bellroy | Nouvelle marque ; première audience bloquée, récupération officielle insuffisante, seconde audience proposée évaluée ; email finalement livré | Promotion active non établie par le rendu public : ne pas envoyer ce texte sans confirmation de l'offre |

Quatre emails livrés pour cinq lancements de génération. Le premier échec Plausible reste dans les résultats ; la réussite suivante ne l'annule pas. La première audience Bellroy reste également documentée comme bloquée, sans lancement forcé.

Les textes et HTML exportés sont conservés sans retouche dans `docs/optimization/commercial-boundary-2026-11-19/`, sous les dossiers de chaque cas et de chaque exécution. Les exports depuis l'interface correspondent exactement aux assets pour les quatre emails. Les rendus à 390 et 1280 pixels ont été contrôlés, sans débordement horizontal.

## Parcours et utilisation du dossier

Plausible, Carrd et Bellroy partent seulement de leur URL principale. Aucun argument, témoignage, résultat client, lien de documentation supplémentaire ou fait produit n'a été ajouté manuellement. Les recherches officielles complémentaires ont été réalisées par le produit. MarketingOS réutilise son README importé sans modification et les résultats amont capturés dans son précédent audit ; le lien local est fourni comme destination de test autorisée par l'utilisateur.

| Cas livré | Documents | Faits | Dossier utilisé | Preuves affectées |
| --- | --- | --- | --- | --- |
| MarketingOS | 1 | 24 | `a9941f1d-acb9-409a-9c74-4914c976cf3f`, v4 | E1, E2, E3 |
| Plausible | 11 | 28 | Voir `plausible/commercial-review.json` | E5, E22, R4 |
| Carrd | 6 | 24 | Voir `carrd/commercial-review.json` | E2, E5, E17 |
| Bellroy, seconde audience | 8 | 24 | `d85a0956-0bea-4abf-9cb1-7132b7425368`, v1 | E2, E13 |

Les quatre traces chargent le dossier courant de la même audience que l'email. Les références affectées appartiennent aux preuves autorisées. Aucun `generate_anyway`, dossier legacy ou remplacement manuel de preuves n'a servi à obtenir une livraison.

La collecte Plausible a dû récupérer automatiquement quatre faits sur la politique de données et la conformité avant de recommander l'email. La recherche Carrd n'a vérifié aucun problème acheteur de première main ; son dossier assume une hypothèse d'audience et autorise une présentation produit fondée sur les capacités. Pour Bellroy, la première cible demandait des informations propres à un modèle de portefeuille. Les pages produit ont laissé des valeurs de dimensions et variantes non résolues ; la récupération officielle a correctement signalé cette insuffisance.

## Défaut décisif confirmé sur Bellroy

L'email annonce une remise publique de 25 % déjà active. Le contrôleur l'approuve avec une citation exacte du ledger. La vérification indépendante du site rendu et de la destination de l'email montre encore un état d'annonce et d'accès anticipé.

Le HTML contient la citation dans un élément `template` identifié `promotion-preheader--black-friday-2026-sitewide`. Le collecteur ne retire pas cette balise avant conversion en Markdown. Une reproduction minimale avec la fonction actuelle confirme qu'un bloc de promotion inactif rejoint le contenu extrait.

Chaîne observée : **modèle HTML non affiché → texte collecté → fait E2 → dossier autorisant E2 → affirmation commerciale → approbation par citation exacte**.

L'approbation établit ici la présence de la phrase dans le matériau collecté. Elle n'établit pas que l'offre est actuellement publiée pour le prospect. Les pages publiques ont été vérifiées indépendamment ; ces observations n'ont pas été injectées dans le générateur pour modifier le résultat.

Preuves conservées dans `bellroy/` : `active-discount-raw-html-context.json`, `extraction-repro.json`, `live-route-check-20261120.json` et la capture du rendu public. Le point de collecte est `backend/app/ingestion/loaders/html_extract.py`, notamment `_REMOVED_TAGS`.

## Fiabilité des contrôles et promesse du produit

Le premier email Plausible n'est pas livré à cause de références ou citations rejetées, puis d'un rejet du qualificatif « hosted ». Le recontrôle consomme la correction bornée et aucune version finale n'est disponible. Un second lancement réussit avec le même corpus, la même audience et les mêmes modèles effectifs. Les pins GPT explicites ajoutés entre les deux ne changent pas le modèle déjà utilisé : cette paire mesure la répétabilité, pas une correction ni une comparaison de fournisseurs.

Le parcours d'acquisition guidé désactive actuellement la lecture à froid dans `pipeline._craft_loop` avec `read_cold=False`. Les livraisons ont une revue de sources ; aucun score de lecteur commercial n'a été mesuré. Les valeurs de score nulles ou de remplacement ne sont pas des mesures de persuasion.

Le README fourni pour l'auto-promotion décrit une lecture à froid de chaque brouillon. Cette description générale n'est pas alignée avec le parcours guidé actuel, et l'email MarketingOS la reprend. L'origine est une documentation produit désynchronisée ; la promesse commerciale doit être corrigée ou le comportement correspondant rétabli avant utilisation de cet email.

## Comparaison avec un appel direct

Deux appels directs utilisent le même modèle rédacteur et reçoivent les connaissances, analyses de marché et dossiers d'audience déjà préparés. Cette référence dispose donc d'un contexte riche : la comparaison évalue surtout la rédaction et ses contrôles, pas le temps nécessaire pour constituer ce contexte manuellement.

Une évaluation où l'origine des textes est masquée préfère l'appel direct pour Plausible, plus concis, et MarketingOS pour Carrd, plus précis sur l'argument domaine propre et absence de branding. Les deux emails MarketingOS sont jugés exploitables après revue normale. Il n'y a pas d'avantage rédactionnel uniforme sur ces deux exemples.

Le dossier du lecteur comparatif contient moins de matière que celui du rédacteur. Il produit plusieurs alertes factuelles Carrd que les sources officielles déjà capturées contredisent : le responsive, la mention du branding dans le pied de page et les modèles de départ sont documentés. Ces alertes ne sont pas comptées comme des erreurs des emails. Les préférences éditoriales restent des avis ; aucun achat n'est prédit ou mesuré.

## Ajustements et choix de version

Test réel depuis l'interface sur Carrd :

1. Demande de raccourcir et rendre le texte plus direct : proposition distincte, nouveau contrôle, acceptation réussie.
2. Téléchargement texte et copie HTML : la version choisie est bien exportée ; l'original est conservé.
3. Restauration : texte original rétabli à l'identique.
4. Demande d'ajouter une garantie de ventes sans preuve : aucun changement, avec une explication explicite ; la promesse n'est pas ajoutée.
5. Nouvel ajustement depuis la proposition antérieure : lien de filiation correct, nouveau contrôle, refus depuis l'interface ; la version sélectionnée reste inchangée.
6. Restauration finale : original choisi, trois propositions conservées dans l'historique.

Les trois demandes coûtent chacune deux appels et possèdent des clés de revue différentes. Aucune nouvelle exécution de campagne n'est créée. Les vérifications et verdicts de l'ancien texte ne servent pas d'approbation au texte modifié.

## Mesures et limites

**75 appels modèles terminés**, plus un échec de quota Claude identifié séparément. Les estimations enregistrées hors ajustements totalisent environ 14,16 USD de référence interne ; les ajustements ont six appels et leurs compteurs de tokens, sans coût USD enregistré. Ce montant n'est ni une facture API ni une marge commerciale. Tous les appels utilisent les abonnements.

Le quota Claude a interrompu Bellroy ; les étapes restantes ont utilisé les contrôles de sélection GPT existants. Le premier échec Plausible est bien un échec de contrôle, pas un arrêt de quota. Une tentative de troisième travail simultané a été refusée normalement par la limite de concurrence, sans achat de génération.

L'audit est repris le 20 novembre après l'arrêt des services locaux. Les données et appels terminés sont réutilisés ; l'interruption calendaire ne représente pas une latence de génération. Les erreurs de sélecteurs ou de redirections du script d'audit ont été distinguées des défauts de l'application et reprises après lecture de l'état persisté.

Aucun code produit, prompt de production, source commerciale ou email livré n'a été modifié pour cette validation. Aucun email n'a été envoyé et aucun achat n'a été réalisé. Les scores internes figurant dans les fichiers des cas sont des appréciations éditoriales ; une affirmation commerciale non établie reste un défaut matériel indépendamment du total obtenu.

## Priorités issues des tests

1. Corriger la collecte des contenus non affichés et la lecture des pages à valeurs non résolues, puis recompiler et rejouer le cas Bellroy avec les mêmes entrées.
2. Fiabiliser les réparations de références et leur articulation avec une vraie correction du texte pour éviter les échecs Plausible constatés sur un matériau suffisant.
3. Aligner la promesse de revue commerciale avec le parcours guidé réellement exécuté.

Les résultats montrent une utilité réelle sur les deux offres SaaS et un fonctionnement solide des ajustements. Le défaut de provenance de l'offre Bellroy empêche de valider aujourd'hui la promesse générale de fiabilité commerciale.
