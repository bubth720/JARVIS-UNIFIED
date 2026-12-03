# Vérification Linux multi-tour du 3 décembre 2026

Base : `e043002bf9fe383afb6bb0bd71cd05306e3a3222` et aperçu Linux.
Exécution sur Linux x86_64 CPU, avec le moteur natif A02 inchangé et
le vrai Qwen3 1,7B Q4_K_M vérifié. Les classes Java des deux modes ont
été recompilées.

- Après avoir reçu le mot témoin synthétique « Pangolin », JARVIS l'a
  redonné à la question suivante.
- Après `/reset`, la même question a donné « INCONNU ».
- `/quit` a fermé la session sans traiter la ligne suivante.
- La trace technique contient une seule ouverture du modèle, un reset
  et une fermeture de session. Le mode à question unique a de nouveau
  répondu « Paris. ».

Le mode conversation n'écrit pas d'historique et ne crée pas de port
d'écoute. Il ne valide ni une instance hébergée, ni l'authentification,
ni l'intégration Android, ni les conditions de production.
