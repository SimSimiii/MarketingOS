# Orbitkey — retest guidé des 2 et 3 décembre 2026

**Résultat : aucun email livré.** La préparation compacte a examiné deux audiences. La reprise automatique est confirmée, mais aucun dossier n'a pu autoriser un angle. Les fiches qui contenaient les mécanismes recherchés avaient été collectées. Le budget de compilation a lu principalement une autre fiche. Le mode « consulter la fiche produit » n'a donc pas été exercé par une génération réelle sur ce cas.

## Protocole et reprise

- Nouvelle marque, [page d'accueil Orbitkey](https://www.orbitkey.com/) comme seule source initiale. Brief anglais par défaut, acquisition pour l'offre propre et acceptation des choix automatiques. Aucune source, audience ou destination ajoutée par l'évaluateur.
- Routes applicatives réelles via ASGI sur une base SQLite isolée. Les modèles ont utilisé les abonnements connectés. Parcours par API, sans navigation du produit dans l'interface et sans envoi.
- Le premier passage Claude a été interrompu par le quota après trois appels terminés. La reprise ponctuelle OpenAI a terminé Knowledge v1 en quatre appels, puis a atteint son quota au début du scan et de la cartographie. Le 3 décembre, le parcours a repris les réglages habituels après les heures de reprise indiquées. Il a réutilisé les neuf pages et la compilation de la même marque, puis a effectué le scan, la carte, les recherches et les dossiers. Les 471 empreintes SHA-256 du code concordent.

## Résultats

| Étape | Utilité /10 | Observation |
|---|---:|---|
| Collecte | 7,5 | Neuf pages dont quatre fiches produit détaillées. Les fiches Daily Tote et Key Organizer Pro sont présentes avec les passages utiles. |
| Knowledge | 4 | 24 faits, principalement sur la pochette 2-in-1 Tech Accessory Pouch. La description globale connaît les autres offres, mais le registre ne documente pas leur mécanisme. |
| Capacités | 4 | Deux capacités dérivées et 24 affirmations dans le profil enregistré. Les capacités des deux offres pertinentes ne sont pas représentées. |
| Concurrents | 5 | Le premier concurrent, KeySmart, n'a pas pu être lu. Le second, KeyBar, est vérifié sur cinq pages et trois affirmations. |
| Positionnement | 4 | Aucune différence documentée et 21 propositions sans équivalent capturé. |
| Cartographie | 6 | Deux audiences reconnaissables et accessibles à de nouveaux acheteurs. Leur compatibilité restait inconnue. |
| Recherche | 5 | Huit sources et aucun problème retenu pour la cible quotidienne, dont plusieurs fils communautaires hors sujet. Quatre sources et deux problèmes retenus pour les clés, chacun sur une seule source. |
| Dossiers et reprise | 5,5 | Deux refus justifiés par les preuves effectivement à disposition. Passage automatique au second segment après une vérification officielle infructueuse pour le premier. |
| Génération et export | Non notés | Aucune campagne créée, aucun forçage, aucun email. Le cas ne permet pas de rendre un nouveau verdict commercial complet. |

La première audience, qui porte ses affaires de travail au quotidien, cherchait un sac structuré pour ordinateur et accessoires. Le premier dossier v1 `365d1284-228c-4722-ac60-cad4f1d9dd28` demande si la pochette tech est compatible avec ce flux. La source officielle recherchée n'a pas pu être lue. Le dossier suivant pour la même audience `44d48b04-9da3-41e0-a8d9-0da203761ea7` reste en découverte.

La seconde audience cherchait à ranger et à faire moins tinter ses clés. Le dossier courant `8b3b8ee5-b1c5-4b73-bcf1-d840e7acb321` a également refusé. Il demande si la pochette accepte des clés ou un porte-clés de voiture, ou combien de clés les produits de la marque regroupent. L'organiseur de clés officiel répond déjà à cette dernière question dans le corpus collecté. La fonction de reprise d'audience a donc marché, tandis que le changement d'audience n'a pas changé les preuves d'offre disponibles.

## Cause vérifiée

Le rejeu gratuit du découpage de Knowledge sur les neuf sources montre que les deux lots de la compilation compacte se répartissent entre la homepage, deux extraits de la pochette et un extrait de catalogue. Ces deux extraits consomment **21 612 des 28 000 caractères** du budget. Aucune des trois autres fiches n'atteint l'extraction de preuves. La collecte avait pourtant déjà capturé le compartiment rembourré et la base structurée du sac, ainsi que l'organisation silencieuse de trois à neuf clés standard du produit dédié. Les pages officielles consultées séparément confirment ces mécanismes. Aucun fait de cette vérification n'a été ajouté au dossier. [Daily Tote](https://www.orbitkey.com/products/daily-tote) · [Key Organizer Pro](https://www.orbitkey.com/products/key-organiser-pro).

La prochaine correction à vérifier est une répartition du budget entre les fiches d'offres distinctes, en réservant d'abord une place aux passages de description, de conditions et de variantes de chacune. Sur ce corpus, le test doit faire entrer les passages du sac et de l'organiseur dans les deux lots existants avant de financer un nouveau parcours.

Le rejeu hors ligne après correction fait entrer les quatre fiches produit dans deux lots de 13 377 et 13 664 caractères. Le texte transmis inclut le compartiment rembourré et la base structurée du Daily Tote, ainsi que l'empilement silencieux de trois à neuf clés du Key Organizer Pro. Il valide les entrées de compilation. La compilation enregistrée auparavant et l'issue de l'audit réel restent inchangées. [Rapport du rejeu](../optimization/orbitkey-guided-2026-12-02/steps/compact-budget-offline-replay.json).

## Coût et preuves

La reprise du 3 décembre a duré **6 min 10 s** pour **11 appels terminés**. Les trois tentatives totalisent **18 appels capturés** et **9 min 43 s d'opérations cumulées**, hors attente entre reprises. Le produit affiche une valorisation cumulée d'environ **3,3843 USD**, qui ne représente pas un débit API. Le temps actif humain n'a pas été mesuré.

[Trace finale](../optimization/orbitkey-guided-2026-12-02/steps/guided-terminal.json) · [Pages collectées](../optimization/orbitkey-guided-2026-12-02/steps/compact-collected-sources.json) · [Recherches, capacités et dossiers](../optimization/orbitkey-guided-2026-12-02/steps/prepared-audiences-and-dossiers.json).
