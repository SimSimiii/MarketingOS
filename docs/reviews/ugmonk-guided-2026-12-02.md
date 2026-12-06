# Ugmonk — retest du parcours guidé, 2 décembre 2026

**Résultat : deux corrections observées, aucun email préparé.** La préparation compacte est passée à une autre audience après un refus motivé. Les prix de la fiche du lot de cartes sont arrivés dans le dossier, avec leur ambiguïté. La collecte n'a pas ouvert la fiche détaillée du kit d'entrée alors que son lien était dans une collection déjà lue. Ce cas documente un blocage de livraison. Il ne permet pas de noter la copie ni de rendre un nouveau verdict commercial complet.

Marque neuve créée depuis la seule [page d'accueil Ugmonk](https://ugmonk.com/). Objectif d'acquisition anglais par défaut, aucune audience, preuve, URL supplémentaire ni CTA fournis. Le parcours compact recommandé a été exécuté par les routes réelles via ASGI sur une base SQLite isolée. Les modèles ont utilisé les abonnements connectés. Aucun changement de code pendant le test, selon les 471 empreintes vérifiées. La navigation dans MarketingOS n'a pas été testée. Les pages marchandes ont été contrôlées séparément après le refus.

| Étape | Utilité /10 | Observation |
|---|---:|---|
| Collecte | 5,5 | Neuf pages. Les trois fiches détaillées concernent des cartes ou un lot de cartes. La collection des kits contient des liens vers des fiches de démarrage, mais aucune n'est ouverte. |
| Knowledge | 6 | 27 faits, description exacte de l'offre, un conflit de prix explicité, conditions et dates conservées. 105 096 caractères hors budget de lecture. Les promotions et accessoires sont surreprésentés. |
| Capacités | 4 | 27 affirmations disponibles dans le catalogue et aucune capacité atomique dérivée reconnue dans le profil enregistré. Le dossier peut encore lire les faits, mais la carte n'a aucun niveau de compatibilité soutenu dans ce cas. |
| Concurrents | 4 | Trois alternatives repérées, un profil détaillé tenté pour Hobonichi, zéro affirmation vérifiée. Le choix du concurrent est plausible, la comparaison apporte peu. |
| Positionnement | 3,5 | Zéro différence documentée et 17 propositions non appariées, avec l'incertitude visible. |
| Carte | 6 | Trois hypothèses accessibles à de nouveaux acheteurs. Le premier usage est reconnaissable. La deuxième piste ressemble davantage à une audience d'évaluation de papier. La troisième piste cadeau n'entre pas dans le budget de deux dossiers du parcours. |
| Recherche | 5,5 | La première cible réutilise deux témoignages de la carte, dont un de 2021. La seconde retrouve deux problèmes sur cinq sources, rejette 13 candidats et comprend du bruit communautaire. |
| Dossiers et reprise | 6 | Deux décisions prudentes, prix E13/E14 conservés pour la première, reprise automatique confirmée. L'objectif générique a été interprété comme nécessitant une réponse sur le stock et le prix final du lot choisi. |
| Email et export | Non notés | Aucune campagne créée, aucun forçage, aucune génération ou export. |

La première audience, qui veut compléter son gestionnaire de tâches numérique avec du papier, a réutilisé les observations de la carte. Son dossier cite le lot Analog Card Variety Pack et ses prix E13/E14 de 84,15 $ et 99 $. Il a refusé la recommandation faute de confirmation sur le prix applicable et la disponibilité. La récupération officielle a localisé une source mais n'a pu la lire. L'exécution a enregistré le motif puis est passée aux amateurs de papeterie, en réutilisant Knowledge et le scan. Le deuxième dossier courant, `185fd7d4-f5e1-4237-91d0-9f0eabb16845`, exigeait une preuve sur le comportement de l'encre de stylo-plume. La préparation s'est arrêtée à ce deuxième refus.

Le parcours a duré **9 min 13 s**, pour **14 appels modèles terminés** et une valorisation de **2,3255 USD**. Elle ne représente pas un débit API. Le temps actif humain n'a pas été chronométré. Aucun modèle n'a écrit un email.

Dans une consultation indépendante, les deux fiches étaient accessibles et présentaient un bouton d'ajout au panier actif avec le marché EUR détecté par le site. Aucun panier ni paiement exercé. Cela ne tranche ni le prix américain applicable ni le stock au moment d'une future commande. En revanche, la fiche du kit manquante constitue un chemin plausible à vérifier avant de conclure que l'offre de démarrage n'est pas exploitable. [Lot de cartes](https://ugmonk.com/products/analog-card-variety-pack) · [Analog Daily Focus Kit](https://ugmonk.com/products/analog-starter-kit).

**Action prioritaire avant le pilote :** réserver au moins une page de collecte à une fiche du produit de démarrage explicitement lié par la homepage ou par la collection principale. Lorsque le dossier ne peut pas vérifier l'achat immédiat, distinguer trois niveaux : consulter la fiche, ajouter au panier, confirmer le prix et la disponibilité. Une invitation à découvrir le produit peut être légitime si la fiche est vérifiée et que l'email ne promet ni prix ni stock. Vérifier ce comportement sur les sources sauvegardées avant un nouveau run.

[Trace complète de préparation](../optimization/ugmonk-guided-2026-12-02/steps/guided-terminal.json) · [Dossiers des deux audiences](../optimization/ugmonk-guided-2026-12-02/steps/prepared-audiences-and-dossiers.json) · [Contrôle indépendant des fiches](../optimization/ugmonk-guided-2026-12-02/steps/independent-offer-check.json).
