# Bêta privée de MarketingOS

Objectif. Un testeur invité peut comprendre MarketingOS, partir de son propre site,
obtenir un email d’acquisition en anglais et donner son avis sans démonstration accompagnée.

## Présenter le produit

- [x] Refaire la landing page en anglais autour du résultat commercial obtenu. Clarifier
  les profils concernés, le parcours en trois étapes, les conditions d’accès bêta et
  l’action principale. Prévoir une FAQ et soigner le rendu sur mobile.
- [ ] Préparer quelques références issues de secteurs différents (SaaS, service et
  e-commerce). Expliquer le contexte et le type de problème traité. Réserver les emails,
  preuves et recommandations détaillées aux résultats du parcours de test.

## Réussir seul sa première campagne

- [x] Faire démarrer le parcours à partir de l’URL du site. Proposer le domaine comme nom
  par défaut et garder un accès à la saisie manuelle si nécessaire.
- [x] Montrer ce que MarketingOS a compris de l’offre et permettre de corriger un point
  avant la recherche d’audience. Afficher les extraits et demander la page qui
  documente l’offre ou la prochaine action si celle-ci n’a pas été trouvée.
- [x] Recommander une audience et expliquer son choix. Garder les alternatives
  justifiées et l’ajout d’une audience manuelle accessibles. Attendre la sélection
  et vérifier le dossier de l’audience choisie avant de créer le brief.
- [x] Proposer un argument avec ses preuves et permettre de choisir une alternative
  étayée. Présélectionner la recommandation et générer un seul email avec l’argument
  explicitement choisi, après vérification de son actualité.
- [x] Afficher la progression réelle et les premiers résultats utiles pendant l’attente.
  Restaurer l’état au retour sur la page et guider la reprise après un blocage de quota,
  une erreur ou une preuve manquante. Les étapes de préparation enregistrées sont
  réutilisées, avec le brief et l’audience conservés. La rédaction en mode abonnement
  sur worker persistant reprend les réponses enregistrées dont les entrées sont identiques.
- [x] Présenter l’email dès sa livraison avec les actions copier, exporter, retoucher
  et partager. Rendre accessibles la raison du choix de l’audience, de l’argument,
  de l’accroche et du CTA ainsi que les sources correspondantes. Afficher les chiffres
  d’analyse uniquement lorsqu’ils sont disponibles et vérifiables. Utiliser les
  preuves historiques du brief et la revue de la version sélectionnée, avec export
  texte ou HTML et partage de la version éligible à la validation client.

## Organiser la bêta privée

- [x] Permettre l’invitation nominative avec un accès direct au premier parcours.
  Les liens sont à usage unique et l’accès expire à la date affichée. L’allocation
  totale de travaux est visible et extensible depuis le back-office, qui peut aussi
  prolonger l’accès. La consommation ne se réinitialise pas chaque mois.
- [x] Ajouter un retour court après le premier email sur son utilisabilité et le
  principal point à améliorer. Recueillir l’intérêt pour une offre payante après usage.
  Le retour est facultatif, lié à la version de l’email évaluée et consultable
  sur la fiche du testeur dans le back-office.
- [x] Prévoir un suivi simple côté administration pour l’invitation, la préparation,
  l’email, l’export, le retour et la deuxième campagne. Relever les délais et le coût
  par testeur pendant le pilote. Le tableau distingue les copies réussies, les
  téléchargements initiés et les nouvelles campagnes. Il affiche les délais,
  l’allocation de travaux, les jetons et les coûts estimés enregistrés. Les actions
  historiques non enregistrées et les prix manquants demeurent inconnus.
- [x] Rendre le support et le signalement accessibles. Expliquer le traitement des
  données, les options de suppression et les conditions réelles d’accès. La page
  d’aide reçoit les signalements et les demandes de suppression, même après
  expiration avec vérification des identifiants. Le back-office traite les demandes
  et suit leur résolution. L’effacement complet passe par le traitement humain
  de la demande, avec confirmation du périmètre avant suppression.
- [ ] Préparer un petit pilote autonome et relever les blocages, les emails jugés
  utilisables, les exports et les retours pour une deuxième campagne. Vérifier la
  capacité et la facturation, dont les éventuels crédits prépayés, avant d’élargir l’accès.
  Préparation et vérifications AWS du 18 décembre dans
  [le plan du pilote autonome](operations/private-beta-pilot.md). Le fondateur
  effectue le premier passage avant Mehdi. Le compte fondateur est créé et son
  invitation vérifiée sur la release du 19 décembre. Les soldes et limites
  fournisseurs ont été vérifiés dans les consoles et rapprochés des clés AWS.
  Les quatre correctifs issus du premier passage sont déployés (`7816a2d`).
  La reprise du brouillon réel en production a réussi avec revue des sources validée,
  même audience et argument, export HTML disponible et quota intact. Le nouveau
  passage autonome du fondateur, dont la lisibilité de l'onboarding jusqu'à l'export,
  reste à observer avant d'inviter les autres testeurs.

## Préparer l’offre commerciale

- [ ] Définir les prix et les limites de l’offre à partir des usages et des coûts
  du pilote. Préparer le paiement et l’abonnement lorsque l’offre est arrêtée.
- [ ] Recueillir des témoignages avec l’accord des testeurs et documenter les
  résultats effectivement observés.

Les testeurs découvrent MarketingOS à partir de leur propre activité. Le contrôle
de l’action proposée est assuré par l’utilisateur.
