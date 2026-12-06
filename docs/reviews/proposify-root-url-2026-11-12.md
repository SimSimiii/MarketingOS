# Proposify acquisition depuis la page d’accueil

Le cas démarre dans une base isolée avec la page d’accueil de Proposify. Le brief demande un email d’acquisition. Les routes du produit ont réalisé toutes les analyses, puis ont généré l’email pour la première audience de la carte. Le test couvre les routes et les exports rendus dans Edge. Le parcours de saisie dans l’interface reste à tester.

| Étape | Note éditoriale | Observation |
| --- | ---: | --- |
| Import | 8/10 | Huit pages importées depuis la page d’accueil, dont les tarifs et deux cas clients. Couverture partielle des pages liées. |
| Compilation | 7/10 | 256 faits, trois segments compilés, neuf appels en 14 min 15 s. L’offre et les destinations commerciales figurent dans les artefacts. |
| Catalogue des capacités | 8/10 | 65 capacités rattachées à des preuves, dont le verrouillage par rôle et les approbations conditionnelles. |
| Concurrents | 7/10 | Six candidats, quatre profils exploitables, 124 affirmations vérifiées. Deux sources concurrentes illisibles. Cinq appels, 6 min 37 s. |
| Positionnement | 6/10 | Aucune différence documentée et 28 affirmations sans équivalent capturé. La carte conserve cette limite. |
| Carte d’audiences | 5/10 | Sept hypothèses, aucune prioritaire. La première reprend une situation très précise proche du cas Fern. Deux appels, 10 min 03 s. |
| Recherche de l’audience | 5/10 | Sept pages lues, trois inaccessibles, aucun problème retenu comme sourcé. Plusieurs cas clients sans date fournissent du contexte. Deux appels, 5 min 36 s. |
| Dossier de pertinence | 7/10 | 30 faits classés. Le besoin principal est rapproché de capacités vérifiées. Le périmètre est restreint et le forfait nécessaire reste incertain. Un appel, 1 min 55 s. |
| Génération | 8/10 après reprise | Premier run arrêté avant rédaction. Le rejeu avec les mêmes analyses a livré un email approuvé en sept appels et 5 min 58 s. |
| Consultation et export | 9/10 pour les exports | Le texte et le HTML contiennent le lien officiel de demande de démo. Le HTML tient dans 390 et 1280 px. |

La première génération a échoué après deux appels. Le contrôle exécuté après réparation du brief exigeait une référence supplémentaire pour une action dont le lien exact pouvait suffire au premier contrôle. Les deux contrôles appliquent maintenant la même règle. Le premier run est conservé. Le rejeu réutilise les analyses initiales. Ruff et les 2 321 tests backend passent.

L’email final reçoit 86/100 à la relecture éditoriale. Il explique aux équipes multisites comment limiter la modification des conditions tout en laissant les agences préparer les propositions. Le cas Fern illustre le mécanisme. L’appel à la démo apparaît dans le corps et se répète au bouton. La trace confirme l’usage du dossier courant et de la preuve E209.

Les tâches de préparation totalisent 19 appels et environ 38 min 26 s hors interruption entre deux sessions. Le premier essai de génération et le rejeu ajoutent neuf appels. La recherche n’a pas confirmé de problème chez ce public en dehors des éléments présentés par le fournisseur. Le coût de revue humaine, les achats et la conversion restent inconnus.

- [Préparation](../optimization/proposify-root-url-2026-11-12/state.json)
- [Premier résultat](../optimization/proposify-root-url-2026-11-12/runs/d9de670c-0b70-4879-9667-7d11b12f1f70/result.json)
- [Email final](../optimization/proposify-root-url-2026-11-12/runs/8e4116a0-6349-4c36-9c5f-53c9f10dd1c4/email-1.txt) · [HTML](../optimization/proposify-root-url-2026-11-12/runs/8e4116a0-6349-4c36-9c5f-53c9f10dd1c4/email-1.html)
- [Rédaction directe](../optimization/proposify-root-url-2026-11-12/direct-comparison.txt)

La revue à l’aveugle a préféré la rédaction directe après retouches. Elle exploite le coût de l’incident chez Fern (E206), un fait classé LEAD dans le dossier et absent du texte final de MarketingOS. Elle attribue toutefois de façon trop directe les gains de conversion et d’effectif au verrouillage des sections. Ces résultats concernent le déploiement chez Fern. MarketingOS a correctement attribué l’exemple et a conservé la destination de démo. L’appel direct utilise GPT-5.6 Sol via Codex CLI avec le même corpus produit et la même audience. La première réponse structurée du juge était invalide. La comparaison enregistrée vient de sa reprise en texte libre.

Je ne paierais pas encore pour le parcours observé. Après la correction, le résultat est utilisable. Sur ce cas, les recherches n’ont apporté aucun problème d’audience vérifié et le texte a laissé de côté la preuve du dossier qui rendait le risque concret. La priorité est de relier les preuves les plus utiles à la décision d’achat et de vérifier leur présence dans le texte final. Le test porte sur une marque et aucun email n’a été envoyé.

[Revue à l’aveugle](../optimization/proposify-root-url-2026-11-12/blind-review.json)

## Rejeu après sélection des preuves

Le stratège a retenu deux preuves issues du même dossier. L'incident chez Fern explique le coût d'une ancienne clause. Le verrouillage des conditions à trois éditeurs montre comment Proposify répond à ce risque. Les deux preuves sont présentes dans l'email exporté. La réécriture a retiré deux précisions insuffisamment sourcées sur Fern et les rôles autorisés. Le lien officiel de démo est conservé. Sept appels sur abonnement en 6 min 06 et rendu sans débordement à 390 et 1280 px.

La revue à l'aveugle classe le nouvel email premier pour un envoi tel quel. La rédaction directe a l'accroche la plus forte et montre mieux la taille comparable de Fern. Elle attribue au verrouillage des clauses des gains qui concernent l'ensemble du déploiement. La nouvelle version évite cette extrapolation. Elle pourrait rendre le parallèle avec Fern plus explicite et conclure plus directement. La recherche d'audience d'origine a été réutilisée. Ce rejeu valide le passage des preuves du dossier à l'email sur Proposify. Aucun envoi ni achat n'a été mesuré.

[Email texte](../optimization/proposify-root-url-2026-11-12/runs/f2b8b692-5920-4819-bb49-bf847b69c77d/email-1.txt) · [HTML](../optimization/proposify-root-url-2026-11-12/runs/f2b8b692-5920-4819-bb49-bf847b69c77d/email-1.html) · [Comparaison à l'aveugle](../optimization/proposify-root-url-2026-11-12/blind-review-iteration-2.json)
