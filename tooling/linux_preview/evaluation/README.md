# Banc local JARVIS Linux

Un scénario synthétique à la fois, sans outil réseau ni évolution autonome.
Les seules entrées sont quatre cas rédigés à l'avance. JARVIS est interrogé
via son interface `jarvis-linux ask` : le modèle **est rechargé à chaque cycle**.
Tester d'abord un seul cycle. La latence enregistrée inclut le chargement.
Ne pas lancer ce banc pendant une session utilisateur : son verrou n'est pas
partagé par `chat`, Android, un serveur ou un autre compte Linux.

Depuis le dépôt, avec le modèle déjà vérifié et le moteur déjà compilé :

```sh
python3 tooling/linux_preview/evaluation/evaluate.py plan
python3 tooling/linux_preview/evaluation/evaluate.py run --model /chemin/prive/modele.gguf
python3 tooling/linux_preview/evaluation/evaluate.py run --model /chemin/prive/modele.gguf --cycles 10
python3 tooling/linux_preview/evaluation/evaluate.py weekly
python3 -B -m unittest discover -s tooling/linux_preview/evaluation -v
```

Commande de répétition : ajouter `--case fr-capitale` à `run` (les quatre
identifiants s'affichent dans `plan`). Les tests emploient un faux CLI signalé,
sans modèle ni preuve d'inférence. Le rapport hebdomadaire est consultable sur
demande ; aucun cron, service H24 ou envoi automatique n'est installé.

- Minimum 120 secondes **après** la fin d'un cycle, configurable avec
  `--cooldown` avant `run`. Défaut : un cycle ; cap : 720 par lancement.
- Exclusion entre évaluateurs du même compte, vérifications mémoire (4 Gio
  disponibles) et charge CPU, arrêt au bout de trois erreurs d'exécution ;
  30 minutes de pause si les trois derniers enregistrements étaient des erreurs.
  Les protections de charge ne remplacent pas des quotas système.
- Quatre segments de scores, au plus 256 Kio chacun. Seuls date UTC, identifiant
  du cas, résultat et temps en millisecondes sont persistés. Pas de messages,
  réponses brutes ni chemin du modèle. Choisir un dossier local privé hors du
  dépôt (`--state-dir`) ; le mode `plan` ne l'écrit pas.
- La correction, les fiches et le graphe utilisent uniquement les références
  synthétiques fixées à l'avance, pas le texte de la sortie du modèle.
  Une erreur d'inférence n'est pas comptée comme une réponse fausse.
- Pas de patch de code ou réglage automatique, pas d'apprentissage des poids,
  aucun téléchargement par le banc. L'évaluation ne remplace ni des jeux
  d'essai métier ni une étude de qualité sur la durée.
