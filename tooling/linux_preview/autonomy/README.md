# JARVIS Linux : première tâche autonome, locale et bornée

Ce pilote exécute **un seul type de tâche autorisé** : produire une fiche
extractive avec passages exacts et citations, à partir d'une archive ZIM
explicitement sélectionnée. Il réutilise la recherche locale de JARVIS
(voir [KIWIX.md](../KIWIX.md)). Aucun modèle, navigateur, exécuteur de
commandes libres, accès réseau, ordonnanceur ou port n'est ajouté.

Depuis la racine du dépôt, après installation séparée de la dépendance
libzim dans l'environnement Python courant (Linux avec GNU coreutils) :

```sh
umask 077
mkdir -p "$HOME/.local/state/jarvis-autonomy"
chmod 700 "$HOME/.local/state/jarvis-autonomy"
db="$HOME/.local/state/jarvis-autonomy/queue.sqlite3"
script=tooling/linux_preview/autonomy/fiche_queue.py
printf '%s\n' 'Tour Eiffel' | python3 "$script" --db "$db" enqueue --zim /chemin/prive/archive.zim
python3 "$script" --db "$db" once
python3 "$script" --db "$db" status ID_RENVOYE
```

Le gestionnaire `once` est opt-in, traite au plus une mission et s'arrête.
`run --seconds 60` est une boucle explicite au premier plan : elle
attend 1 seconde entre deux passages et n'entame plus de mission après
l'échéance (300 secondes ou 10 tentatives au maximum). Le dernier appel
déjà démarré peut prendre jusqu'à 30 secondes de plus. Rien n'est installé
ou lancé automatiquement en arrière-plan. Une requête répétée
sur le même fichier inchangé conserve le même identifiant et évite les
doublons, y compris si elle est déjà terminée. Un traitement expire après
60 secondes ; le prochain démarrage récupère les essais interrompus,
sous verrou exclusif non bloquant. Il ne récupère pas le travail d’un
autre worker encore actif ; le verrou est hérité par le processus de
recherche borné. Après interruption, le prochain passage
abandonne si nécessaire après trois tentatives au total. L'appel de recherche est limité
à 25 secondes ; les trois extraits éventuels restent des données, même
s'ils contiennent ce qui ressemble à des instructions. Un changement
d'identité du fichier sélectionné bloque la fiche ; taille, modification,
périphérique et inode sont comparés, pas un hachage du ZIM complet.

La base est locale et privée, mais non chiffrée : elle conserve chemin
d'archive, requête et fiche. Utiliser uniquement des données autorisées
pour ce pilote. N'utiliser ni emplacement partagé ni dossier synchronisé,
et ne pas lancer sous un autre compte. Taille maximale de la file :
1 000 missions. Ne pas supprimer la base en cours de traitement.
Les tests utilisent une archive ZIM synthétique.
