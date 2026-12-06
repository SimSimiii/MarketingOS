# MarketingOS sur MarketingOS — 19 novembre 2026

Résultat : **aucun email livré (0/1)**. Aucune retouche manuelle, correction de prompt ou modification du produit pendant cet audit. La qualité du mail reste non notée : aucun texte ou HTML n’existe à exporter.

Périmètre clarifié par l'utilisateur après le test : MarketingOS fonctionne
uniquement en anglais pour l'instant. La consigne française initiale était une
erreur de protocole de l'opérateur ; son refus est hors périmètre et ne compte
pas comme une faiblesse actuelle du produit. Les reprises en anglais et l'échec
final de stratégie restent des observations du périmètre actuel.

## Entrées et périmètre

Le MarketingOS du dépôt est la marque testée. Le domaine marketingos.app présent dans la landing locale présente une autre offre publique ; il n’a pas été ingéré. Le README actuel a été importé intégralement et sans réécriture comme source ordinaire, avec https://app.orqagent.com/ comme site de marque. Base SQLite temporaire isolée ; providers réels avec facturation par abonnement. Aucun envoi.

Collecte/import du README, compilation Knowledge v1 (24 faits), catalogue de capacités, scan concurrentiel (cinq alternatives découvertes, une profilée), positionnement, carte d’audiences, recherche et dossier ont été exécutés. La recherche de la première audience a conservé deux problèmes et deux expressions acheteur, avec leur portée limitée. Le deuxième candidat a aussi été examiné automatiquement.

Audience de la campagne finale : `SaaS founder/marketer running onboarding or outbound email campaigns without a copywriter`.

## Résultats conservés

1. Préparation avec une direction française ajoutée par l’opérateur : 17 appels. Le premier dossier exige une preuve documentaire que MarketingOS peut produire du français ; aucun email préparé.
2. Reprise sur l’objectif standard, réutilisant les sources et analyses courantes : trois appels de dossier. Aucun email préparé ; l’absence d’un chemin d’achat/accès documenté bloque notamment la première audience.
3. Reprise avec une seule précision d’appel à l’action : `Introduce MarketingOS as our software platform to prospective customers. The next step is to reply to this email if they are interested in using the platform.` Deux appels de dossier. Campagne créée normalement, conseil GO_NARROW, dossier current, can_generate=true, override_required=false.
4. Génération depuis l’interface : deux appels GPT-5.6-sol au stratège, incluant sa correction bornée. Échec : `The strategy promises a next-step payoff without any assigned proof.` Aucun passage à la rédaction, aucun asset.

La page de connexion publique a été lue indépendamment dans le navigateur : elle annonce des comptes créés sur invitation pendant les tests. Cette observation n’a pas été injectée dans les sources pour obtenir une réussite.

## Liaison dossier / campagne

- Campagne : `1c226580-e971-40ff-aef1-7030b760d955`.
- Exécution : `4a7bf0d2-d71e-4500-847d-e713185dd090`.
- Dossier effectivement chargé : `a9941f1d-acb9-409a-9c74-4914c976cf3f`, version 4, schema v2, statut current.
- Recherche : `e2f530d1-77e5-4eac-ac9e-3f26f5ec27fd`, version 1, même audience.
- Aucun override, aucun fallback legacy. Aucune preuve attribuée à un email final à examiner : le stratège n’a pas terminé.

## Diagnostic et portée

Le contrôle de stratégie bloque un brief ayant un appel à l’action et un bénéfice d’action, mais aucune référence de preuve affectée à ce bénéfice et aucune action URL exacte capturée. Le plan reste dans cet état après un second appel correctif. Le brief rejeté brut n’est pas conservé : on ne peut pas affirmer quelle promesse précise a déclenché le rejet, ni établir définitivement s’il s’agit d’une promesse inventée ou d’un contrôle trop large pour une réponse d’intérêt.

La question du contrôle de langue est différée avec le support multilingue. La documentation fournie ne constitue pas une offre commerciale complète (tarif et acquisition d’accès). Enfin, la compilation contient beaucoup de détails internes ; elle n’est pas une landing commerciale actuelle.

Ce test échoue à livrer le travail promis à un utilisateur de la plateforme. Il ne permet pas de noter la persuasion d’un mail inexistant, de conclure que le rédacteur produit un mauvais texte ou de mesurer des achats. Les exportations et le rendu restent non testés pour cette exécution, puisqu’il n’existe aucun livrable.

## Mesures

24 appels terminés : 22 pour les préparations et deux pour la stratégie. Estimation de référence interne totale : environ 5,59 USD, sans assimilier ce montant à une facture API ni à une marge de la plateforme. Le premier lancement commence à 18:53 UTC ; la génération finale échoue à 19:15 UTC, avec trois objectifs successifs explicitement conservés. Aucun test unitaire lancé pour cet audit sans modification de code.

Les fichiers `case.json`, `state.json`, `journal.md`, `commercial-review.json`, `steps/` et `runs/` conservent les entrées, reprises, recommandations et traces.
