# Réception du candidat Android : SERVICES, EVOLUTION et modèle 1,7B

Ce plan concerne le successeur de la PR #46. Une case n'est validée que par un
résultat sur le commit candidat exact. Un émulateur ne valide pas un téléphone.

## Critères sur émulateur

- [ ] Réexécuter la qualification et les audits V3 inchangés (API 29 et 35).
- [ ] Confirmer que le manifeste ne donne aucune permission réseau et que les modèles ne sont pas inclus dans l'APK.
- [ ] SERVICES : sélectionner un PDF synthétique, rechercher un terme et vérifier l'extrait et son numéro de page. Tester aussi aucun résultat et PDF sans texte. Aucune lecture d'un autre document.
- [ ] EVOLUTION : diagnostics off par défaut ; tester une optimisation autorisée sur données synthétiques, vérifier l'équivalence, confirmer explicitement avant application et revenir au réglage précédent. Ne jamais produire ni exécuter de code généré.
- [ ] Modèles : ÉCO 0,6B par défaut, choix explicite du 1,7B, vérification de l'empreinte, refus si ressources insuffisantes, un seul modèle par session, repli 0,6B. Une politique de choix verte n'est pas une mesure de l'inférence 1,7B.

## Réception sur téléphone, distincte

- [ ] Autoriser séparément la mise à disposition de l'APK de test (aucune distribution signée ni installation automatique).
- [ ] Importer les ressources du catalogue local et refaire le parcours texte, voix et PDF en mode avion.
- [ ] Comparer les temps de réponse, les interruptions, la mémoire et l'échauffement pour 0,6B et 1,7B en sessions séparées. Garder 0,6B par défaut.
- [ ] Vérifier que le diagnostic et sa remise à zéro laissent la conversation et les documents intacts.
