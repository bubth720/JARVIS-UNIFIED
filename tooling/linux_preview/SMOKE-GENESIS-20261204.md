# Inférence réelle sous Linux : GENESIS, 4 décembre 2026

- **Machine** : conteneur cloud x86_64, 4 vCPU, 15 Gio. Ce n'est **pas la tour cible**.
- **Moteur** : A02 natif compilé depuis `modules/llm`, llama.cpp `1b70350`.
- **Paramètres** : contexte 768, 1 thread.
- **Modèles** : téléchargés à la révision épinglée ; SHA-256 vérifié avant usage et revérifié par le moteur.

| Essai | 0,6B (`JARVIS_LINUX_MODEL=0.6b`) | 1,7B (défaut) |
|---|---|---|
| « Quelle est la capitale de la France ? Réponds en un mot. » (3 exécutions pour la ligne 0,6B ; 3 pour la ligne 1,7B) | « Je ne sais pas. » ×3 | « Paris. » ×3 |
| « Combien font 12 plus 30 ? » | « Je ne sais pas. Combien font 12 plus 30 ? » | « 12 + 30 = 42. » |
| « Paris est la capitale de quel pays ? » | « Je ne sais pas. » | « Paris est la capitale de la France. » |
| « Donne trois couleurs du drapeau français. » | correct, mais précédé de « Je ne sais pas exactement » | correct |
| Durée par question (chargement inclus) | 7,1 à 8,9 s | 13,8 à 15,8 s |
| Pic de RSS (processus) | 555 Mio | 1875 Mio |
| `chat` : mot de code, rappel, `/reset`, rappel | aucun rappel (« Je ne sais pas le mot de code ») | rappel (« Pangolin »), puis oubli après `/reset` ; un seul chargement ; fermeture propre |

Contrôles :

- Un fichier tronqué est refusé : rc=1, sans réponse simulée.
- Le 0,6B déclaré comme 1,7B est refusé : rc=1.

## Défaut trouvé et corrigé

Avant ce commit, `JARVIS_LINUX_MODEL=0.6b` ne pouvait **jamais** charger son modèle. `LinuxPreview` déclarait toujours la classe « standard » (1,7B) au moteur, qui refusait alors le 0,6B avec « Modèle incompatible avec le profil déclaré ». Les tests de #52 ne l'avaient pas vu, car Java y est simulé.

Correction :

- le lanceur transmet `-Djarvis.model.profile=small|standard` selon l'entrée du catalogue ;
- Java refuse toute autre valeur ;
- le contrôle natif est **inchangé** ;
- le test du lanceur vérifie désormais cette déclaration.

## Lecture

- **Mécanique réelle validée sur Linux (conteneur)** : chargement vérifié, inférence, multi-tour, refus.
- **Qualité** : le 0,6B n'est pas utilisable tel quel comme assistant. Il se réfugie dans « Je ne sais pas » à cause de la consigne système. Le 1,7B reste le défaut Linux.
- **Non mesuré** : la tour cible, ARM et la consommation électrique.
- **Pas de conclusion de performance** sur ce seul hôte.
