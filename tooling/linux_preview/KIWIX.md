# JARVIS : recherche Wikipédia locale (aperçu Linux)

Ce module autonome utilise l’index plein texte d’une archive Wikipédia Kiwix
`.zim` choisie par l’opérateur. Il restitue un extrait avec le titre, le chemin
d’article et l’identifiant de l’archive. C’est une recherche par mots-clés :
un passage trouvé n’est pas à lui seul la preuve qu’il répond à la question.
Aucune archive n’est téléchargée ou téléversée. Aucun modèle, compte, service
réseau, port ou installation permanente n’est nécessaire.

Préparation : Linux, Bash, GNU timeout, Python 3.11+ avec venv et un paquet
`libzim` compatible avec la plateforme. L’installation des dépendances est
explicite et peut nécessiter un accès Internet.

```bash
python3 -m venv .venv-kiwix
source .venv-kiwix/bin/activate
python3 -m pip install -r tooling/linux_preview/requirements-kiwix.txt
printf '%s\n' 'En quelle année a-t-on construit la tour Eiffel ?' |
  bash tooling/linux_preview/jarvis-knowledge knowledge-ask --zim '/chemin/wikipedia.zim'
printf '%s\n' 'Tour Eiffel' |
  bash tooling/linux_preview/jarvis-knowledge knowledge-search --zim '/chemin/wikipedia.zim'
```

Sans index plein texte, la commande échoue explicitement. Les tests emploient
des archives de démonstration synthétiques, pas une édition de Wikipédia.
Pour qualifier l’archive réelle, comparer l’extrait à l’article dans Kiwix,
essayer une autre formulation et une question absente ; chronométrer depuis
la tour. L’intégration du 1,7B, le service permanent et Android ne font pas
partie de cet aperçu.

```bash
python3 -m unittest discover -s tooling/linux_preview -v
```

## Contrôle de la tour avant l'essai

```bash
bash tooling/linux_preview/jarvis-knowledge doctor
bash tooling/linux_preview/jarvis-knowledge doctor --zim '/chemin/wikipedia.zim'
```

Le contrôle affiche l'architecture, la mémoire mesurée sous Linux, quelques
capacités CPU, la version de libzim et, si une archive est choisie, l'état de
son index. Il ne rend pas de verdict sur le modèle, le démarrage au boot ou
Android. Aucun port n'est ouvert et rien n'est installé ou modifié.
