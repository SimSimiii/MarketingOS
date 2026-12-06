# Corrections communes et validation — 30 novembre 2026

**Verdict éditorial : oui, le parcours d'acquisition anglais évalué est suffisamment utile pour être proposé payant.** Les trois livrables retenus sont exploitables après une relecture normale de marque. L'intérêt payant tient au parcours qui prépare, sélectionne et vérifie le contexte, puis conserve les versions exportables. Ce lot ne mesure aucune vente et ne démontre pas une supériorité rédactionnelle systématique sur ChatGPT.

## Résultats réellement obtenus

| Cas | Résultat retenu | Appels de génération | Limite restante |
| --- | --- | --- | --- |
| Plausible | Un argument clair : conserver les informations de trafic sans cookies, avec essai en parallèle de l'outil existant. Revue factuelle approuvée, livraison complète. | 3 | Accroche et angle assez conventionnels. |
| Carrd | Une page personnelle sans branding Carrd, avec Pro Lite à 9 dollars par an pour trois sites et une destination documentée. Revue factuelle approuvée. | 5 | Réserve éditoriale conservée : le coût récurrent pourrait être mieux utilisé dans l'accroche. |
| Bellroy | Un email cadeau fondé sur l'incertitude du choix, la fenêtre de retours documentée et l'estimation de livraison au checkout. Revue factuelle approuvée, livraison complète. | 3 | Description de la collection assez générique ; un bénéfice produit plus concret pourrait renforcer une prochaine version. |

L'ancienne campagne Bellroy annonçant une promotion Black Friday active **n'est pas requalifiée comme un succès**. La promotion issue des modèles HTML inactifs a disparu des sources courantes. L'audience cadeau existait déjà dans la carte ; le parcours corrigé l'a sélectionnée parce que sa compatibilité était soutenue. Il s'agit d'une autre piste de comparaison, pas du même email « réparé » à la main.

Les textes générés sans retouche sont conservés dans :

- [Plausible](../optimization/commercial-correction-2026-11-20/plausible/runs/8939886e-1715-4e37-9885-31af2e6db849/email-1.txt).
- [Carrd, original](../optimization/commercial-correction-2026-11-20/carrd/runs/1788f9e0-17cc-47f0-91ca-d458e0cae67e/email-1.txt) et [version courte acceptée](../optimization/commercial-correction-2026-11-20/carrd/runs/1788f9e0-17cc-47f0-91ca-d458e0cae67e/selected-revision/email-1.txt).
- [Bellroy, cadeau](../optimization/commercial-correction-2026-11-20/bellroy/runs/649bf9b2-1117-4323-aa45-9f8be63e04e3/email-1.txt).

## Ce qui a changé dans le produit

Ces corrections s'appliquent aux composants partagés, sans règle portant le nom d'une marque.

1. **Collecte publiée et historique.** Le texte et les liens des balises `template` inactives sont exclus. Le rendu public existant est réutilisé pour les valeurs dynamiques. Les anciennes extractions sont recollectées sous une recette versionnée ; les pages indisponibles sont écartées des sources éligibles, sans suppression de l'historique. Deux pages identiques conservent chacune leur provenance. Les redirections retirées ne sont pas retentées à chaque campagne.
2. **Contrôle IA et budget de réécriture.** Les références et citations sont validées dans la correction JSON bornée déjà prévue. Une référence mal formée ne consomme plus la réécriture qui doit corriger un vrai problème factuel. Les approbations restent liées au texte, au brief et aux connaissances exacts ; leur version a changé.
3. **Sélection des audiences.** Un dossier courant autorisant l'email reste prioritaire. Sinon, une compatibilité produit soutenue passe avant une hypothèse inconnue, en conservant le classement au sein de chaque groupe et la limite de deux audiences examinées. Cela évite de manquer une troisième cible déjà soutenue.
4. **Destination commerciale.** Un lien officiel littéralement capturé peut être utilisé même s'il manque dans le catalogue d'actions compilé. L'IA doit toujours valider la promesse associée au clic. Un test négatif confirme qu'une garantie de ventes inventée reste bloquée malgré un lien réel.
5. **Promesse et interface.** README, page de présentation et instructions distinguent le parcours guidé avec revue des sources des modes personnalisés avec lecture à froid. L'interface ne transforme plus une lecture à froid non effectuée en échec éditorial.

Aucune couche de suggestions proactives ni recherche web dans le rédacteur ou le contrôleur n'a été ajoutée. Les corrections ne requièrent pas de choix de faits ou de consigne libre supplémentaire dans le parcours minimal.

## Parcours, dossier et preuves

| Livrable | Dossier utilisé | Preuves affectées |
| --- | --- | --- |
| Plausible | `45ef7893-baf6-4b9e-94ae-0834973ca446`, v4, courant | E384, E343, E349 |
| Carrd | `1537cb14-a809-460e-86db-989fa3d066c3`, v2, courant | E3, E11, E23 |
| Bellroy cadeau | `0282b91a-a41c-42d1-a79c-ae508ea97e4a`, v1, courant | E75, E76, E78 |

Dans les trois traces, l'audience du dossier correspond à celle de l'email, les preuves affectées sont éligibles et aucun forçage de recommandation n'est utilisé pour les livrables validés.

Il s'agit de **rejeux du parcours complet**, avec collecte produit capturée le 20 novembre, compilation et capacités renouvelées, scan concurrentiel/de positionnement conservé, réévaluation des audiences et dossiers renouvelés. La reprise du 30 novembre réutilise ces sources ; elle ne constitue pas un nouvel audit des promotions ou prix actuellement publiés. La recherche de l'audience cadeau Bellroy a été renouvelée le 30 novembre. Les réutilisations exactes figurent dans chaque `commercial-review.json`.

## Ajustement après génération

La demande Carrd « plus court et plus direct » a été soumise depuis l'interface. La proposition passe de **120 à 83 mots dans le corps**, conserve les conditions du plan et la destination, et possède une nouvelle clé de revue approuvée. Le diff a été affiché, la proposition acceptée, puis les exports de cette version vérifiés. L'original demeure identique dans l'historique. Cette opération a utilisé quatre appels, deux tentatives, sans nouvelle campagne.

Le texte copié, le téléchargement et le HTML correspondent aux versions choisies, à la normalisation des fins de ligne Windows près. Les rendus à 390 et 1280 pixels ont été vérifiés, sans débordement horizontal.

## Vérifications et transparence

- Backend : **2 358 tests réussis**, Ruff propre.
- Frontend : **38 tests réussis**, lint et TypeScript propres.
- `git diff --check` propre. Branche actuelle conservée ; aucun déploiement, envoi ou changement de la base de développement.
- Trois emails retenus sur cinq lancements : une tentative Plausible prématurée a été annulée, une première stratégie cadeau Bellroy a échoué. Ces tentatives restent enregistrées ; les réussites ne les effacent pas.
- Les compteurs capturés montrent **au moins 62 appels terminés** : préparation/recompilation 43, campagnes 15, ajustement 4. Le compteur final d'une préparation Carrd interrompue dans la capture n'a pas survécu au redémarrage ; le total de préparation est donc une borne basse, pas un total exact.
- Les évaluations utilisent les fournisseurs CLI par abonnement. La session Claude Code a expiré lors de la reprise ; les appels réussis de cette reprise ont utilisé le fournisseur OpenAI connecté. Les estimations en dollars ne sont pas des débits de solde API.

Les preuves, historiques, métriques et contrôles sont dans [le dossier de validation](../optimization/commercial-correction-2026-11-20/summary.json). Les notes internes de qualité sont des appréciations de relecture, sans valeur de mesure de conversion.

Les prochaines améliorations sont éditoriales : une voix de marque plus marquée, une accroche Carrd plus spécifique et des exemples produit Bellroy plus évocateurs. Ces points peuvent être priorisés après les premiers retours d'utilisateurs ; ils ne justifient pas de prolonger ce lot de générations.
