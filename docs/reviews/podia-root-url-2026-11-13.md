# Podia — audit du parcours d’acquisition

**Verdict sur ce cas.** La recherche apporte une vraie valeur. À la place de Podia, je ne paierais pas pour le résultat de ce parcours face à la rédaction directe testée. Le meilleur apport du produit est la découverte de l’audience. L’email livré demande une retouche commerciale et une clarification de l’offre.

La seule source fournie au départ était la [page d’accueil de Podia](https://www.podia.com/). Le test utilise une base isolée, un seul email d’acquisition en anglais et la première audience exacte proposée par le système. La collecte, les connaissances, les capacités et le scan du 13 novembre ont été réutilisés lors de la reprise du 17 novembre. La cartographie initiale avait été interrompue avec son processus avant de persister une carte. La recherche, le dossier et la campagne ont ensuite été exécutés pour la nouvelle carte. Aucun envoi ni inscription. Évaluation par les routes API et les exports.

| Étape | Note éditoriale | Observation |
| --- | ---: | --- |
| Collecte | 7/10 | Dix pages, avec l’accueil et les tarifs. Plusieurs entrées d’aide très courtes. Aucun cas client dédié capturé. |
| Compilation | 8/10 | 115 faits et trois segments. Treize candidats écartés quand leur citation ne correspondait pas à la source. Les tarifs et frais existent dans les données compilées. Cinq appels en 11 min 39. |
| Capacités | 8/10 | 75 capacités. La boutique, les téléchargements et le paiement sont exploitables pour le dossier. |
| Concurrents | 8/10 | Cinq profils documentés, 165 affirmations retenues. Thinkific était illisible. Six appels en 7 min 02, positionnement compris. |
| Positionnement | 7/10 | Aucune différence établie. Trente propositions sans équivalent capturé sont signalées pour vérification. |
| Cartographie | 9/10 | Sept audiences. Première piste précise et vérifiable, les enseignants vendeurs sur TPT qui étudient une boutique indépendante avant la transition de janvier. La carte signale la dépendance au trafic et l’exclusivité. Deux appels en 11 min 01 lors de la reprise. |
| Recherche | 8/10 | Quinze sources, quatre problèmes avec citation et quatorze éléments écartés. Chaque problème retenu repose sur une seule source. Deux appels en 3 min 36. |
| Dossier | 6/10 | 29 faits classés. Boutique et paiement étayés. Migration depuis TPT et licences scolaires non établies. Le sous-segment retenu reste large et l’extrait omet des conditions tarifaires clés. Un appel en 3 min 11. |
| Génération | 6/10 | Un email approuvé par la revue des sources. Il atténue le déclencheur et met en avant les seuls frais de traitement. Quatre appels en 4 min 21. |
| Export | 9/10 | Texte et HTML, aucune largeur dépassée à 390 ni 1280 px. Le bouton mène au formulaire officiel d’essai. Interface MarketingOS et clients mail non testés. |

## Passage des preuves et comparaison

La trace confirme le dossier courant `872fd1b5-25c7-4956-aa86-edbb77e43cb1` et la même audience à la rédaction. Les trois preuves choisies sont éligibles et présentes selon la revue sémantique. E15 établit la boutique propre, E55 le paiement intégré et E62 les frais du prestataire. La télémétrie de dépense par correspondance retient E15 et E62. La revue cite explicitement E55 et n’indique aucune preuve essentielle manquante.

La revue à l’aveugle préfère la rédaction directe. Elle parle de ressources pédagogiques, annonce janvier dès l’objet et va plus vite à l’essai. Une signature suffirait à son polissage. MarketingOS a trouvé l’urgence, mais l’a réduite à une allusion à janvier et a mobilisé un paragraphe sur les frais de traitement. Note éditoriale de l’email MarketingOS, **76/100** (faits 21/25, audience et offre 15/20, argument 11/20, continuité 12/15, rendu 10/10, précision 7/10).

Le diagnostic reproductible place le défaut de frais en amont du rédacteur. La sélection des 48 faits transmis au dossier écarte le prix Mover et les frais de 5 % de Podia (E29/E31), le prix Shaker (E32) et l’absence de frais Podia sur Shaker et Earthquaker (E42). Elle conserve les frais propres au prestataire (E62) et le prix Earthquaker (E36). Le stratège a rendu E62 essentiel. La revue a accepté la formulation malgré la lecture possible d’un coût total incomplet. Juxtaposer « tout forfait comprend le paiement intégré » et « Stripe ou PayPal » peut aussi suggérer que PayPal existe sur Mover. Le tableau de tarifs capturé le liste sur les deux forfaits supérieurs, ce que confirme la documentation officielle. [Tarifs officiels](https://www.podia.com/pricing) · [Conditions PayPal](https://help.podia.com/en/articles/11370248-accepting-payments-in-podia)

Le changement TPT a été vérifié indépendamment après la collecte. Cette vérification n’a fourni aucun fait au générateur. [Annonce officielle TPT](https://sellerblog.teacherspayteachers.com/tpt-exclusive-seller/amp/)

## Mesures et fichiers

Les étapes terminées représentent 20 appels sur abonnement et 40 min 50 s cumulées, hors import, interruption et revue. La campagne représente quatre appels et 4 min 21 s. L’estimation interne de 1,6561 $ couvre cette campagne. Deux appels d’évaluation distincts ont servi à la rédaction directe et à la revue à l’aveugle. Le total effectivement débité et le temps humain actif n’ont pas été mesurés. Le test a requis une reprise technique de l’audit et aucune retouche du brouillon ni injection de données. Aucun changement du code de production.

- [Préparation](../optimization/podia-root-url-2026-11-13/state.json) · [Dossier et recherche](../optimization/podia-root-url-2026-11-13/steps/20261117T195541217086Z-capture.json)
- [Email final](../optimization/podia-root-url-2026-11-13/runs/c22115a5-0a3f-4cd0-aac1-f9bb8c1109b5/email-1.txt) · [HTML](../optimization/podia-root-url-2026-11-13/runs/c22115a5-0a3f-4cd0-aac1-f9bb8c1109b5/email-1.html) · [Mobile](../optimization/podia-root-url-2026-11-13/runs/c22115a5-0a3f-4cd0-aac1-f9bb8c1109b5/email-1-390.png) · [Ordinateur](../optimization/podia-root-url-2026-11-13/runs/c22115a5-0a3f-4cd0-aac1-f9bb8c1109b5/email-1-1280.png) · [Destination officielle du bouton](https://app.podia.com/signup)
- [Rédaction directe](../optimization/podia-root-url-2026-11-13/direct-comparison.txt) · [Comparaison à l’aveugle](../optimization/podia-root-url-2026-11-13/blind-review.json)
- [Diagnostic de sélection](../optimization/podia-root-url-2026-11-13/dossier-selection-check.json) · [Grille commerciale](../optimization/podia-root-url-2026-11-13/commercial-review.json)

## Rejeux du 18 novembre

Les deux rejeux reprennent la collecte, Knowledge, les capacités, le scan, la carte et la recherche initiale pour la même audience. Un appel a reconstruit le dossier des preuves. Il contient désormais les références E29, E31, E32, E36 et E42 avec E62. Les deux emails utilisent le dossier courant `540317d1-1a6e-4e51-8593-ce371a20ab78`. Aucun fait ni lien n’a été ajouté au générateur.

Le premier rejeu a livré un texte plus précis mais qui répétait encore les seuls frais du prestataire. Le second a retiré ce passage, relié le choix TPT à une boutique vendant des ressources éducatives et conservé l’essai officiel. Il arrive premier à l’aveugle. Le relecteur a demandé de confirmer le calendrier. La FAQ officielle, mise à jour le 24 octobre, confirme le 1er janvier 2027 et précise que les vendeurs qui acceptent l’exclusivité ne peuvent pas utiliser leur boutique pour vendre ces mêmes ressources. La vérification est extérieure au run. [FAQ officielle](https://help.teacherspayteachers.com/hc/en-us/articles/53904699940116-Exclusive-Seller-FAQs-for-Existing-Premium-Sellers)

J’utiliserais le second rejeu pour ce public après avoir confirmé que la liste correspond à la cible. La version reste signalée « à revoir » dans l’application, car la revue de la réécriture n’a pas rempli le champ de rétention du bénéfice. Elle a approuvé ses affirmations et confirmé que le déclencheur a été conservé. Notes éditoriales de 82 puis 89 sur 100. 3 appels en 180 s, puis 5 appels en 248 s, en plus de l’appel dossier. Deux évaluations indépendantes à l’aveugle.

[Second rejeu](../optimization/podia-root-url-2026-11-13/runs/8fc8322a-03e1-4394-8ac5-6f44f191ff93/email-1.txt) · [HTML](../optimization/podia-root-url-2026-11-13/runs/8fc8322a-03e1-4394-8ac5-6f44f191ff93/email-1.html) · [Comparaison finale](../optimization/podia-root-url-2026-11-13/blind-review-iteration-3.json)
