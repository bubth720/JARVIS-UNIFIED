# Fiche quotidienne Wikipédia

Chaque jour, JARVIS cherche le thème choisi par le propriétaire dans l'archive Wikipédia locale (Kiwix). Il dépose une fiche citée et datée (`${run.date}`) dans sa boîte de sortie, sous `$R/state/outbox/fiche-quotidienne/`.

- **Niveau 0.** Le skill reste local : il lit une archive `.zim` et écrit dans le dossier de JARVIS.
- **Outils.** `kiwix.fiche` puis `outbox.write`.
- **Réussite.** La note est écrite. Si elle existe déjà, la fiche du jour a déjà été faite.
- **Limites.** Il se contente d'extraits, sans résumé par modèle. Il ne fait aucun accès réseau.
