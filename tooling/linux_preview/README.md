# JARVIS Linux : aperçu local (texte)

Pour une vieille tour, commencer par le [profil léger et le diagnostic local](MODULES.md).

Ce premier prototype réutilise le moteur A02 existant, le même pont JNI à
descripteur scellé et le verrou de provenance du candidat Android. Qwen3
1,7B Q4_K_M fonctionne sur CPU, en question unique ou en conversation à
mémoire volatile, sans outils, micro, interface Android, auto-amélioration ni
port d'écoute. Le lanceur
ne contient aucun appel réseau ; l'isolation réseau au niveau système n'a pas
été mesurée. Aucun déploiement n'est effectué.

Prérequis de compilation : Linux x86_64, JDK 17+ (avec `javac` ; définir
`JAVA_HOME` au besoin), CMake 3.22.1+, compilateur C/C++ et make, Python 3,
Bash, GNU coreutils et espace libre pour la compilation et le modèle.
Prévoir une machine avec 4 Gio de mémoire **disponible comme point de départ**,
à mesurer sur l'hôte cible : le budget A02 est fixé à 3 Gio, ce n'est pas une
garantie du plafond système. La configuration reprend l'étude Linux de référence
(contexte 768, un thread et 96 jetons de sortie).

Depuis la racine du dépôt, étape de préparation connectée distincte :

```sh
bash modules/llm/tools/prepare-native.sh
bash tooling/linux_preview/jarvis-linux build
```

Le fichier `Qwen3-1.7B-Q4_K_M.gguf` reste hors du dépôt. Obtenez-le depuis
la révision épinglée et comparez la taille et le SHA-256 dans
`modules/interface/labs/v3/sources.json` avant tout transfert. L'A02 revérifie
ces deux valeurs au chargement ; l'application ne télécharge rien, ne
substitue pas un autre modèle et ne journalise pas la question.

Essai hors réseau, avec une phrase synthétique :

```sh
printf '%s\n' 'Quelle est la capitale de la France ? Réponds en un mot.' |
  bash tooling/linux_preview/jarvis-linux ask /chemin/prive/Qwen3-1.7B-Q4_K_M.gguf
```

La sortie attendue mentionne Paris ; un fichier incorrect échoue avec un
code non nul, sans réponse simulée. La commande `ask` est bornée à 180 s, ne gère
qu'une requête à la fois et ne propose aucune exécution d'action. Sur un futur
serveur privé, commencer en exécutant cette commande dans une session SSH
administrée par le propriétaire, avec utilisateur sans privilège et accès
réseau de l'inférence désactivé. Ne pas exposer ce prototype sur Internet.
L'authentification applicative, une éventuelle intégration Android ↔ serveur,
les quotas multi-utilisateurs et les tests ARM restent hors périmètre.

Preuve antérieure distincte :
[qualification Linux A02 1,7B](https://github.com/bubth720/JARVIS-LLM/actions/runs/45899288719/job/140180812356).
Elle ne valide pas à elle seule ce nouvel exécutable ni un serveur réel.

## Conversation locale

```sh
bash tooling/linux_preview/jarvis-linux chat /chemin/prive/Qwen3-1.7B-Q4_K_M.gguf
```

Saisir une question UTF-8 par ligne. Le modèle est chargé une fois par
processus et reste en mémoire. Seuls les trois derniers échanges sont
conservés en RAM, et seuls ceux qui tiennent dans le contexte du modèle
sont retransmis. `/reset` vide le contexte sans recharger le modèle ;
`/quit` ou la fin du flux ferme la session. Plafonds : 4096 octets par
ligne, 32 lignes et 15 min pour la session. Les réponses vont sur stdout
et trois marqueurs techniques sans contenu vont sur stderr : chargement,
effacement demandé et fermeture normale. Aucun historique n'est écrit ;
l'affichage terminal, les redirections ou la journalisation administrateur
ne sont pas effacés par `/reset`.

## Pilote pour tour ancienne (expérimental)

Le sélecteur explicite `JARVIS_LINUX_MODEL=0.6b` réutilise la version Qwen3
0,6B du catalogue Android sans changer le réglage Linux par défaut. Le modèle
doit déjà être présent sur le disque ; son empreinte et sa taille restent
contrôlées comme pour le 1,7B. Le profil de compilation `portable` retire
plusieurs optimisations x86 modernes (AVX/AVX2, SSE4.2, FMA, F16C, BMI2)
et utilise un dossier de compilation séparé par défaut. Ce n'est pas une
garantie de compatibilité ni de performance. Ne pas partager le même dossier
explicite entre profils. Premier essai, après préparation native :

```sh
JARVIS_LINUX_CPU_PROFILE=portable bash tooling/linux_preview/jarvis-linux build
printf '%s\n' 'Quelle est la capitale de la France ? Réponds en un mot.' |
  JARVIS_LINUX_CPU_PROFILE=portable JARVIS_LINUX_MODEL=0.6b \
  bash tooling/linux_preview/jarvis-linux ask /chemin/prive/Qwen3-0.6B-Q4_K_M.gguf
```

D'abord valider la recherche ZIM et le redémarrage depuis le mobile, sans
modèle. Ensuite seulement qualifier le texte léger et mesurer durée, mémoire
disponible et swap avant d'activer des tâches de fond. Pas de service permanent
ni de preuve sur une machine ancienne dans le cadre de ce changement.
